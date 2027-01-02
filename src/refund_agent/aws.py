"""The three Lambda functions: the web service, the payment worker and the daily check."""

import json
import os
import re
import time
from datetime import UTC, date, datetime
from functools import cache

from fastapi import HTTPException, Request
from mangum import Mangum

from .agent import Turn
from .api import create_app
from .dynamo import DynamoStore, PretendProvider
from .models import BedrockModel, PushoverModel


@cache
def store() -> DynamoStore:
    return DynamoStore(os.environ["TABLE"], os.environ["AUDIT_TABLE"])


def today() -> date:
    return datetime.now(UTC).date()


# API Gateway checks the login token before this code runs, and passes on what the token says.
def _login(request: Request) -> dict:
    context = request.scope.get("aws.event", {}).get("requestContext", {})
    claims = context.get("authorizer", {}).get("jwt", {}).get("claims", {})
    if not claims.get("username"):
        raise HTTPException(401, "Please log in.")
    return claims


def customer(request: Request) -> str:
    return _login(request)["username"]


def staff(request: Request) -> str:
    claims = _login(request)
    # API Gateway turns the list of groups into text like "[staff finance]".
    if "staff" not in re.findall(r"[\w-]+", str(claims.get("cognito:groups", ""))):
        raise HTTPException(403, "Only staff can do this.")
    return claims["username"]


def measure(dimension: str, value: str, **numbers: float) -> None:
    """Print one log line in the shape that CloudWatch turns into metrics."""
    shape = {
        "Namespace": "RefundAgent",
        "Dimensions": [[dimension]],
        "Metrics": [{"Name": name} for name in numbers],
    }
    stamp = {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [shape]}
    print(json.dumps({"_aws": stamp, dimension: value, **numbers}))


def on_turn(turn: Turn, seconds: float) -> None:
    """What happened, without what the customer wrote: messages can hold private things."""
    for step in turn.steps:
        if step["action"] == "request_refund":
            measure("Outcome", step["outcome"], Decisions=1)
            print(json.dumps({"rule": step["rule"], "order": step["order_id"]}))
    actions = [s["action"] for s in turn.steps]
    measure(
        "Service",
        "agent",
        Seconds=round(seconds, 3),
        Steps=len(turn.steps),
        ModelDown=actions.count("model_down"),
        InvalidActions=actions.count("invalid"),
        FalseClaimsStopped=sum(bool(s.get("changed")) for s in turn.steps),
    )


@cache
def _web() -> Mangum:
    name = os.environ["MODEL_ID"]
    model = PushoverModel() if name == "pushover" else BedrockModel(name)
    limit = int(os.environ["MESSAGES_A_DAY"])
    return Mangum(create_app(model, store(), customer, staff, today, on_turn, limit), "off")


def web(event: dict, context) -> dict:
    return _web()(event, context)


def pay(event: dict, context) -> dict:
    """Send new payouts to the provider. DynamoDB calls this again for any that fail."""
    provider, failed = PretendProvider(store()), []
    for record in event["Records"]:
        row = record["dynamodb"]["NewImage"]
        try:
            payout_id, customer_id = row["id"]["S"], row["pk"]["S"].removeprefix("C#")
            receipt = provider.send(payout_id, int(row["cents"]["N"]))
            store().mark_sent(customer_id, payout_id, receipt)
        except Exception as error:  # one bad payout must not lose the others
            print(json.dumps({"payout_failed": str(error)}))
            failed.append({"itemIdentifier": record["dynamodb"]["SequenceNumber"]})
    return {"batchItemFailures": failed}


def check(event: dict, context) -> list[str]:
    problems = store().problems()
    for problem in problems:
        print(json.dumps({"ledger_problem": problem}))
    measure("Service", "ledger", LedgerProblems=len(problems))
    return problems
