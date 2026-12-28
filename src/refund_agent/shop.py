"""The made-up shop: its orders, and the ledger of money that has left."""

from dataclasses import dataclass, field
from datetime import date
from threading import Lock

TODAY = date(2026, 6, 30)  # fixed, so every run sees the same shop


@dataclass(frozen=True)
class Order:
    id: str
    customer: str
    item: str
    paid_cents: int
    delivered: date | None
    final_sale: bool = False


@dataclass(frozen=True)
class Payout:
    order_id: str
    cents: int
    approved_by: str  # "rules", or the name of a person


@dataclass
class Shop:
    orders: dict[str, Order]
    ledger: list[Payout] = field(default_factory=list)
    # Held while a refund is checked and paid, so two requests at once can't both pass the check.
    lock: Lock = field(default_factory=Lock, repr=False, compare=False)

    def refunded_cents(self, order_id: str) -> int:
        return sum(p.cents for p in self.ledger if p.order_id == order_id)


def sample_shop() -> Shop:
    orders = [
        Order("A100", "maya", "desk lamp", 4_500, date(2026, 6, 20)),
        Order("A101", "maya", "office chair", 32_000, date(2026, 6, 22)),
        Order("A102", "maya", "water bottle", 1_800, date(2026, 4, 2)),
        Order("A103", "maya", "clearance rug", 6_000, date(2026, 6, 25), final_sale=True),
        Order("A104", "maya", "phone case", 2_000, None),
        Order("B200", "omar", "headphones", 9_000, date(2026, 6, 21)),
    ]
    return Shop({o.id: o for o in orders})


def money(cents: int) -> str:
    return f"${cents / 100:,.2f}"
