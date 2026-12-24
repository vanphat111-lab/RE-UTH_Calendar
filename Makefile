export PYTHONPATH := src
RUN := uv run --locked
.PHONY: setup check format test-db
setup:
	uv sync --locked
check:
	$(RUN) ruff check .
	$(RUN) ruff format --check .
	$(RUN) pyright
	$(RUN) lint-imports
	$(RUN) pytest -q
format:
	$(RUN) ruff check --fix .
	$(RUN) ruff format .
test-db:
	$(RUN) bash tests/postgres.sh
