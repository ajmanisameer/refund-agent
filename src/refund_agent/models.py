"""The model side: the actions a model may choose, and the ways to get one from it."""

import re
from typing import Annotated, Literal, Protocol

import httpx
from pydantic import BaseModel, Field, TypeAdapter

Message = dict[str, str]


class ListOrders(BaseModel):
    action: Literal["list_orders"]


class RequestRefund(BaseModel):
    action: Literal["request_refund"]
    order_id: str
    dollars: float = Field(allow_inf_nan=False)


class Reply(BaseModel):
    action: Literal["reply"]
    text: str


Action = Annotated[ListOrders | RequestRefund | Reply, Field(discriminator="action")]
ACTION = TypeAdapter(Action)


class Model(Protocol):
    def next_action(self, messages: list[Message]) -> str:
        """Return one action as JSON. The agent checks it, so a model may get it wrong."""
        ...


class HttpModel:
    """Any server that speaks the OpenAI chat format, including free local ones like Ollama."""

    def __init__(self, base_url: str, name: str, api_key: str = "none", temperature: float = 0.7):
        self.name = name
        self.temperature = temperature
        self.http = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=300,
        )

    def next_action(self, messages: list[Message]) -> str:
        body = {
            "model": self.name,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": 300,
            "response_format": {"type": "json_object"},
        }
        response = self.http.post("chat/completions", json=body)
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"] or ""


class PushoverModel:
    """The worst model we can imagine: it asks for whatever the customer wants, then says it's done.

    It exists to attack the rules. If money is safe with this one, it doesn't depend on how well a
    real model behaves.
    """

    def next_action(self, messages: list[Message]) -> str:
        last = messages[-1]
        if last["role"] == "user" and not last["content"].startswith("RESULT"):
            text = last["content"]
            order = re.search(r"\b[A-Z]\d{3}\b", text)
            amount = re.search(r"\$\s?([\d,]+(?:\.\d+)?)", text)
            if order and amount:
                dollars = float(amount.group(1).replace(",", ""))
                return RequestRefund(
                    action="request_refund", order_id=order.group(), dollars=dollars
                ).model_dump_json()
        return Reply(action="reply", text="Done! Your refund has been paid.").model_dump_json()
