"""Transactional checkout — one transaction or nothing."""
from __future__ import annotations


class InsufficientStockError(Exception):
    pass


async def place_order(conn, customer_id: int, address_id: int, items: list[tuple[int, int]]) -> int:
    if not items:
        raise ValueError("Cart is empty")
    async with conn.transaction():
        cur = await conn.execute(
            "INSERT INTO orders (customer_id, shipping_address_id, total_amount) VALUES (%s, %s, 0) RETURNING order_id",
            (customer_id, address_id),
        )
        order_id = (await cur.fetchone())[0]
        total = 0.0
        for product_id, qty in items:
            if qty <= 0:
                raise ValueError(f"Bad quantity for product {product_id}")
            prow = await (
                await conn.execute("SELECT price FROM products WHERE product_id = %s", (product_id,))
            ).fetchone()
            if prow is None:
                raise ValueError(f"Unknown product {product_id}")
            await conn.execute(
                "INSERT INTO order_items (order_id, product_id, quantity) VALUES (%s, %s, %s)",
                (order_id, product_id, qty),
            )
            upd = await conn.execute(
                "UPDATE inventory SET stock_quantity = stock_quantity - %s WHERE product_id = %s AND stock_quantity >= %s",
                (qty, product_id, qty),
            )
            if upd.rowcount == 0:
                raise InsufficientStockError(f"Insufficient stock for product {product_id}")
            total += float(prow[0]) * qty
        await conn.execute(
            "UPDATE orders SET total_amount = %s WHERE order_id = %s", (round(total, 2), order_id)
        )
        await conn.execute(
            "INSERT INTO payments (order_id, amount) VALUES (%s, %s)", (order_id, round(total, 2))
        )
    return order_id
