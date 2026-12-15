#!/usr/bin/env bash
# Run every static check and the tests. Extra arguments go to pytest.
set -euo pipefail
cd "$(dirname "$0")/.."

uv run ruff check backend tests database
uv run ruff format --check backend tests database
uv run mypy
uv run lint-imports
python3 scripts/check_doc_links.py .
uv run pytest "$@"
