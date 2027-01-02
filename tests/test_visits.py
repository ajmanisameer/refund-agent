"""Visitors, wherever their shops are kept."""

import time
from datetime import timedelta

import pytest

from refund_agent import visits as visits_module
from refund_agent.desk import Desk
from refund_agent.dynamo import DynamoVisits
from refund_agent.shop import TODAY, Entry, Policy
from refund_agent.visits import MemoryVisits


@pytest.fixture(params=["memory", "dynamo"])
def visits(request):
    if request.param == "memory":
        return MemoryVisits()
    return DynamoVisits(request.getfixturevalue("dynamo"))


def test_two_visitors_never_share_anything(visits):
    one, two = (visits.enter(visits.open(TODAY)) for _ in range(2))
    Desk(one, "maya").request_refund("A100", 4_500)
    Desk(one, "maya").request_refund("A101", 32_000)
    assert one.look("maya").refunded_cents("A100") == 4_500
    assert two.look("maya").refunded_cents("A100") == 0
    assert two.approvals() == two.trail("maya") == two.payments() == []


def test_a_visit_is_over_after_a_day(visits, monkeypatch):
    token = visits.open(TODAY)
    assert visits.enter(token) is not None
    now = time.time()
    monkeypatch.setattr(visits_module.time, "time", lambda: now + 86_401)
    assert visits.enter(token) is None


def test_a_made_up_token_opens_nothing(visits):
    visits.open(TODAY)
    for token in ("", "visit", "LIMITS", "x" * 43):
        assert visits.enter(token) is None


def test_a_limit_is_a_limit(visits):
    assert [visits.take("model", 2) for _ in range(4)] == [True, True, False, False]
    assert visits.take("something-else", 1)


def test_new_rules_last_for_the_visit_and_only_that_one(visits):
    token = visits.open(TODAY)
    entry = Entry("everyone", "rules", 5_000, "rules_changed", "return_days=9", "lena", "-")
    visits.enter(token).change_policy(Policy(9, 5_000), entry)
    assert visits.enter(token).policy == Policy(9, 5_000)
    assert visits.enter(visits.open(TODAY)).policy == Policy()


def test_orders_are_as_old_as_the_rules_need_them_to_be(visits):
    later = TODAY + timedelta(days=400)
    shop = visits.enter(visits.open(later))
    assert Desk(shop, "maya", later).request_refund("A100", 4_500).outcome == "pay"
