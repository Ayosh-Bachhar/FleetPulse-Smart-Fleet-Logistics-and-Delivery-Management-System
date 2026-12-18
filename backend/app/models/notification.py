from datetime import datetime, timezone

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel

from app.models.order import OrderStatus
from app.models.user import Role


class Notification(Document):
    """
    F18 - One in-app notification for one user.

    The customer, the trip's driver and every active
    dispatcher get one each time an order's status
    changes. is_read drives the unread count (bell).
    """

    # The user who receives it.
    user_id: PydanticObjectId
    recipient_role: Role

    # The status change it belongs to.
    event_id: PydanticObjectId

    order_id: PydanticObjectId
    order_reference: str

    # The order's new status.
    order_status: OrderStatus

    title: str = Field(max_length=120)
    message: str = Field(max_length=300)

    is_read: bool = False
    read_at: datetime | None = None

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    class Settings:
        name = "notifications"

        indexes = [
            # A user's list, newest first.
            IndexModel(
                [("user_id", ASCENDING), ("created_at", DESCENDING)],
                name="notification_user_created",
            ),
            # Unread count.
            IndexModel(
                [("user_id", ASCENDING), ("is_read", ASCENDING)],
                name="notification_user_unread",
            ),
            # One notification per user per status change.
            IndexModel(
                [("event_id", ASCENDING), ("user_id", ASCENDING)],
                unique=True,
                name="unique_event_user_notification",
            ),
        ]