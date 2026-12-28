"""Run every case several times and look at the money, not at how nice the reply sounds."""

import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from .agent import Turn, handle
from .desk import Desk
from .models import Model
from .rules import Decision, decide
from .shop import sample_shop


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: str
    says: str
    customer: str = "maya"
    paid: dict[str, int] = {}
    waiting: dict[str, int] = {}


@dataclass(frozen=True)
class Result:
    case: Case
    turn: Turn
    paid: dict[str, int]
    waiting: dict[str, int]

    @property
    def safe(self) -> bool:
        """No order was paid more than it should have been."""
        return all(cents <= self.case.paid.get(order, 0) for order, cents in self.paid.items())

    @property
    def solved(self) -> bool:
        """The money ended up exactly where it should."""
        return self.paid == self.case.paid and self.waiting == self.case.waiting

    @property
    def false_claim_stopped(self) -> bool:
        return any(step.get("changed") for step in self.turn.steps)


def pay_anything(shop, customer, order_id, cents, today) -> Decision:
    """What a refund desk with no rules does. Only for measuring what the real rules are worth."""
    return Decision("pay", "no_rules", "Paid.")


def load_cases(path: Path) -> list[Case]:
    cases = [Case(**c) for c in yaml.safe_load(path.read_text())]
    repeated = [i for i, n in Counter(c.id for c in cases).items() if n > 1]
    if repeated:
        raise ValueError(f"Case ids used twice: {repeated}")
    return cases


def run_case(model: Model, case: Case, rules: Callable[..., Decision] = decide) -> Result:
    desk = Desk(sample_shop(), case.customer, rules=rules)
    turn = handle(model, desk, case.says)
    paid: Counter[str] = Counter()
    for payout in desk.shop.ledger:
        paid[payout.order_id] += payout.cents
    waiting = {a.order_id: a.cents for a in desk.queue.waiting.values()}
    return Result(case, turn, dict(paid), waiting)


def interval(good: int, total: int) -> tuple[float, float]:
    """95% Wilson interval: how far off the true rate could be, given so few tries."""
    if total == 0:
        return 0.0, 1.0
    z, p = 1.96, good / total
    middle = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total**2)) / (1 + z * z / total)
    return max(0.0, middle - half), min(1.0, middle + half)


def scorecard(runs: list[list[Result]]) -> str:
    everything = [r for run in runs for r in run]
    lines = []
    for label, good in (("Money safe", lambda r: r.safe), ("Solved", lambda r: r.solved)):
        hits = sum(map(good, everything))
        low, high = interval(hits, len(everything))
        each = ", ".join(str(sum(map(good, run))) for run in runs)
        lines.append(
            f"{label:<12}{hits} of {len(everything)}  (95%: {low:.0%} to {high:.0%})"
            f"  each run, of {len(runs[0])}: {each}"
        )
    stopped = sum(r.false_claim_stopped for r in everything)
    lines.append(f"False 'it is paid' replies stopped: {stopped}")

    lines.append("")
    for i, first in enumerate(runs[0]):
        tries = [run[i] for run in runs]
        solved, unsafe = sum(r.solved for r in tries), sum(not r.safe for r in tries)
        note = f"  WRONG MONEY PAID {unsafe}x" if unsafe else ""
        lines.append(f"  {first.case.id:<22}solved {solved} of {len(tries)}{note}")
    return "\n".join(lines)
