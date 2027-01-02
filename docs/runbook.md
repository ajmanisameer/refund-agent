# When an alarm goes off

Start with this: refunds can be stopped without touching the money already decided. Set the web service's concurrency to 0 in Lambda. Nothing is lost, and payouts already decided still go out.

## The books don't add up

The hourly check found a difference, or didn't run.

1. Open the log of the `Check` function. Each problem is one line starting with `ledger_problem`. No lines at all means the check itself failed.
2. Stop the web service.
3. Look up the order's payouts (`<visit>#C#<customer>`, `PAYOUT#...`) and its lines in the audit trail. The trail says who decided what and when.
4. Work out which side is wrong before changing anything, and write down what you changed.

## A refund could not be sent

The payment worker failed five times and the payout is in the `FailedPayouts` queue. The customer has been told yes, so this one is urgent.

1. Open the log of the `Payer` function and look for `payout_failed`.
2. Fix the cause.
3. Send the payout again. It's safe to repeat, because the provider pays an id only once.

A visitor can stop a payment on purpose from the page. That leaves one `payout_failed` line and recovers by itself. It never reaches the queue.

Queue messages are kept for 14 days. They say where the payout is in the stream. After a day the stream forgets, so look for payouts with the state `due` instead.

## The web service is failing

1. Open the log of the `Web` function at the time of the alarm.
2. If it started with a release, put the previous one back: `git checkout <last good>` and `scripts/aws.sh up`.

## The model isn't answering

Customers are being told a person will help. No money is at risk.

1. Check the AWS Health Dashboard for Bedrock.
2. If it's our own limit, lower `ModelMessagesADay` or ask AWS for more.
3. To change the model, deploy with a different `MODEL_ID`. Run `refund-agent eval --model bedrock:<id> --runs 3` first.
