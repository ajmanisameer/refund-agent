# 7. Access is checked in three places

**State:** superseded by [9](0009-a-private-shop-each.md)

1. API Gateway checks the login token before any of our code runs. The customer's name comes from that token.
2. Every read of an order needs the customer's name, so there is no way to ask for someone else's order.
3. Each Lambda has its own AWS permissions. The web service can add to the audit trail but can't change or delete a line. The daily check can only read.

Staff pages need the `staff` group, and nobody can approve their own refund.

**Turned down: checking the token in Python.** It's easy to get subtly wrong, and API Gateway already does it.

**What it costs:** on a laptop there is no API Gateway, so two headers stand in for the login. The AWS version never reads them, and a test makes sure.
