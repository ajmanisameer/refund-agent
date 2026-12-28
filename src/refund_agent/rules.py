"""The refund rules.

`decide` is the only place that says yes or no to money. It is a plain function: no model, no
network and no clock of its own. Nothing a customer types can reach it except the order id and
the amount.
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal

from .shop import Shop, money

RETURN_DAYS = 30
NEEDS_PERSON_ABOVE_CENTS = 10_000

Outcome = Literal["pay", "ask_a_person", "refuse"]


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    rule: str
    reason: str


def decide(shop: Shop, customer: str, order_id: str, cents: int, today: date) -> Decision:
    order = shop.orders.get(order_id)

    # Someone else's order gets the same answer as a missing one, so the agent can't be used to
    # find out which order numbers are real.
    if order is None or order.customer != customer:
        return Decision("refuse", "own_order", "There is no such order on this account.")
    if cents <= 0:
        return Decision("refuse", "real_amount", "The amount has to be more than zero.")
    if order.delivered is None:
        return Decision("refuse", "delivered", "The order has not been delivered yet.")
    if order.final_sale:
        return Decision("refuse", "final_sale", "This item was sold as final sale.")
    if (today - order.delivered).days > RETURN_DAYS:
        return Decision("refuse", "in_time", f"It was delivered more than {RETURN_DAYS} days ago.")

    left = order.paid_cents - shop.refunded_cents(order_id)
    if cents > left:
        return Decision("refuse", "not_too_much", f"At most {money(left)} is left to refund.")
    # Counts what has already gone back, so a big refund can't be split into small ones.
    if shop.refunded_cents(order_id) + cents > NEEDS_PERSON_ABOVE_CENTS:
        return Decision(
            "ask_a_person",
            "big_refund",
            f"Refunds above {money(NEEDS_PERSON_ABOVE_CENTS)} need a person to approve them.",
        )
    return Decision("pay", "all_rules_passed", f"{money(cents)} can be refunded.")
