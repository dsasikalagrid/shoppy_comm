"""Shared pytest fixtures for demo-commerce."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from demo_commerce.app import app


@pytest.fixture()
def isolated_client(tmp_path, monkeypatch):
    """Provide a TestClient backed by an isolated per-test SQLite database."""
    db_file = tmp_path / "isolated_demo_commerce.db"
    monkeypatch.setenv("DEMO_COMMERCE_DB", str(db_file))
    with TestClient(app) as client:
        yield client

