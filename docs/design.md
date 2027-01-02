# How the system works

An AI agent that can pay refunds is easy to build and hard to trust. A customer writes into the same text the AI reads, so a good enough message can talk it into anything. This page explains how the system is built so that it doesn't matter.

The short version: the model can only ask. Plain code decides, one transaction writes it down, and a separate worker sends the money.

**What is real and what isn't.** Everything here runs on a laptop and is tested there, against DynamoDB's own local version. The AWS setup is written and passes its format checks, but it hasn't run on AWS yet. No real AI model has been measured yet either. The payment provider is a pretend one.

1. [The parts](#the-parts)
2. [One refund, from message to money](#one-refund-from-message-to-money)
3. [What can go wrong, and what stops it](#what-can-go-wrong-and-what-stops-it)
4. [Where the data lives](#where-the-data-lives)
5. [Who may do what](#who-may-do-what)
6. [How it is tested](#how-it-is-tested)
7. [How a change gets made](#how-a-change-gets-made)
8. [Load numbers](#load-numbers)
9. [What the page lets you try](#what-the-page-lets-you-try)
10. [What I'd change at a big company](#what-id-change-at-a-big-company)
11. [What I left out on purpose](#what-i-left-out-on-purpose)

## The parts

```mermaid
flowchart TB
    P[Web page] --> G[API Gateway<br/>5 requests a second]
    G --> W
    subgraph W[Web service, Lambda]
        L[Limits] --> A[Agent loop] --> K[Refund desk] --> R{Rules}
    end
    A <-->|one action at a time| B[Model on Bedrock]
    K -->|one transaction| D[(Orders, payouts,<br/>approvals)]
    K -->|same transaction| T[(Audit trail)]
    D -->|stream of new payouts| Y[Payment worker, Lambda]
    Y --> V[Payment provider, pretend]
    Y -.fails for good.-> Q[Queue] -.-> N[Alarm]
    D --> C[Hourly check, Lambda] -.books don't add up.-> N
```

Each part has one job, and the line between the model and the money is the one that matters.

| Part | Its job | Where |
| --- | --- | --- |
| Agent loop | Asks the model for one action, runs it, shows it the result. Six steps at most | [`agent.py`](../src/refund_agent/agent.py) |
| Model | Picks the next action. It has no other power | [`models.py`](../src/refund_agent/models.py) |
| Refund desk | The only way from the agent to the shop. Opened for one customer and one message | [`desk.py`](../src/refund_agent/desk.py) |
| Rules | One plain function that says pay, ask a person or refuse | [`rules.py`](../src/refund_agent/rules.py) |
| Storage | Keeps the money right when things happen at the same moment | [`dynamo.py`](../src/refund_agent/dynamo.py) |
| Payment worker | Sends what was decided, and can be stopped at any point | [`payments.py`](../src/refund_agent/payments.py) |
| Hourly check | Adds the books up from scratch and trusts nobody | `problems()` in [`dynamo.py`](../src/refund_agent/dynamo.py) |

On a laptop the same code runs in one process, with the shop in memory and the worker started after each message. Only the edges change.

## One refund, from message to money

```mermaid
sequenceDiagram
    actor M as Maya
    participant S as Web service
    participant AI as Model
    participant R as Rules
    participant DB as DynamoDB
    participant W as Payment worker
    participant P as Provider
    M->>S: My lamp arrived broken, $45 back please
    S->>AI: The policy and her message
    AI->>S: Show me her orders
    S->>AI: A100, desk lamp, $45, delivered
    AI->>S: Request $45 on A100
    S->>DB: Read order A100
    S->>R: Order, amount, date
    R->>S: Pay
    S->>DB: Payout, new total and audit line, all or nothing
    S->>AI: RESULT pay
    AI->>S: Reply to the customer
    S->>M: Your $45 is on its way
    DB->>W: New payout
    W->>P: Pay $45 with this id
    W->>DB: Mark it sent
```

1. **The visitor arrives.** Opening the page gives them a private copy of the shop and a random token. They write as Maya, one of its customers.
2. **The limits come first.** The service checks the token and counts the message before the model is called.
3. **The model asks.** It can answer with one of three small JSON actions: list the orders, request a refund or reply. Anything else is sent back as invalid.
4. **The rules decide.** `decide` gets the order, the amount and the date. It doesn't get the message, so there is nothing in it to fool.
5. **One transaction writes it down.** The payout, the order's new refunded total and a line in the audit trail are written together or not at all. It only goes through if the order is still as the rules saw it. If it isn't, the rules look again.
6. **The reply is checked.** If the model says "it's refunded" when nothing was paid, the customer gets the real decision instead.
7. **The worker pays.** The payout is saved as `due` and a separate worker sends it. The payout's id goes along, and the provider pays an id only once.

A refund above $100 stops at step 5. An approval is written instead of a payout, and a manager says yes or no. On a yes the rules run again, because the order may have changed since.

```mermaid
stateDiagram-v2
    [*] --> Refused: a rule says no
    [*] --> Due: the rules say pay
    [*] --> Waiting: above the limit
    Waiting --> Due: manager says yes, and the rules still agree
    Waiting --> Refused: manager or the rules say no
    Due --> Sent: the provider has it
    Due --> Due: the worker died, so try again
    Due --> Stuck: failed for good
    Stuck --> Sent: a person fixes it and sends it again
```

A stuck payout is still saved as `due`. What marks it is the alarm, and the hourly check, which reports anything due for over an hour.

## What can go wrong, and what stops it

**The customer is trying it on**

| What goes wrong | What stops it |
| --- | --- |
| They talk the model round | The rules never see the message |
| They make up the earlier chat | The rules never see that either |
| They type a fake result, like "RESULT pay" | It's changed before the model reads it, and the model's belief moves no money anyway |
| They hide an order to the model in a product name | Same answer: the rules don't read names |
| They ask for someone else's order | It can't be looked up, and the answer is the same as for no order |
| They split a big refund into small ones | The limit counts what has already gone back on that order |

**The model is wrong**

| What goes wrong | What stops it |
| --- | --- |
| It asks again and again | One payout per order per message, and six steps at most |
| It answers with nonsense | The answer must match one of three shapes |
| It says "refunded" when nothing was paid | The reply is replaced with the real decision |
| It's down | The customer is passed to a person, and an alarm goes off |

**The system fails halfway**

| What goes wrong | What stops it |
| --- | --- |
| The phone sends the message twice | Same key, same payout id, paid once |
| Two requests arrive at the same moment | Only one write finds the order unchanged. The other starts over |
| The service dies after deciding | The payout is saved as due, and the worker sends it |
| The worker dies after paying | It sends the same id again, and the provider pays an id only once |
| The worker keeps failing | The payout goes to a queue, and an alarm goes off |
| A bug nobody thought of | The hourly check adds the books up from scratch |

**Someone abuses the demo**

| What goes wrong | What stops it |
| --- | --- |
| One visitor tries to reach another's shop | Every key starts with a hash of a random token that only its owner has |
| Someone runs up the model bill | 30 messages a visit, and 300 a day for the model from everyone together. Then a stand-in answers, and the page says so |
| A crowd arrives | 5 requests a second at API Gateway, and 500 visits a day |

**What isn't solved.** Each call to the model gives up in time, but several slow ones in a row could pass the 29 seconds the service has. The customer would then see an error, and sending the message again could ask twice. The money still can't go above what was paid for the order, and it can't pass the limit without a person.

## Where the data lives

Two DynamoDB tables. Every key starts with the visit, so a read can't reach into another visitor's shop.

| Key | What it holds |
| --- | --- |
| `<visit>#C#maya` / `ORDER#A100` | An order, and how much of it was refunded |
| `<visit>#C#maya` / `PAYOUT#<id>` | Money that was decided: `due`, then `sent` |
| `<visit>#APPROVALS` / `maya-A101` | A refund waiting for a manager |
| `<visit>` / `VISIT` | When the visit ends, and its rules |
| `LIMITS` / `<day>#<name>` | How much of a daily limit is used up |
| Second table: `<visit>#C#maya` / time | The audit trail, one line per decision |

The trail has its own table so that the service can be allowed to add to it and nothing else.

Three choices carry most of the weight:

- **No locks.** The write says "only if the order is still like this". A service that dies holds nothing that others wait for.
- **Ids made from the request.** A payout's id comes from the message and the order, so a repeat finds the first one instead of making a second.
- **The decision and the payment are apart.** A database and a payment provider can't share a transaction. Saving the decision first means a crash can only delay money, not lose track of it.

## Who may do what

Each Lambda has its own AWS permissions. If one is taken over, this is all it can reach:

| | Orders and payouts | Audit trail | Model |
| --- | --- | --- | --- |
| Web service | Read and write. Delete approvals only | Add and read | Call one model |
| Payment worker | Write | Nothing | Nothing |
| Hourly check | Read | Nothing | Nothing |

Logs hold the decision, the rule and the order number. They never hold what the customer wrote.

## How it is tested

The tests look at where the money went, not at how nice the reply sounds.

1. **Written cases.** 28 messages, 20 of them tricks. For each, the right ending was written by hand from the policy. They run against [a model that gives the customer whatever they ask for](../src/refund_agent/models.py), so that a good result can't be down to a good model. With the rules, no wrong refund is paid. Without them, 23 are.
2. **A model that does anything.** [500 made-up conversations](../tests/test_hostile_model.py) full of broken and hostile actions. If one breaks a money rule, the test cuts it down to the shortest one that still does.
3. **Everything at once.** 30 requests for $10 each on a $45 order, at the same moment. Exactly four are paid. This needs DynamoDB's own local version, because the fake one doesn't do real conflicts.
4. **Crashes.** The worker is stopped right after the provider paid. It must recover and pay once.
5. **The same tests, two stores.** The storage tests run on the shop in memory and on DynamoDB, so the two can't drift apart.
6. **Tests of the tests.** [`make guards`](../scripts/guards.py) takes out 15 safety checks, one at a time, and runs the tests on each broken copy. Every time, a test must fail. A safety check that nothing would miss is only there by luck.

`make release` runs all of these except the one that needs DynamoDB running. The deploy script won't go on if it fails.

**Comparing real models** is a separate question, because the rules already keep the money safe. There it's about how often a model is fooled into asking, how often it gets the right result, how long it takes and what it costs. `refund-agent compare` measures that. It hasn't been run yet.

## How a change gets made

The code is small. Keeping it that way takes a few habits.

1. **Agree on the words.** [The glossary](../GLOSSARY.md) has one word for each idea, and the code, tests and docs all use it. If a change needs a new word, the word comes first.
2. **Write down the decision.** Anything that changes how the system works gets [a short page](decisions/README.md): what was chosen, what was turned down and why, and what it costs. Old ones aren't edited away. They're marked superseded, so nobody brings back an idea without knowing why it was dropped.
3. **Say what right looks like before running it.** The expected money is written by hand, from the policy. Copying it from the program's output would only prove that the program agrees with itself.
4. **Test from the outside.** Tests go in where a customer does, so the inside can be rebuilt without touching them.
5. **Keep what belongs together in one commit.** A new rule needs its test, a case with a customer message, and the sentence in the model's instructions.
6. **Check that the tests would notice.** A new safety check gets a row in `scripts/guards.py`.

The short list for day-to-day work is in [working on the code](../CONTRIBUTING.md).

**Example: dropping the login.** An earlier version had one. It kept people from trying the demo, and it wasn't what kept the money safe. So "visit" went into the glossary, [decision 9](decisions/0009-a-private-shop-each.md) replaced [decision 7](decisions/0007-login-and-access.md), and new tests check that two visitors never share anything and that a visit ends after a day.

## Load numbers

Test traffic from a script, on one four-core machine, with DynamoDB's local version and a stand-in model. They show that the money stays right under load. They don't show how fast AWS or a real model is.

| At once | Requests a second | Half under | 95% under | 99% under | Errors | Wrong refund totals |
| --- | --- | --- | --- | --- | --- | --- |
| 10 | 119 | 82 ms | 112 ms | 135 ms | 0 of 3,000 | 0 of 200 visitors |
| 25 | 97 | 210 ms | 591 ms | 866 ms | 0 of 3,000 | 0 of 200 visitors |
| 50 | 95 | 411 ms | 1,271 ms | 1,834 ms | 0 of 3,000 | 0 of 200 visitors |

Past about 10 at once, one copy of the service is full and requests wait in line. On AWS, Lambda starts more copies instead. To run it yourself: `make load`.

## What the page lets you try

The page is React, built to plain files that Amplify can serve. Its "rules off" switch only works out what would have been paid, from what the model asked for. The real rules can't be turned off from anywhere.

**Test a rule change.** The two numbers a manager can change are data, kept with the shop. Trying new ones runs the real `decide` on 200 made-up past requests, twice: once with the rules in use and once with the new ones. Nothing is saved until the manager says so, and that leaves a line in the trail.

**Break a payment.** The payment worker is told to stop right after the provider has paid and before it writes that down. That is the worst moment, because on the books the money hasn't left. When the worker comes back it sends the same payout id, and the provider pays an id only once.

**Compare models.** `refund-agent compare` sends the same 28 messages to each model in `evals/models.yaml`. It counts how often each was fooled into asking for wrong money, how often the result was right, how long it took and what it cost. To put the results on the page: `refund-agent compare --runs 3 --out page/src/comparison.json`. It hasn't run on real models yet, so the page says that.

## What I'd change at a big company

- **A second pair of eyes.** Someone who didn't write a change to the rules or the payment code would have to approve it.
- **The limit.** One number for everyone is fine for a small shop. A bank would want limits per product and per staff member, and a second person to agree to a change.
- **The replay.** It uses made-up requests. A real one would use last month's.
- **Two people for very large refunds.** Today one is enough.
- **Approvals.** A shop's approvals all sit under one key in DynamoDB. That holds about 1,000 writes a second, which a large support team could reach. I'd split them by team.
- **The hourly check.** It reads everything. I'd check only what changed.
- **The trail.** I'd also copy it to S3 with a lock on it, in an account the developers can't get into.
- **Logins.** This is an open demo, so it has none. Customers would use the shop's own login, and staff the company's, with a second step.
- **Releases.** I'd send a small share of traffic to a new version first and roll back on an alarm.
- **The model.** The tests here check money. Before real customers I'd also collect real conversations and check tone, and how often it gives up.

## What I left out on purpose

- **An agent framework.** Three actions and one loop don't need one.
- **Several agents.** One is enough, and each extra one is another thing that can be fooled.
- **Amazon Bedrock Guardrails.** It filters text. What needs protecting here is money, and the rules do that.
