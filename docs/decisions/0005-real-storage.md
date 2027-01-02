# 5. Orders and payouts live in DynamoDB

**State:** live

The rules look at a copy of the order. Then one transaction writes the payout, the new refunded total and the line in the audit trail, all or nothing. It only goes through if the refunded total is still what the rules saw. If someone else got in first, we look again and the rules decide again.

The same message sent twice has the same id, so the second one finds the first payout and pays nothing.

**Turned down: a lock on the order.** It works, but a service that dies while holding a lock leaves the order stuck. With this, nothing is ever held.

**Turned down: PostgreSQL.** It would do this job well. DynamoDB has no server to keep running, which suits a service that is quiet most of the day.

**What it costs:** when many requests hit one order at the same moment, most of them have to try again. That's fine for refunds, where one order gets a handful of requests in its life.
