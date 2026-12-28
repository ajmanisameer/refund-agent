from fastapi.testclient import TestClient

from refund_agent.api import create_app
from refund_agent.models import PushoverModel
from refund_agent.shop import sample_shop

MAYA, STAFF = {"X-Customer": "maya"}, {"X-Staff": "lena"}


def test_big_refund_waits_for_a_person_and_is_paid_once():
    shop = sample_shop()
    web = TestClient(create_app(PushoverModel(), shop))
    ask = {"text": "Refund $320 on A101"}

    assert "passed it to our team" in web.post("/messages", json=ask, headers=MAYA).json()["reply"]
    web.post("/messages", json=ask, headers=MAYA)  # asking again
    waiting = web.get("/approvals", headers=STAFF).json()
    assert len(waiting) == 1 and shop.ledger == []

    url = f"/approvals/{waiting[0]['id']}"
    assert web.post(url, headers=STAFF).json()["outcome"] == "pay"
    assert web.post(url, headers=STAFF).status_code == 404
    assert [(p.cents, p.approved_by) for p in shop.ledger] == [(32_000, "lena")]


def test_a_message_without_a_login_is_rejected():
    web = TestClient(create_app(PushoverModel()))
    assert web.post("/messages", json={"text": "hi"}).status_code == 422
