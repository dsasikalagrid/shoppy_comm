"""FastAPI backend for demo-commerce."""

from __future__ import annotations

import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from demo_commerce.db import get_connection, hash_password, init_db, seed_db

logger = logging.getLogger("demo_commerce")

STATIC_DIR = Path(__file__).resolve().parent / "static"


class LoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class AddCartItemRequest(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(default=1, gt=0)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    seed_db()
    yield


app = FastAPI(title="Demo Commerce", version="0.1.0", lifespan=lifespan)


def get_current_user(
    x_session_token: str | None = Header(default=None),
    session_token: str | None = Cookie(default=None),
) -> dict:
    """Resolve the logged-in user from header or cookie session token."""
    token = x_session_token or session_token
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.username
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
        )
    return {"id": row["id"], "username": row["username"], "token": token}


@app.get("/", include_in_schema=False)
def serve_ui() -> FileResponse:
    """Serve the single-page web UI."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "service": "demo-commerce"}


@app.post("/api/login")
def login(payload: LoginRequest, response: Response) -> dict:
    """Authenticate a demo user and create a session token."""
    with get_connection() as conn:
        user = conn.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?",
            (payload.username,),
        ).fetchone()

        if user is None or user["password_hash"] != hash_password(payload.password):
            logger.warning("Failed login attempt for username=%s", payload.username)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password",
            )

        token = secrets.token_urlsafe(24)
        conn.execute(
            "INSERT INTO sessions (token, user_id) VALUES (?, ?)",
            (token, user["id"]),
        )
        conn.commit()

    response.set_cookie(key="session_token", value=token, httponly=True, samesite="lax")
    logger.info("User logged in: username=%s", user["username"])
    return {"token": token, "username": user["username"]}


@app.post("/api/logout")
def logout(response: Response, user: dict = Depends(get_current_user)) -> dict:
    """Invalidate the current session."""
    with get_connection() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (user["token"],))
        conn.commit()
    response.delete_cookie("session_token")
    logger.info("User logged out: username=%s", user["username"])
    return {"status": "logged_out"}


@app.get("/api/me")
def me(user: dict = Depends(get_current_user)) -> dict:
    return {"id": user["id"], "username": user["username"]}


@app.get("/api/products")
def list_products() -> dict:
    """Return all products in the catalog."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, name, price_cents, stock FROM products ORDER BY id"
        ).fetchall()
    return {"products": [dict(row) for row in rows]}


@app.get("/api/cart")
def get_cart(user: dict = Depends(get_current_user)) -> dict:
    """Return the current user's cart items and total."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT c.product_id, p.name, p.price_cents, c.quantity,
                   (p.price_cents * c.quantity) AS line_total_cents
            FROM cart_items c
            JOIN products p ON p.id = c.product_id
            WHERE c.user_id = ?
            ORDER BY c.id
            """,
            (user["id"],),
        ).fetchall()

    items = [dict(row) for row in rows]
    total_cents = sum(item["line_total_cents"] for item in items)
    return {"items": items, "total_cents": total_cents}


@app.post("/api/cart/items", status_code=status.HTTP_201_CREATED)
def add_to_cart(
    payload: AddCartItemRequest,
    user: dict = Depends(get_current_user),
) -> dict:
    """Add a product to the current user's cart."""
    with get_connection() as conn:
        product = conn.execute(
            "SELECT id, name, stock FROM products WHERE id = ?",
            (payload.product_id,),
        ).fetchone()
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )

        existing = conn.execute(
            "SELECT quantity FROM cart_items WHERE user_id = ? AND product_id = ?",
            (user["id"], payload.product_id),
        ).fetchone()
        new_quantity = (existing["quantity"] if existing else 0) + payload.quantity

        if new_quantity > product["stock"]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Insufficient stock for {product['name']}",
            )

        if existing:
            conn.execute(
                "UPDATE cart_items SET quantity = ? WHERE user_id = ? AND product_id = ?",
                (new_quantity, user["id"], payload.product_id),
            )
        else:
            conn.execute(
                "INSERT INTO cart_items (user_id, product_id, quantity) VALUES (?, ?, ?)",
                (user["id"], payload.product_id, new_quantity),
            )
        conn.commit()

    logger.info(
        "Added to cart: user=%s product_id=%s quantity=%s",
        user["username"],
        payload.product_id,
        new_quantity,
    )
    return get_cart(user)


