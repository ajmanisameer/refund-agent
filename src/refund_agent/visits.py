"""Visitors. There is no login: each one gets a private copy of the shop, which is gone in a day.

The visitor holds a long random token, and the shop is filed under a hash of it. So nobody can guess
their way into someone else's shop, and the token itself is never stored or logged.
"""

import secrets
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
from typing import Protocol

from .shop import Shop, Store, sample_shop

VISIT_SECONDS = 24 * 60 * 60


@dataclass(frozen=True)
class Limits:
    """The page is open to everyone, so these decide how much anyone can use up."""

    messages_a_visit: int = 30
    visits_a_day_each: int = 20  # from one internet address
    visits_a_day: int = 500
    model_messages_a_day: int = 300  # from everyone together. After that the stand-in answers


class Visits(Protocol):
    def open(self, today: date) -> str:
        """Fill a new shop with the sample orders. Returns the visitor's token."""

    def enter(self, token: str) -> Store | None:
        """The shop that belongs to this token, or None if there is none or its day is over."""

    def take(self, name: str, limit: int) -> bool:
        """Use up one of `limit`. False once they are all gone. Counts last a day at most."""


def new_token() -> str:
    return secrets.token_urlsafe(32)


def visit_id(token: str) -> str:
    return sha256(token.encode()).hexdigest()[:32]


@dataclass
class MemoryVisits:
    shops: dict[str, tuple[Shop, float]] = field(default_factory=dict)
    taken: Counter = field(default_factory=Counter)

    def open(self, today: date) -> str:
        now = time.time()
        self.shops = {k: v for k, v in self.shops.items() if v[1] > now}
        token = new_token()
        self.shops[visit_id(token)] = sample_shop(today), now + VISIT_SECONDS
        return token

    def enter(self, token: str) -> Shop | None:
        shop, ends = self.shops.get(visit_id(token), (None, 0))
        return shop if ends > time.time() else None

    def take(self, name: str, limit: int) -> bool:
        if self.taken[name] >= limit:
            return False
        self.taken[name] += 1
        return True
