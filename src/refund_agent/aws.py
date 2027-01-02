"""The three Lambda functions: the web service, the payment worker and the hourly check."""

import json
import os
import time
from datetime import UTC, date, datetime
from functools import cache

from mangum import Mangum

from .agent import Turn
from .api import create_app
from .dynamo import DynamoStore, DynamoVisits
from .models import BedrockModel, PushoverModel
from .payments import send
from .visits import Limits


@cache
def store() -> DynamoStore:
    return DynamoStore(os.environ["TABLE"], os.environ["AUDIT_TABLE"])


def today() -> date:
    return datetime.now(UTC).date()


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
    limits = Limits(**json.loads(os.environ.get("LIMITS", "{}")))
    # The worker does nothing here: DynamoDB calls `pay` for every new payout.
    app = create_app(model, DynamoVisits(store()), limits, today, on_turn, lambda shop: None)
    return Mangum(app, "off")


def web(event: dict, context) -> dict:
    return _web()(event, context)


def pay(event: dict, context) -> dict:
    """Send new payouts to the provider. DynamoDB calls this again for any that fail."""
    failed = []
    for record in event["Records"]:
        row = record["dynamodb"]["NewImage"]
        try:
            visit, _, customer = row["pk"]["S"].split("#")
            shop = store().at(visit, int(row["expires"]["N"]))
            send(shop, customer, row["id"]["S"], int(row["cents"]["N"]))
        except Exception as error:  # one bad payout must not lose the others
            print(json.dumps({"payout_failed": repr(error)}))
            failed.append({"itemIdentifier": record["dynamodb"]["SequenceNumber"]})
    return {"batchItemFailures": failed}


def check(event: dict, context) -> list[str]:
    problems = store().problems()
    if problems:
        # A refund paid while we were reading can look wrong for a moment. Real problems stay.
        time.sleep(3)
        problems = [p for p in store().problems() if p in problems]
    for problem in problems:
        print(json.dumps({"ledger_problem": problem}))
    measure("Service", "ledger", LedgerProblems=len(problems))
    return problems
