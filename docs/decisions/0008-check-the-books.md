# 8. An hourly check adds the books up again

**State:** live

Once an hour a separate function adds up every payout from scratch and compares it with the orders and with what the provider received. Any difference sets off an alarm. So does the check not running at all.

**Turned down: trusting the tests.** Tests cover the mistakes we thought of. This one catches the others.

**What it costs:** it reads the whole table. With millions of orders it would have to check only what changed.

It ran once a day at first. A visitor's shop only lasts a day, so a daily check could miss it.
