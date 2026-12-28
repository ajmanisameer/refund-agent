"""The web service. The two headers stand in for a real login, which a demo doesn't have."""

from typing import Annotated

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .agent import handle
from .desk import ApprovalQueue, Desk, approve
from .models import Model
from .shop import Shop, sample_shop


class Ask(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class Answer(BaseModel):
    reply: str
    steps: list[dict]


def create_app(model: Model, shop: Shop | None = None) -> FastAPI:
    app = FastAPI(title="refund-agent")
    shop = shop or sample_shop()
    queue = ApprovalQueue()

    @app.post("/messages")
    def message(ask: Ask, x_customer: Annotated[str, Header()]) -> Answer:
        turn = handle(model, Desk(shop, x_customer, queue), ask.text)
        return Answer(reply=turn.reply, steps=turn.steps)

    @app.get("/approvals")
    def approvals(x_staff: Annotated[str, Header()]) -> list[dict]:
        return [vars(a) for a in queue.waiting.values()]

    @app.post("/approvals/{approval_id}")
    def say_yes(approval_id: int, x_staff: Annotated[str, Header()]) -> dict:
        try:
            return vars(approve(shop, queue, approval_id, person=x_staff))
        except KeyError:
            raise HTTPException(404, "Nothing is waiting under that number.") from None

    return app
