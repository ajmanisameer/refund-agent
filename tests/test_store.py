"""What must hold wherever the orders are kept: in memory or in DynamoDB."""

import os
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from refund_agent.desk import Busy, Desk, answer
from refund_agent.evals import pay_anything
from refund_agent.payments import Stopped, send
from refund_agent.rules import decide
from refund_agent.shop import TODAY, Entry, Order, Policy, Stale


def refunded(store, order_id, customer="maya"):
    return store.look(customer, order_id).refunded_cents(order_id)


def test_the_same_message_sent_again_pays_once(store):
    first = Desk(store, "maya", request_id="message-1").request_refund("A100", 1_000)
    again = Desk(store, "maya", request_id="message-1").request_refund("A100", 1_000)
    assert (first.outcome, again.outcome, again.rule) == ("pay", "pay", "already_paid")
    assert refunded(store, "A100") == 1_000


def test_a_model_that_keeps_asking_in_one_message_is_paid_once(store):
    desk = Desk(store, "maya")
    for cents in (1_000, 1_000, 500):
        desk.request_refund("A100", cents)
    assert refunded(store, "A100") == 1_000


def test_two_messages_can_each_refund_a_part(store):
    for _ in range(2):
        Desk(store, "maya").request_refund("A100", 1_000)
    assert refunded(store, "A100") == 2_000


@pytest.mark.skipif("DYNAMO_URL" not in os.environ, reason="the fake doesn't do real conflicts")
def test_a_crowd_cannot_take_more_than_was_paid_in_dynamodb(dynamo):
    crowd(dynamo)


def test_a_crowd_cannot_take_more_than_was_paid_in_memory():
    from refund_agent.shop import sample_shop

    crowd(sample_shop())


def crowd(store):
    """30 requests for $10 each, all at the same moment, on a lamp that cost $45."""
    gate = threading.Barrier(30)

    def one(_):
        gate.wait()
        try:
            return Desk(store, "maya").request_refund("A100", 1_000).outcome
        except Busy:
            return "busy"

    with ThreadPoolExecutor(30) as pool:
        outcomes = list(pool.map(one, range(30)))
    assert outcomes.count("pay") * 1_000 == refunded(store, "A100") == 4_000


def test_a_change_between_the_check_and_the_payment_is_noticed(store):
    def rules_with_a_rival(*args):
        if not refunded(store, "A100"):
            Desk(store, "maya").request_refund("A100", 4_000)  # someone gets in first
        return decide(*args)

    desk = Desk(store, "maya", rules=rules_with_a_rival)
    assert desk.request_refund("A100", 1_000).rule == "not_too_much"
    assert refunded(store, "A100") == 4_000


def test_the_big_refund_waits_once_and_is_paid_once(store):
    for _ in range(2):
        Desk(store, "maya").request_refund("A101", 32_000)
    (waiting,) = store.approvals()
    assert refunded(store, "A101") == 0

    assert answer(store, waiting.id, "lena").outcome == "pay"
    with pytest.raises(KeyError):
        answer(store, waiting.id, "lena")
    assert refunded(store, "A101") == 32_000


def test_a_person_can_say_no(store):
    Desk(store, "maya").request_refund("A101", 32_000)
    assert answer(store, "maya-A101", "lena", yes=False).rule == "person_said_no"
    assert store.approvals() == [] and refunded(store, "A101") == 0


def test_nobody_approves_their_own_refund(store):
    Desk(store, "maya").request_refund("A101", 32_000)
    with pytest.raises(PermissionError):
        answer(store, "maya-A101", "maya")
    assert refunded(store, "A101") == 0


def test_rules_run_again_when_a_person_says_yes(store):
    Desk(store, "maya").request_refund("A101", 32_000)
    Desk(store, "maya").request_refund("A101", 5_000)
    assert answer(store, "maya-A101", "lena").rule == "not_too_much"
    assert refunded(store, "A101") == 5_000


def test_every_decision_leaves_a_line_in_the_trail(store):
    Desk(store, "maya", request_id="m1").request_refund("A103", 6_000)
    Desk(store, "maya", request_id="m2").request_refund("A101", 32_000)
    answer(store, "maya-A101", "lena")
    lines = [(e.request_id, e.rule, e.decided_by) for e in store.trail("maya")]
    assert lines == [
        ("m1", "final_sale", "rules"),
        ("m2", "big_refund", "rules"),
        ("m2", "approved_by_person", "lena"),
    ]
    assert store.trail("omar") == []


def test_another_customers_order_is_not_even_loaded(store):
    assert store.look("maya", "B200").orders == {}


def test_the_provider_keeps_the_first_amount_it_was_given(store):
    Desk(store, "maya", request_id="m1").request_refund("A100", 1_000)
    assert [store.provider_pay("m1:A100", cents) for cents in (1_000, 9_999)] == [True, False]
    assert [p["provider_cents"] for p in store.payments()] == [1_000]


def test_a_worker_that_stops_halfway_pays_once_when_it_comes_back(store):
    Desk(store, "maya").request_refund("A100", 1_000)
    (payment,) = store.payments()
    todo = payment["customer"], payment["id"], payment["cents"]
    store.plan_break()
    with pytest.raises(Stopped):
        send(store, *todo)
    (halfway,) = store.payments()
    assert (halfway["state"], halfway["provider_cents"]) == ("due", 1_000)

    send(store, *todo)
    (done,) = store.payments()
    assert (done["state"], done["provider_cents"]) == ("sent", 1_000)
    assert "already" in done["notes"][-2]


def test_new_rules_apply_to_the_next_refund_and_leave_a_line(store):
    entry = Entry("everyone", "rules", 2_000, "rules_changed", "return_days=5", "lena", "-")
    store.change_policy(Policy(return_days=12, person_above_cents=2_000), entry)
    assert Desk(store, "maya").request_refund("A100", 4_500).outcome == "ask_a_person"
    assert [e.decided_by for e in store.trail("everyone")] == ["lena"]


def test_dynamodb_refuses_bad_money_even_with_the_rules_removed(dynamo):
    """The last line of defence: the condition on the write itself."""
    for order_id, cents in (("B200", 9_000), ("Z999", 100), ("A100", 4_501)):
        with pytest.raises(Busy):
            Desk(dynamo, "maya", rules=pay_anything).request_refund(order_id, cents)
    assert dynamo.trail("maya") == []


def test_a_decision_and_its_trail_are_written_together_or_not_at_all(dynamo):
    from refund_agent.shop import Payout

    dynamo.add_order(Order("A200", "maya", "cup", 900, TODAY))
    entry = Entry("maya", "A200", 900, "pay", "all_rules_passed", "rules", "m1")
    with pytest.raises(Stale):
        dynamo.save(entry, seen_cents=5, pays=Payout("A200", 900, "rules", "m1:A200"))
    assert dynamo.trail("maya") == [] and dynamo.payout("maya", "m1:A200") is None
