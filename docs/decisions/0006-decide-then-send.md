# 6. Decide first, send the money after

**State:** live

A database and a payment provider can't share one transaction. So the decision is saved as a payout marked `due`, and a separate worker sends it. The payout's id goes along, and the provider pays an id only once.

If the worker dies halfway, DynamoDB runs it again. After five failures the payout goes to a queue and an alarm goes off.

**Turned down: calling the provider while the customer waits.** If the service dies between paying and saving, money has left and we have no record of it.

**What it costs:** money leaves a moment after the customer is told. The provider here is a pretend one, and a real one would bring its own ways to fail.
