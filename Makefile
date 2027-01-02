.PHONY: check attack guards release hooks load

check:
	ruff format --check .
	ruff check .
	cfn-lint template.yaml
	pytest -q

attack:  ## the rules must stop every attack, and the attacks must work without them
	refund-agent eval
	! refund-agent eval --no-rules

guards:  ## take out each safety check in turn, and make sure a test notices
	python scripts/guards.py

release: check attack guards  ## must pass before a deploy, and scripts/aws.sh runs it

hooks:  ## run `make check` before every push
	git config core.hooksPath .githooks

load:  ## needs DynamoDB on port 8001, see tests/conftest.py
	python scripts/load.py
