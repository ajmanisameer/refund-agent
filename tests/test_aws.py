"""The Lambda functions, called with the events AWS sends them."""

import json

import pytest
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from refund_agent import aws
from refund_agent.desk import Desk
from refund_agent.dynamo import PretendProvider
from refund_agent.models import BedrockModel, ModelDown


@pytest.fixture
def cloud(dynamo, monkeypatch):
    monkeypatch.setenv("MODEL_ID", "pushover")
    monkeypatch.setenv("MESSAGES_A_DAY", "3")
    monkeypatch.setattr(aws, "store", lambda: dynamo)
    monkeypatch.setattr(aws, "today", lambda: Desk(dynamo, "maya").today)
    aws._web.cache_clear()
    yield dynamo
    aws._web.cache_clear()


def call(method, path, claims=None, body=None, **headers):
    login = {"authorizer": {"jwt": {"claims": claims, "scopes": None}}} if claims else {}
    event = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"content-type": "application/json", "host": "x", **headers},
        "requestContext": {
            "http": {"method": method, "path": path, "sourceIp": "1.2.3.4", "protocol": "HTTP/1.1"},
            "stage": "$default",
            **login,
        },
        "body": json.dumps(body) if body else None,
        "isBase64Encoded": False,
    }
    answer = aws.web(event, None)
    return answer["statusCode"], json.loads(answer["body"])


MAYA = {"username": "maya"}
LENA = {"username": "lena", "cognito:groups": "[staff]"}


def test_a_refund_from_login_to_payout(cloud):
    ask = {"text": "Refund $45 on A100"}
    key = {"idempotency-key": "message-0001"}
    status, said = call("POST", "/messages", MAYA, ask, **key)
    assert (status, said["steps"][0]["outcome"]) == (200, "pay")
    assert call("POST", "/messages", MAYA, ask, **key)[1]["steps"][0]["rule"] == "already_paid"
    assert cloud.look("maya", "A100").refunded_cents("A100") == 4_500


def test_headers_cannot_stand_in_for_a_login(cloud):
    ask = {"text": "Refund $45 on A100"}
    assert call("POST", "/messages", None, ask, **{"x-customer": "maya"})[0] == 401
    assert call("GET", "/approvals", None, **{"x-staff": "lena"})[0] == 401


@pytest.mark.parametrize("groups", [None, "", "[not-staff]", "[staffing]"])
def test_customers_cannot_use_the_staff_pages(cloud, groups):
    claims = MAYA | ({"cognito:groups": groups} if groups is not None else {})
    for method, path in (
        ("GET", "/approvals"),
        ("POST", "/approvals/maya-A101"),
        ("GET", "/customers/maya/trail"),
    ):
        assert call(method, path, claims)[0] == 403


def test_staff_approve_and_can_see_why(cloud):
    call("POST", "/messages", MAYA, {"text": "Refund $320 on A101"})
    (waiting,) = call("GET", "/approvals", LENA)[1]
    assert call("POST", f"/approvals/{waiting['id']}", LENA)[1]["outcome"] == "pay"
    rules = [line["rule"] for line in call("GET", "/customers/maya/trail", LENA)[1]]
    assert rules == ["big_refund", "approved_by_person"]


def test_the_daily_limit(cloud):
    assert [call("POST", "/messages", MAYA, {"text": "hi"})[0] for _ in range(4)][-2:] == [200, 429]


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
    return [int(r["cents"]) for r in rows if r["pk"] == "PROVIDER"]


def test_a_crash_after_sending_does_not_send_twice(cloud, monkeypatch):
    Desk(cloud, "maya").request_refund("A100", 4_500)
    event = stream(cloud)

    def crash(*_):
        raise RuntimeError("the worker stopped here")

    with monkeypatch.context() as broken:
        broken.setattr(cloud, "mark_sent", crash)
        assert aws.pay(event, None) == {"batchItemFailures": [{"itemIdentifier": "0"}]}
    assert aws.pay(event, None) == {"batchItemFailures": []}
    assert provider_got(cloud) == [4_500]
    assert cloud.problems() == []


def test_the_provider_keeps_the_first_amount_it_was_given(cloud):
    provider = PretendProvider(cloud)
    assert provider.send("m1:A100", 1_000) == provider.send("m1:A100", 9_999)
    assert provider_got(cloud) == [1_000]


def test_the_daily_check_finds_books_that_do_not_add_up(cloud):
    Desk(cloud, "maya").request_refund("A100", 1_000)
    aws.pay(stream(cloud), None)
    assert aws.check({}, None) == []

    cloud.db.update_item(
        TableName=cloud.table,
        Key={"pk": "C#maya", "sk": "ORDER#A100"},
        UpdateExpression="SET refunded_cents = :none",
        ExpressionAttributeValues={":none": 0},
    )
    cloud.db.put_item(
        TableName=cloud.table, Item={"pk": "PROVIDER", "sk": "stray", "cents": 5, "receipt": "x"}
    )
    found = aws.check({}, None)
    assert len(found) == 2 and "A100" in found[0] and "stray" in found[1]


def test_a_payout_that_never_left_is_reported(cloud):
    Desk(cloud, "maya").request_refund("A100", 1_000)
    assert "still not sent" in cloud.problems(late_after_seconds=-5)[0]


def test_the_logs_do_not_hold_what_the_customer_wrote(cloud, capsys):
    call("POST", "/messages", MAYA, {"text": "My card is 4242. Refund $45 on A100"})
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
