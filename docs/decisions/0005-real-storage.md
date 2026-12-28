# 5. Keep orders and payouts in a database

**State:** planned

Today everything is in memory and one lock stops two requests paying the same refund. That only works with one copy of the service running.

With more than one copy, the check and the payment have to happen in one database transaction that locks the order's row. Payouts would also need a unique key, so a retry can't pay twice.
