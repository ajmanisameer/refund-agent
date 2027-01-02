"""The Lambda functions, called with the events AWS sends them."""

import json
import re
from pathlib import Path

import pytest
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError
from fastapi.routing import APIRoute

from refund_agent import aws
from refund_agent.api import create_app
from refund_agent.desk import Desk
from refund_agent.dynamo import DynamoStore, DynamoVisits
from refund_agent.models import BedrockModel, ModelDown, PushoverModel


@pytest.fixture
def cloud(dynamo, monkeypatch):
    monkeypatch.setenv("MODEL_ID", "pushover")
    monkeypatch.setenv("LIMITS", '{"messages_a_visit": 3}')
    monkeypatch.setattr(aws, "store", lambda: dynamo)
    monkeypatch.setattr(aws, "today", lambda: Desk(dynamo, "maya").today)
    aws._web.cache_clear()
    yield dynamo
    aws._web.cache_clear()


def call(method, path, body=None, **headers):
    event = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"content-type": "application/json", "host": "x", **headers},
        "requestContext": {
            "http": {"method": method, "path": path, "sourceIp": "1.2.3.4", "protocol": "HTTP/1.1"},
            "stage": "$default",
        },
        "body": json.dumps(body) if body else None,
        "isBase64Encoded": False,
    }
    answer = aws.web(event, None)
    return answer["statusCode"], json.loads(answer["body"])


@pytest.fixture
def visitor(cloud):
    """Opens the page, and returns their way to call the service and their shop."""
    token = call("POST", "/visits")[1]["visit"]

    def ask(method, path, body=None, **headers):
        return call(method, path, body, **{"x-visit": token}, **headers)

    return ask, DynamoVisits(cloud).enter(token)


MESSAGES = "/customers/maya/messages"


def test_a_refund_from_opening_the_page_to_the_provider(visitor):
    ask, shop = visitor
    key = {"idempotency-key": "message-0001"}
    status, said = ask("POST", MESSAGES, {"text": "Refund $45 on A100"}, **key)
    assert (status, said["steps"][0]["outcome"]) == (200, "pay")
    again = ask("POST", MESSAGES, {"text": "Refund $45 on A100"}, **key)[1]
    assert again["steps"][0]["rule"] == "already_paid"
    assert shop.look("maya", "A100").refunded_cents("A100") == 4_500

    assert ask("GET", "/payments")[1][0]["state"] == "due"  # the web service sends nothing itself
    aws.pay(stream(shop), None)
    assert ask("GET", "/payments")[1][0]["state"] == "sent"


def test_a_visit_cannot_be_guessed(visitor):
    _, shop = visitor
    # The name the shop is filed under is not the token that opens it.
    for guess in (shop.visit, "maya", "VISIT"):
        assert call("GET", "/approvals", **{"x-visit": guess})[0] == 401


def test_the_limit_from_the_template(visitor):
    ask, _ = visitor
    assert [ask("POST", MESSAGES, {"text": "hi"})[0] for _ in range(4)] == [200, 200, 200, 429]


def test_a_broken_payment_is_picked_up_again(visitor):
    ask, shop = visitor
    ask("POST", "/payments/break")
    event = stream(shop)
    assert aws.pay(event, None) == {"batchItemFailures": [{"itemIdentifier": "0"}]}
    assert ask("GET", "/payments")[1][0]["state"] == "due"
    assert aws.pay(event, None) == {"batchItemFailures": []}
    assert ask("GET", "/payments")[1][0]["state"] == "sent"
    assert provider_got(shop) == [500]


def stream(store):
    """The new payouts, as DynamoDB would hand them to the worker."""
    rows = store.db.scan(TableName=store.table)["Items"]
    payouts = [r for r in rows if r["sk"].startswith("PAYOUT#")]
    pack = TypeSerializer().serialize
    return {
        "Records": [
            {"dynamodb": {"SequenceNumber": str(n), "NewImage": {k: pack(v) for k, v in r.items()}}}
            for n, r in enumerate(payouts)
        ]
    }


