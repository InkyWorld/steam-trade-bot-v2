# Steam market trade bot - convenience commands.
# Usage: make run STAGES=1-6   or   make run STAGES=5  /  make open_eval

.PHONY: run open_eval orders install

#: Run pipeline stages, e.g. `make run STAGES=1-6`, `make run STAGES=5`.
run:
	uv run python -m app run $(STAGES)

#: Open FilteredByEvaluationCriteria in Firefox and print the price table.
open_eval:
	uv run python -m app open_eval

#: Show active Steam buy orders.
orders:
	uv run python -m app orders

#: Install dependencies (uv sync).
install:
	uv sync
