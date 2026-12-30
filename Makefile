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

MIGRATION_STEPS := restore preflight dry-run users calendar verify all discard-source
.PHONY: $(addprefix migration-,$(MIGRATION_STEPS))
$(addprefix migration-,$(MIGRATION_STEPS)): migration-%:
	bash scripts/migration.sh $*
