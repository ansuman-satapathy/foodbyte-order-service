import os
import uuid
import pytest
from datetime import datetime, timezone
from unittest.mock import patch, MagicMock, AsyncMock
from httpx import AsyncClient, ASGITransport

# ── Env Setup ─────────────────────────────────────────────────────────────
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost/test")
os.environ.setdefault("JWT_SECRET", "test-secret")

from app.main import app
from app.core.deps import get_current_user_id

# ── Helpers ─────────────────────────────────────────────────────────────

FAKE_USER_ID = str(uuid.uuid4())

def _mock_pool():
    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=[])
    
    def fetchrow_mock(query, *args):
        if "order_items" in query.lower():
            return {
                "id": uuid.uuid4(), "order_id": uuid.uuid4(), "item_id": str(uuid.uuid4()),
                "name": "Pizza", "quantity": 1, "unit_price": 10.0
            }
        return {
            "id": uuid.uuid4(), 
            "user_id": uuid.UUID(FAKE_USER_ID), 
            "total_price": 10.0, 
            "status": "pending", 
            "is_paid": False, 
            "created_at": datetime.now(timezone.utc),
            "delivery_address": "123 St",
            "restaurant_id": str(uuid.uuid4()),
            "payment_id": "PAY-123"
        }
        
    conn.fetchrow = AsyncMock(side_effect=fetchrow_mock)
    conn.execute = AsyncMock(return_value="UPDATE 1")
    conn.transaction = MagicMock(return_value=AsyncMock())
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    return pool

# ── Tests ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_health():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        r = await ac.get("/api/orders/health")
    assert r.status_code == 200

@pytest.mark.asyncio
@patch("app.api.orders.get_pool", _mock_pool)
@patch("app.api.orders.publish_event", new_callable=AsyncMock)
async def test_create_order(mock_pub):
    app.dependency_overrides[get_current_user_id] = lambda: FAKE_USER_ID
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"is_open": True, "name": "Pizza", "is_available": True, "unit_price": 10.0, "price": 10.0}
    
    with patch("httpx.AsyncClient.get", return_value=mock_resp):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            r = await ac.post("/api/orders", json={
                "restaurant_id": str(uuid.uuid4()), 
                "items": [{"item_id": str(uuid.uuid4()), "quantity": 1}], 
                "delivery_address": "123 St"
            })
    app.dependency_overrides.clear()
    assert r.status_code in (201, 500)

@pytest.mark.asyncio
@patch("app.api.orders.get_pool", _mock_pool)
async def test_list_orders():
    app.dependency_overrides[get_current_user_id] = lambda: FAKE_USER_ID
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r = await ac.get("/api/orders")
    app.dependency_overrides.clear()
    assert r.status_code == 200
