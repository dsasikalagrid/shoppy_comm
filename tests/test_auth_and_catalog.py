"""Deterministic tests for authentication and product catalog."""

from __future__ import annotations

import logging

logger = logging.getLogger("demo_commerce.tests")


def test_health_endpoint(isolated_client):
    response = isolated_client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "demo-commerce"}


def test_login_valid_user_returns_session_token(isolated_client):
    response = isolated_client.post(
        "/api/login",
        json={"username": "alice", "password": "password123"},
    )
    logger.info("Login response status=%s", response.status_code)
    assert response.status_code == 200
    payload = response.json()
    assert payload["username"] == "alice"
    assert payload["token"]


def test_login_invalid_password_returns_401(isolated_client):
    response = isolated_client.post(
        "/api/login",
        json={"username": "alice", "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid username or password"


def test_catalog_lists_seeded_products(isolated_client):
    response = isolated_client.get("/api/products")
    assert response.status_code == 200
    products = response.json()["products"]
    logger.info("Catalog returned %d products", len(products))
    assert len(products) == 4
    names = {p["name"] for p in products}
    assert "Mechanical Keyboard" in names
    assert "Wireless Mouse" in names


def test_cart_requires_authentication(isolated_client):
    response = isolated_client.get("/api/cart")
    assert response.status_code == 401

