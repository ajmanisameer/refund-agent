# Decisions

One file per decision: what was chosen, what was turned down and why. Each has a state, so nobody has to guess whether an old rule still holds.

| # | Decision | State |
| --- | --- | --- |
| [1](0001-rules-in-code.md) | The rules live in code | Live |
| [2](0002-one-json-action.md) | The model answers with one JSON action | Live |
| [3](0003-customer-from-login.md) | The customer never comes from the model | Live |
| [4](0004-score-the-money.md) | Evals score the money, not the wording | Live |
| [5](0005-real-storage.md) | Orders and payouts live in DynamoDB | Live |
| [6](0006-decide-then-send.md) | Decide first, send the money after | Live |
| [7](0007-login-and-access.md) | Access is checked in three places | Superseded by 9 |
| [8](0008-check-the-books.md) | An hourly check adds the books up again | Live |
| [9](0009-a-private-shop-each.md) | Every visitor gets a private shop, and no login | Live |

States: **planned**, **live**, **superseded by N**.