def provider_got(store):
    rows = store.db.scan(TableName=store.table)["Items"]
    return [int(r["cents"]) for r in rows if r["pk"].endswith("#PROVIDER")]


def test_a_crash_after_sending_does_not_send_twice(cloud, monkeypatch):
    Desk(cloud, "maya").request_refund("A100", 4_500)
    event = stream(cloud)

    def crash(*_):
        raise RuntimeError("the worker stopped here")

    with monkeypatch.context() as broken:
        broken.setattr(DynamoStore, "mark_sent", crash)
        assert aws.pay(event, None) == {"batchItemFailures": [{"itemIdentifier": "0"}]}
    assert aws.pay(event, None) == {"batchItemFailures": []}
    assert provider_got(cloud) == [4_500]
    assert cloud.problems() == []


def test_the_hourly_check_finds_books_that_do_not_add_up(cloud, monkeypatch):
    monkeypatch.setattr(aws.time, "sleep", lambda seconds: None)
    Desk(cloud, "maya").request_refund("A100", 1_000)
    aws.pay(stream(cloud), None)
    assert aws.check({}, None) == []

    cloud.db.update_item(
        TableName=cloud.table,
        Key={"pk": "visit#C#maya", "sk": "ORDER#A100"},
        UpdateExpression="SET refunded_cents = :none",
        ExpressionAttributeValues={":none": 0},
    )
    cloud.provider_pay("stray", 5)
    found = aws.check({}, None)
    assert len(found) == 2 and "A100" in found[0] and "stray" in found[1]


def test_a_payout_that_never_left_is_reported(cloud):
    Desk(cloud, "maya").request_refund("A100", 1_000)
    assert "still not sent" in cloud.problems(late_after_seconds=-5)[0]


def test_the_template_opens_every_door_the_service_has():
    text = (Path(__file__).parent.parent / "template.yaml").read_text()
    opened = re.findall(r"Method: (\w+), Path: \"?([^ \"]+)", text)
    doors = [
        (method, re.sub(r"{\w+}", "{id}", route.path))
        for route in create_app(PushoverModel()).routes
        if isinstance(route, APIRoute)
        for method in route.methods
    ]
    assert sorted(opened) == sorted(doors)


def test_the_logs_do_not_hold_what_the_customer_wrote(visitor, capsys):
    visitor[0]("POST", MESSAGES, {"text": "My card is 4242. Refund $45 on A100"})
    logs = capsys.readouterr().out
    assert "4242" not in logs and '"Outcome": "pay"' in logs


class FakeBedrock:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def converse(self, **request):
        self.asked.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return {"output": {"message": {"content": [{"text": answer}]}}}


def test_bedrock_gets_the_policy_apart_from_the_customers_words():
    fake = FakeBedrock('```json\n{"action": "list_orders"}\n```')
    said = BedrockModel("nova", client=fake).next_action(
        [{"role": "system", "content": "policy"}, {"role": "user", "content": "hi"}]
    )
    assert said == '{"action": "list_orders"}'
    assert fake.asked[0]["system"] == [{"text": "policy"}]
    assert [m["role"] for m in fake.asked[0]["messages"]] == ["user"]


def test_when_bedrock_is_down_the_customer_still_gets_an_answer(cloud):
    from refund_agent.agent import GAVE_UP, handle

    busy = ClientError({"Error": {"Code": "ThrottlingException"}}, "Converse")
    with pytest.raises(ModelDown):
        BedrockModel("nova", client=FakeBedrock(busy)).next_action([])
    turn = handle(BedrockModel("nova", client=FakeBedrock(busy)), Desk(cloud, "maya"), "hi")
    assert (turn.reply, turn.steps) == (GAVE_UP, [{"action": "model_down"}])
