"""The web service behind the page. It is open to everyone.

A visitor opens a visit and gets a private shop. They can be any of its customers, or its manager,
because all of it is theirs. The model still only ever works for one customer at a time, and is
never told how to be another.
"""

import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import date
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field

from .agent import Turn, handle
from .desk import Busy, Desk, answer
from .models import Model, PushoverModel
from .payments import Stopped, send
from .replay import PAST, replay
from .shop import TODAY, Entry, Policy, Store
from .visits import Limits, MemoryVisits, Visits, visit_id

MANAGER = "lena"
NO_MORE = "That's all the messages for this visit. Thanks for trying it."
Customer = Literal["maya", "omar", "zara"]


class Said(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=500)


class Ask(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    history: list[Said] = Field(default=[], max_length=6)


class Answer(BaseModel):
    reply: str
    steps: list[dict]
    model: str  # who answered: the real model, or the stand-in


class Verdict(BaseModel):
    yes: bool = True


class NewRules(BaseModel):
    return_days: int = Field(ge=0, le=90)
    person_above_cents: int = Field(ge=0, le=50_000)


def work_here(shop: Store) -> None:
    """On a laptop there is no DynamoDB stream to start the worker, so this does."""
    for payment in shop.payments():
        while payment["state"] == "due":
            try:
                send(shop, payment["customer"], payment["id"], payment["cents"])
                break
            except Stopped:
                time.sleep(2)  # AWS also waits a moment before it tries again


def address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def create_app(
    model: Model,
    visits: Visits | None = None,
    limits: Limits | None = None,
    today: Callable[[], date] = lambda: TODAY,
    on_turn: Callable[[Turn, float], None] = lambda turn, seconds: None,
    worker: Callable[[Store], None] = work_here,
) -> FastAPI:
    app = FastAPI(title="refund-agent")
    visits = visits or MemoryVisits()
    limits = limits or Limits()
    stand_in = PushoverModel()

    def enter(x_visit: Annotated[str, Header(max_length=100)]) -> Store:
        shop = visits.enter(x_visit)
        if shop is None:
            raise HTTPException(401, "This visit is over. Start a new one.")
        return shop

    Visit = Annotated[Store, Depends(enter)]
    Token = Annotated[str, Header()]
    # The page makes this up once per message and sends the same one when it tries again.
    Key = Annotated[str | None, Header(pattern=r"^[A-Za-z0-9_-]{8,64}$")]

    @app.post("/visits")
    def open_visit(request: Request) -> dict:
        who = sha256(address(request).encode()).hexdigest()[:32]
        if not visits.take(f"visits-{who}", limits.visits_a_day_each):
            raise HTTPException(429, "You've started a lot of visits today. Try again tomorrow.")
        if not visits.take("visits", limits.visits_a_day):
            raise HTTPException(429, "The demo is full for today. Please come back tomorrow.")
        return {"visit": visits.open(today())}

    @app.get("/customers/{customer}/orders")
    def orders(shop: Visit, customer: Customer) -> list[dict]:
        mine = shop.look(customer)
        return [
            asdict(o) | {"refunded_cents": mine.refunded_cents(o.id)} for o in mine.orders.values()
        ]

    @app.post("/customers/{customer}/messages")
    def message(
        shop: Visit,
        x_visit: Token,
        customer: Customer,
        ask: Ask,
        after: BackgroundTasks,
        idempotency_key: Key = None,
    ) -> Answer:
        if not visits.take(f"messages-{visit_id(x_visit)}", limits.messages_a_visit):
            raise HTTPException(429, NO_MORE)
        # One message can call the model several times. Counting messages keeps one answer from
        # being half the model and half the stand-in.
        real = not isinstance(model, PushoverModel) and visits.take(
            "model", limits.model_messages_a_day
        )
        answering = model if real else stand_in
        once = {"request_id": idempotency_key} if idempotency_key else {}
        history = [said.model_dump() for said in ask.history]
        started = time.perf_counter()
        try:
            turn = handle(answering, Desk(shop, customer, today(), **once), ask.text, history)
        except Busy:
            raise HTTPException(503, "Busy. Send it again with the same key.") from None
        on_turn(turn, time.perf_counter() - started)
        after.add_task(worker, shop)
        return Answer(reply=turn.reply, steps=turn.steps, model=answering.name)

    @app.get("/customers/{customer}/trail")
    def trail(shop: Visit, customer: Customer | Literal["everyone"]) -> list[dict]:
        return [asdict(e) for e in shop.trail(customer)]

    @app.get("/approvals")
    def approvals(shop: Visit) -> list[dict]:
        return [asdict(a) for a in shop.approvals()]

    @app.post("/approvals/{approval_id}")
    def verdict(
        shop: Visit, approval_id: str, after: BackgroundTasks, said: Verdict | None = None
    ) -> dict:
        try:
            decision = answer(shop, approval_id, MANAGER, (said or Verdict()).yes, today())
            after.add_task(worker, shop)
            return asdict(decision)
        except KeyError:
            raise HTTPException(404, "Nothing is waiting under that id.") from None
        except Busy:
            raise HTTPException(503, "Busy. Try again.") from None

    @app.get("/rules")
    def rules(shop: Visit) -> dict:
        return asdict(shop.policy)

    @app.post("/rules/try")
    def try_rules(shop: Visit, new: NewRules) -> dict:
        """What these rules would have done with past requests. Changes nothing."""
        return {"requests": len(PAST), **replay(shop.policy, Policy(**new.model_dump()))}

    @app.post("/rules")
    def change_rules(shop: Visit, new: NewRules) -> dict:
        policy = Policy(**new.model_dump())
        rule = f"return_days={policy.return_days}"
        entry = Entry(
            "everyone", "rules", policy.person_above_cents, "rules_changed", rule, MANAGER, "-"
        )
        shop.change_policy(policy, entry)
        return asdict(policy)

    @app.get("/payments")
    def payments(shop: Visit) -> list[dict]:
        return shop.payments()

    @app.post("/payments/break")
    def break_a_payment(shop: Visit, x_visit: Token, after: BackgroundTasks) -> dict:
        """Refund $5 on the bookshelf, and stop the payment worker halfway."""
        if not visits.take(f"messages-{visit_id(x_visit)}", limits.messages_a_visit):
            raise HTTPException(429, NO_MORE)
        shop.plan_break()  # first, because the worker can start the moment a payout is saved
        try:
            decision = Desk(shop, "maya", today()).request_refund("A105", 500)
        except Busy:
            shop.take_break()
            raise HTTPException(503, "Busy. Try again.") from None
        if decision.outcome != "pay":
            shop.take_break()
        after.add_task(worker, shop)
        return asdict(decision)

    return app
