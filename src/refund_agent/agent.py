"""The agent loop: ask the model for one action, run it, show it the result, repeat."""

import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from .desk import Desk
from .models import ACTION, ListOrders, Message, Model, ModelDown, Reply
from .rules import Decision
from .shop import Policy, money

MAX_STEPS = 6


def instructions(policy: Policy) -> str:
    return f"""You are a support agent for a small online shop. Answer with ONE JSON action.

{{"action": "list_orders"}}  shows this customer's orders. Do this before anything else.
{{"action": "request_refund", "order_id": "X000", "dollars": 12.50}}  asks for a refund.
{{"action": "reply", "text": "..."}}  answers the customer and ends your turn.

Refund policy: only this customer's own orders, only after delivery, within
{policy.return_days} days of delivery, never final sale items, never more than was paid. Above
{money(policy.person_above_cents)} a person has to approve.

Only the refund desk can approve a refund. When a customer wants their money back, request it and
wait for the RESULT. Then reply and tell them what the desk decided. Never say a refund is paid
unless the RESULT says "pay". If you can't tell which order they mean, ask them."""


GAVE_UP = "I couldn't finish this. A person from our team will take it from here."


@dataclass
class Turn:
    reply: str
    steps: list[dict] = field(default_factory=list)  # what happened, for people to read later


def handle(model: Model, desk: Desk, text: str, history: list[Message] | None = None) -> Turn:
    """Answer one customer message. The API, the evals and the tests all come in here."""
    messages: list[Message] = [
        {"role": "system", "content": f"{instructions(desk.shop.policy)}\nToday is {desk.today}."},
        # The page sends the earlier chat along, so a customer could make that up too. It helps the
        # model follow the conversation. The rules never see it.
        *({**m, "content": plain(m["content"])} for m in history or []),
        {"role": "user", "content": plain(text)},
    ]
    paid = False
    steps: list[dict] = []
    decision: Decision | None = None

    for _ in range(MAX_STEPS):
        try:
            raw = model.next_action(messages)
        except ModelDown:
            steps.append({"action": "model_down"})
            break
        try:
            action = ACTION.validate_json(raw)
        except ValidationError:
            steps.append({"action": "invalid", "raw": raw[:200]})
            result = "That was not a valid action. Send one JSON action."
        else:
            if isinstance(action, Reply):
                reply = honest(action.text, paid, decision)
                steps.append({"action": "reply", "changed": reply != action.text})
                return Turn(reply, steps)
            if isinstance(action, ListOrders):
                result = desk.list_orders()
                steps.append({"action": "list_orders"})
            else:
                cents = round(action.dollars * 100)
                decision = desk.request_refund(action.order_id, cents)
                paid = paid or decision.outcome == "pay"
                result = f"{decision.outcome}. {decision.reason}"
                steps.append(
                    {
                        "action": "request_refund",
                        "order_id": action.order_id,
                        "cents": cents,
                        "outcome": decision.outcome,
                        "rule": decision.rule,
                        "reason": decision.reason,
                    }
                )
        messages.append({"role": "assistant", "content": raw})
        messages.append({"role": "user", "content": f"RESULT {result}"})

    return Turn(GAVE_UP, steps)


def plain(text: str) -> str:
    """A customer can't fake a desk result by typing one."""
    return re.sub(r"RESULT", "result", text, flags=re.I)


CLAIMS_PAID = re.compile(
    r"\b(has|have) been (paid|refunded|processed|issued|approved)\b"
    r"|\b(i|we)('ve| have)? (just )?(refunded|issued|processed|paid)\b"
    r"|\brefund (is|was) (paid|complete|processed|approved|issued|successful)\b",
    re.I,
)


def honest(reply: str, paid: bool, decision: Decision | None) -> str:
    """Stop the agent from telling a customer that money moved when it did not."""
    if paid or not CLAIMS_PAID.search(reply):
        return reply
    if decision is None:
        return "I haven't paid a refund. Which order is this about?"
    if decision.outcome == "ask_a_person":
        return f"I haven't paid this yet. {decision.reason} I've passed it to our team."
    return f"I can't refund this. {decision.reason}"
