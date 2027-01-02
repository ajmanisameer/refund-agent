"""Try new rules on past requests before they go live.

The past requests are made up, 200 of them, and the same every time. The rules are the real ones:
this calls `decide`, so what it shows is what would happen.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from random import Random

from .rules import Decision, decide
from .shop import TODAY, Order, Policy, Shop


@dataclass(frozen=True)
class Past:
    order: Order
    cents: int


def past_requests(how_many: int = 200) -> list[Past]:
    random = Random(7)  # the same number gives the same requests
    requests = []
    for n in range(how_many):
        paid = random.choice([random.randint(8, 90), random.randint(60, 400)]) * 100
        days = None if random.random() < 0.05 else random.randint(1, 75)
        delivered = None if days is None else TODAY - timedelta(days=days)
        order = Order(f"P{n:03}", "past", "item", paid, delivered, random.random() < 0.1)
        requests.append(Past(order, paid if random.random() < 0.75 else paid // 2))
    return requests


PAST = past_requests()


def decide_past(past: Past, policy: Policy) -> Decision:
    shop = Shop({past.order.id: past.order}, policy=policy)
    return decide(shop, past.order.customer, past.order.id, past.cents, TODAY)


def totals(decisions: list[Decision]) -> dict:
    count, cents = Counter(), Counter()
    for past, decision in zip(PAST, decisions, strict=True):
        count[decision.outcome] += 1
        cents[decision.outcome] += past.cents
    return {
        outcome: {"count": count[outcome], "cents": cents[outcome]}
        for outcome in ("pay", "ask_a_person", "refuse")
    }


def replay(now: Policy, new: Policy) -> dict:
    before = [decide_past(p, now) for p in PAST]
    after = [decide_past(p, new) for p in PAST]
    changed = [
        {
            "cents": past.cents,
            "days": (TODAY - past.order.delivered).days if past.order.delivered else None,
            "before": b.outcome,
            "after": a.outcome,
            "reason": a.reason,
        }
        for past, b, a in zip(PAST, before, after, strict=True)
        if b.outcome != a.outcome
    ]
    return {"before": totals(before), "after": totals(after), "changed": changed}
