# Working on the code

Read [the glossary](GLOSSARY.md) for the words. Before changing how something works, read [the decisions](docs/decisions/README.md) marked **live**. Skip the ones marked superseded.

- `make check` runs format, lint and tests. It must pass before a commit.
- A change to storage must pass `test_store.py` in memory and in DynamoDB.
- Money moves in `desk.py`, and only after `rules.py` says so. Never let a prompt be the reason a refund is safe.
- Tests go through `handle()`, `decide()` or the web service. Don't test private helpers.
- A new rule needs three things in one commit: a row in `test_rules.py`, a case in `evals/cases.yaml` and the sentence in the instructions.
- A new safety check needs a row in `scripts/guards.py`. `make guards` takes each one out and makes sure a test notices.
- Write the expected money in a case by hand. Never copy it from the program's output.
