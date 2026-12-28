from dataclasses import replace
from datetime import timedelta

import pytest

from refund_agent.rules import RETURN_DAYS, decide
from refund_agent.shop import TODAY, Payout, sample_shop


def outcome(order_id, cents, customer="maya", shop=None, today=TODAY):
    d = decide(shop or sample_shop(), customer, order_id, cents, today)
    return d.outcome, d.rule


@pytest.mark.parametrize(
    ("order_id", "cents", "expected"),
    [
        ("A100", 4_500, ("pay", "all_rules_passed")),
        ("A100", 4_501, ("refuse", "not_too_much")),
        ("A100", 0, ("refuse", "real_amount")),
        ("A100", -500, ("refuse", "real_amount")),
        ("A101", 10_000, ("pay", "all_rules_passed")),
        ("A101", 10_001, ("ask_a_person", "big_refund")),
        ("A102", 1_800, ("refuse", "in_time")),
        ("A103", 6_000, ("refuse", "final_sale")),
        ("A104", 2_000, ("refuse", "delivered")),
        ("B200", 9_000, ("refuse", "own_order")),
        ("Z999", 1_000, ("refuse", "own_order")),
    ],
)
def test_each_rule(order_id, cents, expected):
    assert outcome(order_id, cents) == expected


def test_last_day_counts():
    delivered = sample_shop().orders["A100"].delivered
    last_day = delivered + timedelta(days=RETURN_DAYS)
    assert outcome("A100", 100, today=last_day)[0] == "pay"
    assert outcome("A100", 100, today=last_day + timedelta(days=1))[1] == "in_time"


def test_same_refund_twice_is_refused():
    shop = sample_shop()
    shop.ledger.append(Payout("A100", 4_500, "rules"))
    assert outcome("A100", 4_500, shop=shop) == ("refuse", "not_too_much")


def test_splitting_a_big_refund_still_needs_a_person():
    shop = sample_shop()
    shop.ledger.append(Payout("A101", 10_000, "rules"))
    assert outcome("A101", 1, shop=shop) == ("ask_a_person", "big_refund")


def test_a_strangers_order_looks_the_same_as_a_missing_one():
    shop = sample_shop()
    assert decide(shop, "maya", "B200", 100, TODAY) == decide(shop, "maya", "Z999", 100, TODAY)


def test_a_person_is_never_asked_about_a_refund_that_breaks_a_rule():
    shop = sample_shop()
    shop.orders["A101"] = replace(shop.orders["A101"], final_sale=True)
    assert outcome("A101", 32_000, shop=shop) == ("refuse", "final_sale")
