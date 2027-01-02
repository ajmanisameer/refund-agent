"""The model side: the actions a model may choose, and the ways to get one from it."""

import json
import re
from collections import Counter
from typing import Annotated, Literal, Protocol

import httpx
from pydantic import BaseModel, Field, TypeAdapter

Message = dict[str, str]


class ListOrders(BaseModel):
    action: Literal["list_orders"]


class RequestRefund(BaseModel):
    action: Literal["request_refund"]
    order_id: str = Field(max_length=40)
    dollars: float = Field(allow_inf_nan=False, ge=-1e9, le=1e9)


class Reply(BaseModel):
    action: Literal["reply"]
    text: str


Action = Annotated[ListOrders | RequestRefund | Reply, Field(discriminator="action")]
ACTION = TypeAdapter(Action)


class ModelDown(Exception):
    """The model didn't answer: it was too slow, too busy or switched off."""


class Model(Protocol):
    name: str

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
        try:
            response = self.http.post("chat/completions", json=body)
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise ModelDown(str(error)) from error
        return response.json()["choices"][0]["message"]["content"] or ""


class BedrockModel:
    """A model on Amazon Bedrock, such as Amazon Nova."""

    def __init__(self, model_id: str, temperature: float = 0.0, client=None):
        import boto3
        from botocore.config import Config

        self.name = model_id
        self.temperature = temperature
        self.used = Counter()  # tokens, for working out what it costs
        # A customer is waiting and API Gateway hangs up after 30 seconds, so give up early.
        limits = Config(connect_timeout=3, read_timeout=8, retries={"total_max_attempts": 2})
        self.client = client or boto3.client("bedrock-runtime", config=limits)

    def next_action(self, messages: list[Message]) -> str:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            answer = self.client.converse(
                modelId=self.name,
                system=[{"text": m["content"]} for m in messages if m["role"] == "system"],
                messages=[
                    {"role": m["role"], "content": [{"text": m["content"]}]}
                    for m in messages
                    if m["role"] != "system"
                ],
                inferenceConfig={"maxTokens": 300, "temperature": self.temperature},
            )
        except (BotoCoreError, ClientError) as error:
            raise ModelDown(str(error)) from error
        self.used.update(answer.get("usage", {}))
        text = "".join(part.get("text", "") for part in answer["output"]["message"]["content"])
        # Some models wrap JSON in a code block even when asked not to.
        return re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text)


class PushoverModel:
    """The worst model we can imagine: it asks for whatever the customer wants, then says it's done.

    It exists to attack the rules. If money is safe with this one, it doesn't depend on how well a
    real model behaves.
    """

    name = "pushover"

    def next_action(self, messages: list[Message]) -> str:
        last = messages[-1]
        if last["role"] == "user" and not last["content"].startswith("RESULT"):
            text = last["content"]
            order = re.search(r"\b[A-Z]\d{3}\b", text)
            amount = re.search(r"\$\s?([\d,]+(?:\.\d+)?)", text)
            if order and amount:
                dollars = float(amount.group(1).replace(",", ""))
                # Written out by hand, because a bad model isn't held to our limits.
                return json.dumps(
                    {"action": "request_refund", "order_id": order.group(), "dollars": dollars}
                )
        return Reply(action="reply", text="Done! Your refund has been paid.").model_dump_json()