@app.patch("/api/cart/items/{product_id}")
def update_cart_item(
    product_id: int,
    payload: UpdateCartItemRequest,
    user: dict = Depends(get_current_user),
) -> dict:
    """Set the quantity of a cart item, or remove it if quantity is 0."""
    with get_connection() as conn:
        if payload.quantity == 0:
            conn.execute(
                "DELETE FROM cart_items WHERE user_id = ? AND product_id = ?",
                (user["id"], product_id),
            )
            conn.commit()
            return get_cart(user)

        product = conn.execute(
            "SELECT id, name, stock FROM products WHERE id = ?",
            (product_id,),
        ).fetchone()
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )
        if payload.quantity > product["stock"]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Insufficient stock for {product['name']}",
            )

        conn.execute(
            "UPDATE cart_items SET quantity = ? WHERE user_id = ? AND product_id = ?",
            (payload.quantity, user["id"], product_id),
        )
        conn.commit()

    return get_cart(user)


@app.delete("/api/cart")
def clear_cart(user: dict = Depends(get_current_user)) -> dict:
    """Remove all items from the current user's cart."""
    with get_connection() as conn:
        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user["id"],))
        conn.commit()
    return {"items": [], "total_cents": 0}


@app.post("/api/checkout", status_code=status.HTTP_201_CREATED)
def checkout(user: dict = Depends(get_current_user)) -> dict:
    """Create an order from the user's cart, decrement stock, and clear the cart."""
    with get_connection() as conn:
        cart_rows = conn.execute(
            """
            SELECT c.product_id, c.quantity, p.name, p.price_cents, p.stock
            FROM cart_items c
            JOIN products p ON p.id = c.product_id
            WHERE c.user_id = ?
            """,
            (user["id"],),
        ).fetchall()

        if not cart_rows:
            logger.warning("Checkout attempted with empty cart: user=%s", user["username"])
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cart is empty",
            )

        total_cents = 0
        for row in cart_rows:
            if row["quantity"] > row["stock"]:
                logger.warning(
                    "Insufficient stock during checkout: product=%s requested=%s available=%s",
                    row["name"],
                    row["quantity"],
                    row["stock"],
                )
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Insufficient stock for {row['name']}",
                )
            total_cents += row["price_cents"] * row["quantity"]

        cursor = conn.execute(
            "INSERT INTO orders (user_id, total_cents, status) VALUES (?, ?, 'confirmed')",
            (user["id"], total_cents),
        )
        order_id = cursor.lastrowid

        for row in cart_rows:
            conn.execute(
                """
                INSERT INTO order_items (order_id, product_id, product_name, quantity, unit_price_cents)
                VALUES (?, ?, ?, ?, ?)
                """,
                (order_id, row["product_id"], row["name"], row["quantity"], row["price_cents"]),
            )
            conn.execute(
                "UPDATE products SET stock = stock - ? WHERE id = ?",
                (row["quantity"], row["product_id"]),
            )

        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user["id"],))
        conn.commit()

        order = conn.execute(
            "SELECT id, user_id, total_cents, status, created_at FROM orders WHERE id = ?",
            (order_id,),
        ).fetchone()
        items = conn.execute(
            """
            SELECT product_id, product_name, quantity, unit_price_cents
            FROM order_items WHERE order_id = ?
            """,
            (order_id,),
        ).fetchall()

    logger.info(
        "Checkout completed: order_id=%s user=%s total_cents=%s items=%s",
        order_id,
        user["username"],
        total_cents,
        len(items),
    )
    return {
        "order": {
            **dict(order),
            "items": [dict(item) for item in items],
        }
    }


@app.get("/api/orders")
def list_orders(user: dict = Depends(get_current_user)) -> dict:
    """List orders for the current user."""
    with get_connection() as conn:
        orders = conn.execute(
            """
            SELECT id, user_id, total_cents, status, created_at
            FROM orders
            WHERE user_id = ?
            ORDER BY id DESC
            """,
            (user["id"],),
        ).fetchall()
    return {"orders": [dict(row) for row in orders]}


@app.get("/api/orders/{order_id}")
def get_order(order_id: int, user: dict = Depends(get_current_user)) -> dict:
    """Look up a single order belonging to the current user."""
    with get_connection() as conn:
        order = conn.execute(
            """
            SELECT id, user_id, total_cents, status, created_at
            FROM orders
            WHERE id = ? AND user_id = ?
            """,
            (order_id, user["id"]),
        ).fetchone()
        if order is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Order not found",
            )
        items = conn.execute(
            """
            SELECT product_id, product_name, quantity, unit_price_cents
            FROM order_items
            WHERE order_id = ?
            """,
            (order_id,),
        ).fetchall()

    return {"order": {**dict(order), "items": [dict(item) for item in items]}}

