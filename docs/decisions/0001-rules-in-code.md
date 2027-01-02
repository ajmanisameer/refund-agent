# 1. The rules live in code

**State:** live

The model can ask for a refund. A plain function decides.

**Turned down: rules in the prompt.** It's less work, and it holds most of the time. But a customer writes into the same text the rules sit in, so a good enough message can beat them. There is also no way to prove a prompt holds.

**Turned down: a second model that checks the first.** It costs another call and it can be talked round too.

The policy is still in the prompt, so the model can explain it to people. It just isn't what keeps the money safe.

**What it costs:** the policy is written twice. [Working on the code](../../CONTRIBUTING.md) says to change both in the same commit.
