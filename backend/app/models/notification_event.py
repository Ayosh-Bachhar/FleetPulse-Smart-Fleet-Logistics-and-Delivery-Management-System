from datetime import datetime, timezone
from enum import Enum

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import DESCENDING, IndexModel

from app.models.order import OrderStatus
from app.models.user import Role


class DiscordAlertStatus(str, Enum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"

    # No DISCORD_WEBHOOK_URL in backend/.env.
    SKIPPED = "skipped"


class NotificationEvent(Document):
    """
    F18 - One order status change.

    Created once per change (F9 Warehouse / Out for
    Delivery, F10 Delivered). Every in-app Notification
    of that change points to this event, and it also
    records whether the Discord staff alert was sent.
    """

    order_id: PydanticObjectId
    order_reference: str
    customer_id: PydanticObjectId
    trip_id: PydanticObjectId | None = None

    from_status: OrderStatus
    to_status: OrderStatus

    # The user whose action changed the status.
    changed_by: PydanticObjectId | None = None
    changed_by_name: str | None = None
    changed_by_role: Role | None = None

    # How many in-app notifications were created.
    recipient_count: int = Field(default=0, ge=0)

    # Discord staff alert result.
    discord_status: DiscordAlertStatus = (
        DiscordAlertStatus.PENDING
    )
    discord_error: str | None = Field(
        default=None,
        max_length=300,
    )
    discord_sent_at: datetime | None = None

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    class Settings:
        name = "notification_events"

        indexes = [
            IndexModel(
                [("created_at", DESCENDING)],
                name="notification_event_created",
            ),
            "order_id",
        ]