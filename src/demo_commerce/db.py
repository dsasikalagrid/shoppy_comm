"""SQLite database setup and seed data for demo-commerce."""

from __future__ import annotations

import hashlib
import os
import sqlite3
from pathlib import Path

DEFAULT_DB_PATH = Path("demo_commerce.db")

SEED_PRODUCTS = [
    ("Mechanical Keyboard", 8900, 15),
    ("Wireless Mouse", 4500, 25),
    ("USB-C Hub", 3500, 30),
    ("Laptop Stand", 5900, 12),
]

SEED_USERS = [
    ("alice", "password123"),
    ("bob", "password123"),
]


def get_db_path() -> Path:
    """Return the active SQLite database path."""
    return Path(os.environ.get("DEMO_COMMERCE_DB", str(DEFAULT_DB_PATH)))


def hash_password(password: str) -> str:
    """Hash a demo password using SHA-256 (for demo purposes only)."""
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def get_connection() -> sqlite3.Connection:
    """Open a SQLite connection configured with dict-like Row access."""
    conn = sqlite3.connect(get_db_path(), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    """Create tables if they do not already exist."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
                stock INTEGER NOT NULL CHECK (stock >= 0)
            );

            CREATE TABLE IF NOT EXISTS cart_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                UNIQUE(user_id, product_id)
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
                status TEXT NOT NULL DEFAULT 'confirmed',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                product_id INTEGER NOT NULL REFERENCES products(id),
                product_name TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0)
            );
            """
        )


def seed_db() -> None:
    """Populate initial demo users and products when tables are empty."""
    with get_connection() as conn:
        for username, password in SEED_USERS:
            conn.execute(
                "INSERT OR IGNORE INTO users (username, password_hash) VALUES (?, ?)",
                (username, hash_password(password)),
            )

        existing_products = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        if existing_products == 0:
            conn.executemany(
                "INSERT INTO products (name, price_cents, stock) VALUES (?, ?, ?)",
                SEED_PRODUCTS,
            )


def reset_db() -> None:
    """Drop and recreate all tables, then re-seed demo data."""
    with get_connection() as conn:
        conn.executescript(
            """
            DROP TABLE IF EXISTS order_items;
            DROP TABLE IF EXISTS orders;
            DROP TABLE IF EXISTS cart_items;
            DROP TABLE IF EXISTS sessions;
            DROP TABLE IF EXISTS products;
            DROP TABLE IF EXISTS users;
            """
        )
    init_db()
    seed_db()

