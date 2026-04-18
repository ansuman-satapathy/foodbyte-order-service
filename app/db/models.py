import uuid
from datetime import datetime
from enum import Enum
from typing import Annotated
from pydantic import BaseModel, Field


class OrderStatus(str, Enum):
    pending = "pending"  # just created
    confirmed = "confirmed"  # restaurant accepted
    preparing = "preparing"  # kitchen is working on it
    ready = "ready"  # ready for pickup / delivery
    delivered = "delivered"  # completed
    cancelled = "cancelled"  # cancelled by user or restaurant


# ── Request bodies ────────────────────────────────────────────────────────────


class OrderItemRequest(BaseModel):
    item_id: str
    quantity: Annotated[int, Field(gt=0)]


class CreateOrderRequest(BaseModel):
    restaurant_id: str
    items: Annotated[list[OrderItemRequest], Field(min_length=1)]
    delivery_address: str


class UpdateStatusRequest(BaseModel):
    status: OrderStatus


# ── Response bodies ───────────────────────────────────────────────────────────


class OrderItemResponse(BaseModel):
    id: uuid.UUID
    item_id: str
    name: str
    quantity: int
    unit_price: float

    model_config = {"from_attributes": True}


class OrderResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    restaurant_id: str
    status: OrderStatus
    total_price: float
    delivery_address: str
    is_paid: bool
    payment_id: str | None
    items: list[OrderItemResponse] = []
    created_at: datetime

    model_config = {"from_attributes": True}
