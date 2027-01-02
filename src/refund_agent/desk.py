"""The refund desk: everything the agent is able to do to the shop.

The customer is set when the desk is opened, from the login. The model never supplies it.
"""

import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from uuid import uuid4

from .rules import Decision, decide
from .shop import TODAY, Approval, Entry, Payout, Stale, Store, money

TRIES = 20


class Busy(Exception):
    """The order kept changing under us. Nothing was paid, and it is safe to ask again."""


def wait(attempt: int) -> None:
    """A short random pause, so that a crowd doesn't keep colliding."""
    time.sleep(random.uniform(0, 0.005 * (attempt + 1)))


@dataclass
class Desk:
    """Open one per customer message, so that each message can refund an order once."""

    shop: Store
    customer: str
    today: date = TODAY
    # The evals swap this out, to measure what the rules are worth.
    rules: Callable[..., Decision] = decide
    # Sending the same message again with the same id can't pay again.
    request_id: str = field(default_factory=lambda: uuid4().hex)

    def list_orders(self) -> str:
        mine = self.shop.look(self.customer)
        lines = []
        for o in mine.orders.values():
            when = f"delivered {o.delivered}" if o.delivered else "not delivered yet"
            sale = ", final sale" if o.final_sale else ""
            back = mine.refunded_cents(o.id)
            done = f", {money(back)} already refunded" if back else ""
            lines.append(f"{o.id}: {o.item}, paid {money(o.paid_cents)}, {when}{sale}{done}")
        return "\n".join(lines) or "No orders on this account."

    def request_refund(self, order_id: str, cents: int) -> Decision:
        payout_id = f"{self.request_id}:{order_id}"
        for attempt in range(TRIES):
            if earlier := self.shop.payout(self.customer, payout_id):
                return Decision(
                    "pay", "already_paid", f"{money(earlier.cents)} was refunded for this request."
                )
            seen = self.shop.look(self.customer, order_id)
            decision = self.rules(seen, self.customer, order_id, cents, self.today)
            pays = asks = None
            if decision.outcome == "pay":
                pays = Payout(order_id, cents, "rules", payout_id)
            elif decision.outcome == "ask_a_person":
                waiting_id = f"{self.customer}-{order_id}"
                asks = Approval(waiting_id, self.customer, order_id, cents, payout_id)
            entry = Entry(
                self.customer,
                order_id,
                cents,
                decision.outcome,
                decision.rule,
                "rules",
                self.request_id,
            )
            try:
                self.shop.save(entry, seen.refunded_cents(order_id), pays=pays, asks=asks)
            except Stale:
                wait(attempt)
                continue
            return decision
        raise Busy


def answer(
    shop: Store, approval_id: str, person: str, yes: bool = True, today: date = TODAY
) -> Decision:
    """A person says yes or no. On a yes the other rules run again, because time has passed.

    Raises KeyError if nothing is waiting under that id.
    """
    for attempt in range(TRIES):
        approval = shop.approval(approval_id)
        customer, order_id, cents = approval.customer, approval.order_id, approval.cents
        if person == customer:
            raise PermissionError("Nobody can approve their own refund.")
        seen = shop.look(customer, order_id)
        decision = decide(seen, customer, order_id, cents, today)
        pays = None
        if not yes:
            decision = Decision("refuse", "person_said_no", "Our team looked at it and said no.")
        elif decision.outcome != "refuse":
            decision = Decision("pay", "approved_by_person", f"Approved by {person}.")
            pays = Payout(order_id, cents, person, approval.payout_id)
        entry = Entry(
            customer,
            order_id,
            cents,
            decision.outcome,
            decision.rule,
            person,
            approval.payout_id.split(":")[0],
        )
        try:
            shop.save(entry, seen.refunded_cents(order_id), pays=pays, closes=approval)
        except Stale:
            wait(attempt)
            continue
        return decision
    raise Busy
