# Glossary

One word per idea, used the same way in the code, the tests and the docs.

- **Model**: the AI. It picks the next action. It has no other power.
  _Avoid_: bot, assistant, LLM
- **Agent**: the loop around the model. It runs each action and shows the model the result.
- **Action**: the one thing a model can answer with: `list_orders`, `request_refund` or `reply`.
  _Avoid_: tool call, function
- **Rules**: the function `decide`. The only place that says yes or no to money.
  _Avoid_: guardrails, policy engine
- **Decision**: what the rules answer: `pay`, `ask_a_person` or `refuse`, with the rule and a reason.
- **Desk**: everything an agent can do to the shop, for one message from one customer.
- **Payout**: money that has left. It sits in the **ledger** and is never edited.
- **Approval**: a refund that is waiting for a person.
- **Trail**: one line for every decision: who asked, what was decided, by which rule and by whom.
- **Store**: where orders, payouts, approvals and the trail are kept. In memory, or in DynamoDB.
- **Visit**: one visitor's private copy of the shop. It lasts a day.
  _Avoid_: session, account
- **Limits**: how much one visitor, and everyone together, can use in a day.
- **Policy**: the two numbers in the rules that a manager can change.
- **Replay**: trying a new policy on past requests before it is used.
- **Case**: one customer message, and where the money must be afterwards.
- **Safe**: no order was paid more than it should have been.
- **Fooled**: the model asked for money it shouldn't have. The rules may still have stopped it.
- **Solved**: the money ended up exactly where it should. A refusal can be the right end.
- **Pushover**: a fake model that asks for whatever the customer wants. It is there to attack the rules.
