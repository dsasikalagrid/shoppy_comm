# Demo Commerce (`demo-commerce`)

A small FastAPI + SQLite e-commerce checkout application and automated `pytest` suite built for learning Python backend development, testing, and investigating flaky tests with the **AI Flaky Test Investigator**.

## Architecture & Repository Boundary

This repository is completely decoupled from `/Users/dsasikala/Desktop/investigator`:
- No code is imported from `investigator`, and its SQLite database is never accessed directly.
- Integration happens strictly by generating `.pytest_report.json` via `pytest-json-report` and uploading it over HTTP (`http://127.0.0.1:8000`) using the Investigator's `flaky-collect` CLI.

## 1. Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## 2. Run the Web App

Start the FastAPI server on port `8001` (so it does not conflict with the Investigator API on port `8000`):

```bash
.venv/bin/uvicorn demo_commerce.app:app --reload --port 8001
```

Open `http://127.0.0.1:8001` in your browser:
- Click **Login** in the top-right (`alice` / `password123` or `bob` / `password123`).
- Add products to your cart, adjust quantities, and click **Checkout** to create an order.

## 3. Run Pytest Locally

Sequential run (all 9 tests pass consistently):

```bash
.venv/bin/pytest -v
```

Parallel run with `pytest-xdist` (`-n 4`), which triggers shared-SQLite contention across workers in `tests/test_checkout.py`:

```bash
.venv/bin/pytest -n 4 -v
```

## 4. Run Tests & Upload to the Investigator

Make sure the Investigator API (`http://127.0.0.1:8000`) and UI (`http://localhost:5173`) are running, then use `scripts/run_and_report.sh`.

Sequential batch:

```bash
./scripts/run_and_report.sh
```

Parallel (`-n 4`) batch:

```bash
./scripts/run_and_report.sh --parallel
```

The script:
1. Runs `pytest --json-report --json-report-file=.pytest_report.json`.
2. Captures `pytest`'s exit code and still runs `flaky-collect` even when tests fail.
3. Exits non-zero if the upload to the Investigator fails; otherwise exits with `pytest`'s exit code.

Optional environment variables:
- `ENVIRONMENT` (default: `local`)
- `INVESTIGATOR_API_URL` (default: `http://127.0.0.1:8000`)
- `COLLECTOR_BIN` (default: `/Users/dsasikala/Desktop/investigator/.venv/bin/flaky-collect`)

