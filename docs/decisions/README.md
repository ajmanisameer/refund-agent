# Decisions

One file per decision: what was chosen, what was turned down and why. Each has a state, so nobody has to guess whether an old rule still holds.

| # | Decision | State |
| --- | --- | --- |
| [1](0001-rules-in-code.md) | The rules live in code | Live |
| [2](0002-one-json-action.md) | The model answers with one JSON action | Live |
| [3](0003-customer-from-login.md) | The customer comes from the login | Live |
| [4](0004-score-the-money.md) | Evals score the money, not the wording | Live |
| [5](0005-real-storage.md) | Orders and payouts live in DynamoDB | Live |
| [6](0006-decide-then-send.md) | Decide first, send the money after | Live |
| [7](0007-login-and-access.md) | Access is checked in three places | Live |
| [8](0008-check-the-books.md) | A daily check adds the books up again | Live |

States: **planned**, **live**, **superseded by N**.
