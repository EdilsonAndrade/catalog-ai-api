# Short commands for running and checking the service. Run `make` to list them.
#
# Recipes must work from both cmd.exe and a POSIX shell, because GNU make on Windows uses
# whichever it finds. Keep them to plain `uv run ...` calls: no grep, awk or shell syntax.

.DEFAULT_GOAL := help
.PHONY: help dev test lint typecheck check

# Keeps `check` in order, stopping at the first failure, even under `make -j`.
.NOTPARALLEL:

# $(info) prints without a shell, so the columns survive on Windows. `cd .` is a no-op that
# stops make from adding "Nothing to be done for 'help'".
help:
	$(info Usage: make [target])
	$(info )
	$(info $()  help       List every target (default))
	$(info $()  dev        Run the API on http://localhost:8000 with auto-reload)
	$(info $()  test       Run the tests with pytest)
	$(info $()  lint       Check lint rules and formatting with ruff)
	$(info $()  typecheck  Check types in src with mypy)
	$(info $()  check      Run lint, typecheck and test, stopping at the first failure)
	@cd .

dev:
	uv run uvicorn catalog_ai.api.app:app --reload --port 8000

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run mypy src

check: lint typecheck test
