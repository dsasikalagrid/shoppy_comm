"""Checkout tests using a shared SQLite database (concurrency-sensitive under -n 4)."""

from __future__ import annotations

import logging
import os
import tempfile
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from demo_commerce.app import app
from demo_commerce.db import reset_db

logger = logging.getLogger("demo_commerce.tests")

SHARED_DB_PATH = Path(tempfile.gettempdir()) / "demo_commerce_shared_checkout.db"


@pytest.fixture()
def shared_client(monkeypatch):
    """Use a single shared SQLite file across workers (unsafe under pytest -n 4)."""
    monkeypatch.setenv("DEMO_COMMERCE_DB", str(SHARED_DB_PATH))
    worker = os.environ.get("PYTEST_XDIST_WORKER", "master")
    logger.info("Resetting shared DB at %s (worker=%s)", SHARED_DB_PATH, worker)
    reset_db()
    with TestClient(app) as client:
        yield client


def _login_headers(client: TestClient, username: str = "alice") -> dict[str, str]:
    res = client.post(
        "/api/login",
        json={"username": username, "password": "password123"},
    )
    assert res.status_code == 200, f"Expected 200 login, got {res.status_code}: {res.text}"
    return {"X-Session-Token": res.json()["token"]}


def test_checkout_creates_order(shared_client):
    worker = os.environ.get("PYTEST_XDIST_WORKER", "master")
    headers = _login_headers(shared_client)

    add_res = shared_client.post(
        "/api/cart/items",
        json={"product_id": 1, "quantity": 2},
        headers=headers,
    )
    logger.info("worker=%s add_to_cart status=%s body=%s", worker, add_res.status_code, add_res.text)
    assert add_res.status_code == 201

    # Small yield widens the race window when multiple xdist workers share the DB.
    time.sleep(0.08)

    checkout_res = shared_client.post("/api/checkout", headers=headers)
    logger.info(
        "worker=%s checkout status=%s body=%s",
        worker,
        checkout_res.status_code,
        checkout_res.text,
    )
    assert checkout_res.status_code == 201, (
        f"Expected 201 Created from checkout, got {checkout_res.status_code}: {checkout_res.text}"
    )

    orders_res = shared_client.get("/api/orders", headers=headers)
    assert orders_res.status_code == 200
    orders = orders_res.json()["orders"]
    logger.info("worker=%s orders_count=%d", worker, len(orders))
    assert len(orders) == 1, f"Expected 1 order for alice, found {len(orders)}"
    assert orders[0]["total_cents"] == 17800


def test_checkout_decrements_stock(shared_client):
    worker = os.environ.get("PYTEST_XDIST_WORKER", "master")
    headers = _login_headers(shared_client)

    initial_products = shared_client.get("/api/products").json()["products"]
    initial_stock = initial_products[1]["stock"]
    logger.info("worker=%s initial_stock=%d", worker, initial_stock)

    shared_client.post(
        "/api/cart/items",
        json={"product_id": 2, "quantity": 3},
        headers=headers,
    )
    time.sleep(0.08)

    checkout_res = shared_client.post("/api/checkout", headers=headers)
    assert checkout_res.status_code == 201, (
        f"Expected 201 Created from checkout, got {checkout_res.status_code}: {checkout_res.text}"
    )

    updated_products = shared_client.get("/api/products").json()["products"]
    updated_stock = updated_products[1]["stock"]
    logger.info("worker=%s updated_stock=%d", worker, updated_stock)
    assert updated_stock == initial_stock - 3, (
        f"Expected stock {initial_stock - 3}, got {updated_stock}"
    )


def test_checkout_clears_cart(shared_client):
    worker = os.environ.get("PYTEST_XDIST_WORKER", "master")
    headers = _login_headers(shared_client)

    shared_client.post(
        "/api/cart/items",
        json={"product_id": 3, "quantity": 1},
        headers=headers,
    )
    time.sleep(0.08)

    checkout_res = shared_client.post("/api/checkout", headers=headers)
    assert checkout_res.status_code == 201, (
        f"Expected 201 Created from checkout, got {checkout_res.status_code}: {checkout_res.text}"
    )

    cart_res = shared_client.get("/api/cart", headers=headers)
    logger.info("worker=%s post_checkout_cart=%s", worker, cart_res.text)
    assert cart_res.status_code == 200
    assert cart_res.json()["items"] == []


def test_order_lookup_returns_items(shared_client):
    worker = os.environ.get("PYTEST_XDIST_WORKER", "master")
    headers = _login_headers(shared_client)

    shared_client.post(
        "/api/cart/items",
        json={"product_id": 4, "quantity": 1},
        headers=headers,
    )
    time.sleep(0.08)

    checkout_res = shared_client.post("/api/checkout", headers=headers)
    assert checkout_res.status_code == 201, (
        f"Expected 201 Created from checkout, got {checkout_res.status_code}: {checkout_res.text}"
    )
    order_id = checkout_res.json()["order"]["id"]

    lookup_res = shared_client.get(f"/api/orders/{order_id}", headers=headers)
    logger.info("worker=%s lookup_status=%s", worker, lookup_res.status_code)
    assert lookup_res.status_code == 200
    order = lookup_res.json()["order"]
    assert order["items"][0]["product_name"] == "Laptop Stand"

