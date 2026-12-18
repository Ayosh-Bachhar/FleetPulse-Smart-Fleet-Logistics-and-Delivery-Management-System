from datetime import datetime

from pydantic import BaseModel

from app.models.order import OrderStatus


class NotificationResponse(BaseModel):
    id: str
    order_id: str
    order_reference: str
    order_status: OrderStatus
    title: str
    message: str
    is_read: bool
    read_at: datetime | None
    created_at: datetime


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    unread_count: int
    page: int
    page_size: int


class UnreadCountResponse(BaseModel):
    unread_count: int


class MarkAllReadResponse(BaseModel):
    updated: int
    unread_count: int