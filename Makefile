.PHONY: check hooks

check:
	ruff format --check .
	ruff check .
	pytest -q

hooks:  ## run `make check` before every push
	git config core.hooksPath .githooks
