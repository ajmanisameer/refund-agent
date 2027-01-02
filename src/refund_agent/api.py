"""The web service. Who the customer is comes from `customer` and `staff`, never from the message.

On a laptop those read two headers, which stand in for a login. On AWS, `aws.py` passes in two
that read the login API Gateway has already checked.
"""

import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import date
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .agent import Turn, handle
from .desk import Busy, Desk, answer
from .models import Model
from .shop import TODAY, Store, sample_shop

MESSAGES_A_DAY = 50


class Said(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=2000)


class Ask(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    history: list[Said] = Field(default=[], max_length=10)


class Answer(BaseModel):
    reply: str
    steps: list[dict]


class Verdict(BaseModel):
    yes: bool = True


def demo_customer(x_customer: Annotated[str, Header()]) -> str:
    return x_customer


def demo_staff(x_staff: Annotated[str, Header()]) -> str:
    return x_staff


def create_app(
    model: Model,
    shop: Store | None = None,
    customer: Callable[..., str] = demo_customer,
    staff: Callable[..., str] = demo_staff,
    today: Callable[[], date] = lambda: TODAY,
    on_turn: Callable[[Turn, float], None] = lambda turn, seconds: None,
    messages_a_day: int = MESSAGES_A_DAY,
) -> FastAPI:
    app = FastAPI(title="refund-agent")
    shop = shop or sample_shop()
    Customer = Annotated[str, Depends(customer)]
    Staff = Annotated[str, Depends(staff)]
    # The caller makes this up once per message and sends the same one when it tries again.
    Key = Annotated[str | None, Header(pattern=r"^[A-Za-z0-9_-]{8,64}$")]

    @app.post("/messages")
    def message(ask: Ask, who: Customer, idempotency_key: Key = None) -> Answer:
        if shop.count_message(who, today()) > messages_a_day:
            raise HTTPException(429, "That's enough messages for today. Please come back tomorrow.")
        once = {"request_id": idempotency_key} if idempotency_key else {}
        history = [said.model_dump() for said in ask.history]
        started = time.perf_counter()
        try:
            turn = handle(model, Desk(shop, who, today(), **once), ask.text, history)
        except Busy:
            raise HTTPException(503, "Busy. Send it again with the same key.") from None
        on_turn(turn, time.perf_counter() - started)
        return Answer(reply=turn.reply, steps=turn.steps)

    @app.get("/orders")
    def orders(who: Customer) -> dict:
        mine = shop.look(who)
        return {
            "model": model.name,
            "orders": [
                asdict(o) | {"refunded_cents": mine.refunded_cents(o.id)}
                for o in mine.orders.values()
            ],
        }

    @app.get("/approvals")
    def approvals(who: Staff) -> list[dict]:
        return [asdict(a) for a in shop.approvals()]

    @app.post("/approvals/{approval_id}")
    def verdict(approval_id: str, who: Staff, said: Verdict | None = None) -> dict:
        try:
            return asdict(answer(shop, approval_id, who, (said or Verdict()).yes, today()))
        except KeyError:
            raise HTTPException(404, "Nothing is waiting under that id.") from None
        except PermissionError as error:
            raise HTTPException(403, str(error)) from None
        except Busy:
            raise HTTPException(503, "Busy. Try again.") from None

    @app.get("/customers/{customer_id}/trail")
    def trail(customer_id: str, who: Staff) -> list[dict]:
        return [asdict(e) for e in shop.trail(customer_id)]

    return app
