#!/usr/bin/env bash
# Run the test suite under subprocess-aware coverage measurement and enforce
# the ratchet. Usage:
#
#   bash scripts/coverage-gate.sh [extra pytest args...]
#
# Requires: pip install coverage pytest pytest-xdist pytest-timeout (the dev
# extra covers the pytest parts). The ratchet floor is COVERAGE_FLOOR below;
# raise it when the measured baseline improves, never lower it to make a
# regression pass.
set -euo pipefail

cd "$(dirname "$0")/.."
FLOOR="${COVERAGE_FLOOR:-75}"

covsite="$(mktemp -d)"
covdata="$(mktemp -d)"
trap 'rm -rf "$covsite" "$covdata"' EXIT

cp scripts/coverage_sitecustomize.py "$covsite/sitecustomize.py"

export PYTHONPATH="$covsite${PYTHONPATH:+:$PYTHONPATH}"
export COVERAGE_PROCESS_START="$PWD/.coveragerc"
# central data-file location: without it every test subprocess writes its
# parallel data file into whatever tmp cwd it runs in — and pytest tmpdirs
# are deleted before combine ever sees them (the first measurement lost most
# subprocess coverage exactly this way).
export COVERAGE_FILE="$covdata/.coverage"

python -m pytest -q -n 4 --timeout 600 -rs "$@"

python -m coverage combine "$covdata"
python -m coverage report --fail-under="$FLOOR"
