.PHONY: check hooks load

check:
	ruff format --check .
	ruff check .
	cfn-lint template.yaml
	pytest -q

hooks:  ## run `make check` before every push
	git config core.hooksPath .githooks

load:  ## needs DynamoDB on port 8001, see tests/conftest.py
	python scripts/load.py
