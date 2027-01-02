# How it is built and why

The short version: the model can only ask. Plain code decides, one transaction writes it down, and a separate worker sends the money.

## One refund, step by step

1. Maya signs in with Cognito and writes "My lamp arrived broken, I'd like my $45 back."
2. API Gateway checks her login and passes the message to the web service.
3. The model on Bedrock sees the policy, her message and her own orders. It answers with one action: ask for $45 on A100.
4. `rules.py` decides. It sees the order, the amount and the date. It never sees her message.
5. One DynamoDB transaction writes the payout, the new total on the order and a line in the audit trail.
6. The payment worker picks up the payout and sends it to the provider with its id.
7. Above $100, step 5 writes an approval instead, and a person on the staff says yes or no. On a yes, the rules run again.

The page is React, built to plain files that Amplify serves. Its "rules off" switch only works out what would have been paid, from what the model asked for. The real rules can't be turned off from anywhere.

## What can go wrong, and what stops it

| What goes wrong | What stops it |
| --- | --- |
| A customer talks the model round | The rules never see the message |
| A customer makes up the earlier chat | The rules never see that either |
| The model asks again and again | One payout per order per message |
| The phone sends the message twice | Same key, same payout id, paid once |
| Two requests arrive at the same moment | The write only goes through if the order hasn't changed |
| The service dies after deciding | The payout is saved as due, and the worker sends it |
| The worker dies after sending | The provider pays an id only once |
| Someone asks for another customer's order | It can't be looked up, and the answer is the same as for no order |
| Staff approve their own refund | Refused |
| Someone edits the trail to hide a decision | The service has no permission to change it |
| The model is slow or down | The customer is passed to a person, and an alarm goes off |
| Someone runs up the model bill | 50 messages a day per customer, and a limit at API Gateway |
| A bug nobody thought of | The daily check adds the books up from scratch |

## Numbers

Test traffic from a script, on one four-core machine, with DynamoDB's local version and a stand-in model. They show that the money stays right under load. They don't show how fast AWS or a real model is.

| At once | Requests a second | Half under | 95% under | 99% under | Errors | Wrong refund totals |
| --- | --- | --- | --- | --- | --- | --- |
| 10 | 155 | 63 ms | 89 ms | 118 ms | 0 of 3,000 | 0 of 200 customers |
| 25 | 133 | 153 ms | 436 ms | 613 ms | 0 of 3,000 | 0 of 200 customers |
| 50 | 129 | 318 ms | 927 ms | 1,332 ms | 0 of 3,000 | 0 of 200 customers |

Past about 10 at once, one copy of the service is full and requests wait in line. On AWS, Lambda starts more copies instead. To run it yourself: `make load`.

## What I'd change at a big company

- **The limit.** One number for everyone is fine for a small shop. A bank would want limits per product and per staff member, kept as data with a history of who changed them.
- **Two people for very large refunds.** Today one is enough.
- **Approvals.** They all sit under one key in DynamoDB. That holds about 1,000 writes a second, which a large support team could reach. I'd split them by team.
- **The daily check.** It reads everything. I'd check only the day's changes.
- **The trail.** I'd also copy it to S3 with a lock on it, in an account the developers can't get into.
- **Logins.** Staff would use the company's own, with a second step.
- **Releases.** I'd send a small share of traffic to a new version first and roll back on an alarm.
- **The model.** The tests here check money. Before real customers I'd also collect real conversations and check tone, and how often it gives up.

## What I left out on purpose

- **An agent framework.** Three actions and one loop don't need one.
- **Several agents.** One is enough, and each extra one is another thing that can be fooled.
- **Amazon Bedrock Guardrails.** It filters text. What needs protecting here is money, and the rules do that.
