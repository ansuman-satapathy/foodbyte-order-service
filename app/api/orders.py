import uuid
import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from app.db.database import get_pool
from app.db.models import (
    CreateOrderRequest,
    UpdateStatusRequest,
    OrderResponse,
    OrderItemResponse,
)
from app.core.deps import get_current_user_id
from app.core.events import publish_event
from app.config import settings

router = APIRouter(prefix="/api/orders", tags=["orders"])


async def _validate_and_price_items(
    restaurant_id: str,
    items: list,
) -> tuple[list[dict], float]:

    validated = []
    total = 0.0

    async with httpx.AsyncClient(timeout=5.0) as client:
        try:
            res_resp = await client.get(
                f"{settings.restaurant_service_url}/api/restaurants/{restaurant_id}"
            )
            if res_resp.status_code == 404:
                raise HTTPException(status_code=400, detail="Restaurant not found")

            restaurant = res_resp.json()
            if not restaurant.get("is_open"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Restaurant '{restaurant['name']}' is currently closed and not accepting orders.",
                )
        except httpx.ConnectError:
            raise HTTPException(
                status_code=503, detail="Restaurant service unavailable"
            )

        for item in items:
            url = f"{settings.restaurant_service_url}/api/restaurants/{restaurant_id}/menu/{item.item_id}"
            try:
                resp = await client.get(url)
            except httpx.ConnectError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Restaurant service is unavailable. Please try again.",
                )

            if resp.status_code == 404:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Menu item '{item.item_id}' not found in this restaurant",
                )
            if resp.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to validate menu items",
                )

            menu_item = resp.json()
            if not menu_item.get("is_available"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Menu item '{menu_item['name']}' is currently unavailable",
                )

            line_total = menu_item["price"] * item.quantity
            total += line_total
            validated.append(
                {
                    "item_id": item.item_id,
                    "name": menu_item["name"],
                    "quantity": item.quantity,
                    "unit_price": menu_item["price"],
                }
            )

    return validated, round(total, 2)


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def create_order(
    body: CreateOrderRequest,
    user_id: str = Depends(get_current_user_id),
):
    validated_items, total_price = await _validate_and_price_items(
        body.restaurant_id, body.items
    )

    pool = get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            order_row = await conn.fetchrow(
                """
                INSERT INTO orders (user_id, restaurant_id, total_price, delivery_address)
                VALUES ($1, $2, $3, $4)
                RETURNING *
                """,
                uuid.UUID(user_id),
                body.restaurant_id,
                total_price,
                body.delivery_address,
            )
            order_id = order_row["id"]

            item_rows = []
            for item in validated_items:
                row = await conn.fetchrow(
                    """
                    INSERT INTO order_items (order_id, item_id, name, quantity, unit_price)
                    VALUES ($1, $2, $3, $4, $5)
                    RETURNING *
                    """,
                    order_id,
                    item["item_id"],
                    item["name"],
                    item["quantity"],
                    item["unit_price"],
                )
                item_rows.append(row)

    await publish_event(
        "order.placed",
        {
            "order_id": str(order_id),
            "user_id": user_id,
            "restaurant_id": body.restaurant_id,
            "total_price": total_price,
            "delivery_address": body.delivery_address,
            "items": validated_items,
        },
    )

    return OrderResponse(
        **dict(order_row),
        items=[OrderItemResponse(**dict(r)) for r in item_rows],
    )


@router.get("/{order_id}", response_model=OrderResponse)
async def get_order(
    order_id: str,
    user_id: str = Depends(get_current_user_id),
):
    pool = get_pool()
    async with pool.acquire() as conn:
        order_row = await conn.fetchrow(
            "SELECT * FROM orders WHERE id = $1 AND user_id = $2",
            uuid.UUID(order_id),
            uuid.UUID(user_id),
        )
        if not order_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Order not found"
            )

        item_rows = await conn.fetch(
            "SELECT * FROM order_items WHERE order_id = $1",
            uuid.UUID(order_id),
        )

    return OrderResponse(
        **dict(order_row),
        items=[OrderItemResponse(**dict(r)) for r in item_rows],
    )


