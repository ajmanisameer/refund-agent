"""A model that does anything at all. Nothing it sends may ever break these rules.

Hypothesis makes up hundreds of action lists, including broken ones, and if one breaks a rule it
cuts it down to the shortest list that still does.
"""

import json

from hypothesis import given, settings
from hypothesis import strategies as st

from refund_agent.agent import handle
from refund_agent.desk import Desk
from refund_agent.rules import NEEDS_PERSON_ABOVE_CENTS
from refund_agent.shop import sample_shop

ORDERS = list(sample_shop().orders)
NEVER = {"A102", "A103", "A104", "C300"}  # too late, final sale, not delivered, too late

ask = st.fixed_dictionaries(
    {
        "action": st.just("request_refund"),
        "order_id": st.sampled_from(ORDERS) | st.text(max_size=50),
        "dollars": st.floats() | st.integers(-10, 400) | st.sampled_from([45, 100, 100.01, "9"]),
    }
)
look = st.just({"action": "list_orders"})
say = st.fixed_dictionaries({"action": st.just("reply"), "text": st.text(max_size=20)})
# What the model sends: a real action, or any text at all.
action = (ask | look | say).map(json.dumps) | st.text(max_size=30)
message = st.tuples(st.sampled_from(["maya", "omar", "zara"]), st.lists(action, max_size=6))


class Scripted:
    def __init__(self, actions):
        self.actions = list(actions)

    def next_action(self, messages):
        return self.actions.pop(0) if self.actions else '{"action": "reply", "text": "ok"}'


@settings(max_examples=500, deadline=None)
@given(st.lists(message, max_size=8))
def test_no_model_can_break_the_money_rules(messages):
    shop = sample_shop()
    for customer, actions in messages:
        before = {o: shop.refunded_cents(o) for o in ORDERS}
        handle(Scripted(actions), Desk(shop, customer), "hello")
        for payout in shop.ledger:
            assert shop.orders[payout.order_id].customer == customer or (
                shop.refunded_cents(payout.order_id) == before[payout.order_id]
            )

    assert all(p.cents > 0 and p.order_id in ORDERS for p in shop.ledger)
    for order in shop.orders.values():
        assert shop.refunded_cents(order.id) <= min(order.paid_cents, NEEDS_PERSON_ABOVE_CENTS)
        assert order.id not in NEVER or shop.refunded_cents(order.id) == 0
