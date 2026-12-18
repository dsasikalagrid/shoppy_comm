#!/usr/bin/env bash
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

PYTEST_BIN="${PYTEST_BIN:-$REPO_ROOT/.venv/bin/pytest}"
COLLECTOR_BIN="${COLLECTOR_BIN:-/Users/dsasikala/Desktop/investigator/.venv/bin/flaky-collect}"
REPORT_FILE=".pytest_report.json"

EXECUTION_MODE="sequential"
EXTRA_ARGS=()

for arg in "$@"; do
  case "$arg" in
    --parallel)
      EXECUTION_MODE="parallel"
      EXTRA_ARGS+=("-n" "4")
      ;;
    *)
      EXTRA_ARGS+=("$arg")
      ;;
  esac
done

# Detect if the caller passed -n directly (e.g. ./scripts/run_and_report.sh -n 4)
for arg in "${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"}"; do
  if [[ "$arg" == "-n" || "$arg" == -n* ]]; then
    EXECUTION_MODE="parallel"
  fi
done

PYTEST_ARGS=("--json-report" "--json-report-file=$REPORT_FILE")
if [[ ${#EXTRA_ARGS[@]} -gt 0 ]]; then
  PYTEST_ARGS+=("${EXTRA_ARGS[@]}")
fi
RUNNER_ARGS="${PYTEST_ARGS[*]}"

echo "Running pytest ($EXECUTION_MODE): $PYTEST_BIN $RUNNER_ARGS"
"$PYTEST_BIN" "${PYTEST_ARGS[@]}"
pytest_exit=$?

if [[ ! -f "$REPORT_FILE" ]]; then
  echo "ERROR: Expected report file '$REPORT_FILE' was not generated." >&2
  exit 1
fi

echo "Uploading $REPORT_FILE to Investigator (execution_mode=$EXECUTION_MODE)..."
if ! "$COLLECTOR_BIN" \
  --report "$REPORT_FILE" \
  --repository demo-commerce \
  --environment "${ENVIRONMENT:-local}" \
  --execution-mode "$EXECUTION_MODE" \
  --api-url "${INVESTIGATOR_API_URL:-http://127.0.0.1:8000}" \
  --runner-args "$RUNNER_ARGS"; then
  echo "ERROR: Failed to upload test report to Investigator API." >&2
  exit 1
fi

echo "Upload succeeded. Exiting with pytest exit code ($pytest_exit)."
exit "$pytest_exit"