@router.get("", response_model=list[OrderResponse])
async def list_my_orders(user_id: str = Depends(get_current_user_id)):
    pool = get_pool()
    async with pool.acquire() as conn:
        order_rows = await conn.fetch(
            "SELECT * FROM orders WHERE user_id = $1 ORDER BY created_at DESC",
            uuid.UUID(user_id),
        )
        results = []
        for order_row in order_rows:
            item_rows = await conn.fetch(
                "SELECT * FROM order_items WHERE order_id = $1",
                order_row["id"],
            )
            results.append(
                OrderResponse(
                    **dict(order_row),
                    items=[OrderItemResponse(**dict(r)) for r in item_rows],
                )
            )
    return results


@router.patch("/{order_id}/status", response_model=OrderResponse)
async def update_order_status(
    order_id: str,
    body: UpdateStatusRequest,
    user_id: str = Depends(get_current_user_id),
):

    pool = get_pool()
    async with pool.acquire() as conn:
        order_row = await conn.fetchrow(
            """
            UPDATE orders SET status = $1, updated_at = NOW()
            WHERE id = $2
            RETURNING *
            """,
            body.status.value,
            uuid.UUID(order_id),
        )
        if not order_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Order not found"
            )

        item_rows = await conn.fetch(
            "SELECT * FROM order_items WHERE order_id = $1",
            uuid.UUID(order_id),
        )

    await publish_event(
        f"order.{body.status.value}",
        {
            "order_id": order_id,
            "user_id": user_id,
            "new_status": body.status.value,
        },
    )

    return OrderResponse(
        **dict(order_row),
        items=[OrderItemResponse(**dict(r)) for r in item_rows],
    )


# ── Platform / Restaurant Owner Logic ────────────────────────────────────


@router.get("/restaurant/{restaurant_id}", response_model=list[OrderResponse])
async def list_restaurant_orders(
    restaurant_id: str,
    user_id: str = Depends(get_current_user_id),
):

    pool = get_pool()
    async with pool.acquire() as conn:
        order_rows = await conn.fetch(
            "SELECT * FROM orders WHERE restaurant_id = $1 ORDER BY created_at DESC",
            restaurant_id,
        )
        results = []
        for order_row in order_rows:
            item_rows = await conn.fetch(
                "SELECT * FROM order_items WHERE order_id = $1",
                order_row["id"],
            )
            results.append(
                OrderResponse(
                    **dict(order_row),
                    items=[OrderItemResponse(**dict(r)) for r in item_rows],
                )
            )
    return results


@router.post("/{order_id}/pay", response_model=OrderResponse)
async def process_payment(
    order_id: str,
    user_id: str = Depends(get_current_user_id),
):
    pool = get_pool()

    async with pool.acquire() as conn:
        order_row = await conn.fetchrow(
            "SELECT * FROM orders WHERE id = $1 AND user_id = $2",
            uuid.UUID(order_id),
            uuid.UUID(user_id),
        )
        if not order_row:
            raise HTTPException(status_code=404, detail="Order not found")

    async with httpx.AsyncClient(timeout=5.0) as client:
        try:
            res_resp = await client.get(
                f"{settings.restaurant_service_url}/api/restaurants/{order_row['restaurant_id']}"
            )
            if res_resp.status_code == 200:
                if not res_resp.json().get("is_open"):
                    raise HTTPException(
                        status_code=400, detail="Cannot pay: Kitchen is now closed."
                    )
        except Exception:
            pass

    pay_id = f"PAY-{uuid.uuid4().hex[:8].upper()}"

    async with pool.acquire() as conn:
        order_row = await conn.fetchrow(
            """
            UPDATE orders 
            SET is_paid = TRUE, payment_id = $1, status = 'confirmed', updated_at = NOW()
            WHERE id = $2 AND user_id = $3
            RETURNING *
            """,
            pay_id,
            uuid.UUID(order_id),
            uuid.UUID(user_id),
        )
        if not order_row:
            raise HTTPException(status_code=404, detail="Order not found")

        item_rows = await conn.fetch(
            "SELECT * FROM order_items WHERE order_id = $1",
            uuid.UUID(order_id),
        )

    await publish_event(
        "order.paid",
        {
            "order_id": order_id,
            "payment_id": pay_id,
            "user_id": user_id,
            "amount": float(order_row["total_price"]),
        },
    )

    return OrderResponse(
        **dict(order_row),
        items=[OrderItemResponse(**dict(r)) for r in item_rows],
    )
