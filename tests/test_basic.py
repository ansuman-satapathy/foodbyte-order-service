"""Dummy tests — exist to exercise code paths for CI coverage."""

import os

os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost/test")
os.environ.setdefault("JWT_SECRET", "test-secret")

import pytest
from datetime import datetime, timedelta, timezone
import jwt
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.config import settings
from app.main import app
from app.core.deps import get_current_user_id
from app.core.events import EXCHANGE_NAME, publish_event
from app.db.models import (
    CreateOrderRequest,
    OrderItemRequest,
    UpdateStatusRequest,
    OrderStatus,
)


# ── config / models ─────────────────────────────────────────────────────────

def test_settings():
    assert settings.app_name == "foodbyte-order-service"


def test_order_status_enum():
    for s in ("pending", "confirmed", "preparing", "ready", "delivered", "cancelled"):
        assert OrderStatus(s).value == s


def test_create_order_request():
    r = CreateOrderRequest(
        restaurant_id="r1",
        delivery_address="1 St",
        items=[OrderItemRequest(item_id="i1", quantity=2)],
    )
    assert len(r.items) == 1


def test_update_status_request():
    r = UpdateStatusRequest(status=OrderStatus.confirmed)
    assert r.status.value == "confirmed"


def test_exchange_name():
    assert EXCHANGE_NAME == "foodbyte.events"


# ── deps ─────────────────────────────────────────────────────────────────────

def _make_token(sub):
    return jwt.encode(
        {"sub": sub, "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def test_valid_token():
    token = _make_token("u1")
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    assert get_current_user_id(creds) == "u1"


def test_invalid_token():
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="bad")
    with pytest.raises(HTTPException):
        get_current_user_id(creds)


def test_expired_token():
    token = jwt.encode(
        {"sub": "u1", "exp": datetime.now(timezone.utc) - timedelta(hours=1)},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    with pytest.raises(HTTPException):
        get_current_user_id(creds)


def test_missing_sub_token():
    token = jwt.encode(
        {"exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    with pytest.raises(HTTPException):
        get_current_user_id(creds)


# ── events ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_publish_event_raises_without_channel():
    with pytest.raises(RuntimeError, match="RabbitMQ channel not initialised"):
        await publish_event("order.placed", {"order_id": "1"})


# ── health ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_health():
    from httpx import AsyncClient, ASGITransport

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        r = await ac.get("/health")
    assert r.status_code == 200
