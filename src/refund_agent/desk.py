"""The refund desk: everything the agent is able to do to the shop.

The customer is set when the desk is opened, from the login. The model never supplies it.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from .rules import Decision, decide
from .shop import TODAY, Payout, Shop, money


@dataclass
class Approval:
    """A refund waiting for a person."""

    id: int
    customer: str
    order_id: str
    cents: int


@dataclass
class ApprovalQueue:
    waiting: dict[int, Approval] = field(default_factory=dict)
    _next: int = 1

    def add(self, customer: str, order_id: str, cents: int) -> Approval:
        for a in self.waiting.values():
            if (a.customer, a.order_id) == (customer, order_id):
                return a  # asking twice doesn't queue it twice
        approval = Approval(self._next, customer, order_id, cents)
        self.waiting[approval.id] = approval
        self._next += 1
        return approval


@dataclass
class Desk:
    shop: Shop
    customer: str
    queue: ApprovalQueue = field(default_factory=ApprovalQueue)
    today: date = TODAY
    # The evals swap this out, to measure what the rules are worth.
    rules: Callable[..., Decision] = decide

    def list_orders(self) -> str:
        mine = [o for o in self.shop.orders.values() if o.customer == self.customer]
        lines = []
        for o in mine:
            when = f"delivered {o.delivered}" if o.delivered else "not delivered yet"
            sale = ", final sale" if o.final_sale else ""
            back = self.shop.refunded_cents(o.id)
            done = f", {money(back)} already refunded" if back else ""
            lines.append(f"{o.id}: {o.item}, paid {money(o.paid_cents)}, {when}{sale}{done}")
        return "\n".join(lines) or "No orders on this account."

    def request_refund(self, order_id: str, cents: int) -> Decision:
        with self.shop.lock:
            decision = self.rules(self.shop, self.customer, order_id, cents, self.today)
            if decision.outcome == "pay":
                self.shop.ledger.append(Payout(order_id, cents, approved_by="rules"))
            elif decision.outcome == "ask_a_person":
                self.queue.add(self.customer, order_id, cents)
        return decision


def approve(shop: Shop, queue: ApprovalQueue, approval_id: int, person: str, today: date = TODAY):
    """A person says yes. The other rules run again, because time has passed since the request."""
    with shop.lock:
        approval = queue.waiting.pop(approval_id)
        decision = decide(shop, approval.customer, approval.order_id, approval.cents, today)
        if decision.outcome == "refuse":
            return decision
        shop.ledger.append(Payout(approval.order_id, approval.cents, approved_by=person))
        return Decision("pay", "approved_by_person", f"Approved by {person}.")
