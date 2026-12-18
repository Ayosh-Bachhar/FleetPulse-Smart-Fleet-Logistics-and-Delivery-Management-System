import logging
from datetime import datetime, timezone

from bson import ObjectId

from app.integrations.discord_webhook_client import (
    DiscordWebhookError,
    send_discord_message,
)
from app.models.driver import Driver
from app.models.notification import Notification
from app.models.notification_event import (
    DiscordAlertStatus,
    NotificationEvent,
)
from app.models.trip import Trip
from app.models.user import Role, User

from app.schemas.notifications_schemas import (
    MarkAllReadResponse,
    NotificationListResponse,
    NotificationResponse,
    UnreadCountResponse,
)


logger = logging.getLogger(__name__)


STATUS_LABELS = {
    "placed": "Placed",
    "warehouse": "Warehouse",
    "out_for_delivery": "Out for Delivery",
    "delivered": "Delivered",
}

ROLE_LABELS = {
    "admin": "Admin",
    "dispatcher": "Dispatcher",
    "driver": "Driver",
    "customer": "Customer",
}


class NotificationNotFoundError(Exception):
    pass


# ---------------------------------------------------
# Notification text (no database)
# ---------------------------------------------------

def enum_value(value):
    return getattr(value, "value", value)


def status_label(status):
    value = enum_value(status)

    return STATUS_LABELS.get(value, value)


def build_title(order_reference, to_status):
    return f"Order {order_reference}: {status_label(to_status)}"


def build_message(
    role,
    order_reference,
    from_status,
    to_status,
):
    new_status = status_label(to_status)

    if role == Role.CUSTOMER:
        return (
            f"Your order {order_reference} "
            f"is now {new_status}."
        )

    if role == Role.DRIVER:
        return (
            f"Order {order_reference} on your trip "
            f"is now {new_status}."
        )

    return (
        f"Order {order_reference} moved from "
        f"{status_label(from_status)} to {new_status}."
    )


def build_discord_alert(event):
    lines = [
        "**FleetPulse order update**",
        (
            f"Order **{event.order_reference}**: "
            f"{status_label(event.from_status)} -> "
            f"{status_label(event.to_status)}"
        ),
    ]

    if event.changed_by_name:
        role = ROLE_LABELS.get(
            enum_value(event.changed_by_role),
            "User",
        )

        lines.append(
            f"Changed by: {event.changed_by_name} ({role})"
        )

    lines.append(
        "Time: "
        f"{event.created_at:%Y-%m-%d %H:%M} UTC"
    )
    lines.append(
        "In-app notifications sent: "
        f"{event.recipient_count}"
    )

    return "\n".join(lines)


# ---------------------------------------------------
# Who is notified
# ---------------------------------------------------

async def find_recipients(order, trip=None):
    """
    SRS R18: the relevant customer, driver and
    dispatcher.

    Returns {user_id: Role}. The customer who placed
    the order, the Driver user of the order's trip
    (only once the order is on a trip and the driver
    profile is linked to a login in F2), and every
    active Dispatcher.
    """
    recipients = {
        order.customer_id: Role.CUSTOMER,
    }

    if trip is None and order.trip_id is not None:
        trip = await Trip.get(order.trip_id)

    if trip is not None:
        driver = await Driver.get(trip.driver_id)

        if driver is not None and driver.user_id is not None:
            recipients[driver.user_id] = Role.DRIVER

    dispatchers = await User.find({
        "role": Role.DISPATCHER.value,
        "is_active": True,
    }).to_list()

    for dispatcher in dispatchers:
        recipients[dispatcher.id] = Role.DISPATCHER

    return recipients


# ---------------------------------------------------
# Creating notifications (called by F9 and F10)
# ---------------------------------------------------

async def send_staff_alert(event):
    """
    Sends the Discord staff alert and stores the
    result on the event.
    """
    try:
        sent = await send_discord_message(
            build_discord_alert(event)
        )

    except DiscordWebhookError as exc:
        event.discord_status = DiscordAlertStatus.FAILED
        event.discord_error = str(exc)[:300]
        logger.warning(
            "F18 Discord alert failed for %s: %s",
            event.order_reference,
            exc,
        )

    else:
        if sent:
            event.discord_status = DiscordAlertStatus.SENT
            event.discord_sent_at = datetime.now(
                timezone.utc
            )
        else:
            event.discord_status = DiscordAlertStatus.SKIPPED

    await event.save()

    return event.discord_status


async def create_status_notifications(
    order,
    from_status,
    to_status,
    changed_by=None,
    trip=None,
):
    recipients = await find_recipients(order, trip)

    now = datetime.now(timezone.utc)

    event = NotificationEvent(
        order_id=order.id,
        order_reference=order.reference_code,
        customer_id=order.customer_id,
        trip_id=order.trip_id,
        from_status=from_status,
        to_status=to_status,
        changed_by=(
            changed_by.id if changed_by is not None else None
        ),
        changed_by_name=getattr(changed_by, "full_name", None),
        changed_by_role=getattr(changed_by, "role", None),
        recipient_count=len(recipients),
        created_at=now,
    )

    await event.insert()

    notifications = [
        Notification(
            user_id=user_id,
            recipient_role=role,
            event_id=event.id,
            order_id=order.id,
            order_reference=order.reference_code,
            order_status=to_status,
            title=build_title(
                order.reference_code,
                to_status,
            ),
            message=build_message(
                role,
                order.reference_code,
                from_status,
                to_status,
            ),
            created_at=now,
        )
        for user_id, role in recipients.items()
    ]

    if notifications:
        await Notification.insert_many(notifications)

    await send_staff_alert(event)

    return event


async def notify_order_status_change(
    order,
    from_status,
    to_status,
    changed_by=None,
    trip=None,
):
    """
    F18 entry point, called right after an order's
    status was saved (F9 and F10).

    The status change is already stored, so a problem
    here must never undo it or fail the request: it is
    logged and None is returned.
    """
    try:
        return await create_status_notifications(
            order,
            from_status,
            to_status,
            changed_by=changed_by,
            trip=trip,
        )

    except Exception:
        logger.exception(
            "F18 could not create notifications for "
            "order %s",
            getattr(order, "reference_code", "?"),
        )
        return None


# ---------------------------------------------------
# Reading notifications (logged-in user's own only)
# ---------------------------------------------------

def notification_to_response(notification):
    return NotificationResponse(
        id=str(notification.id),
        order_id=str(notification.order_id),
        order_reference=notification.order_reference,
        order_status=notification.order_status,
        title=notification.title,
        message=notification.message,
        is_read=notification.is_read,
        read_at=notification.read_at,
        created_at=notification.created_at,
    )


async def count_unread(current_user):
    return await Notification.find({
        "user_id": current_user.id,
        "is_read": False,
    }).count()


async def get_unread_count(current_user):
    return UnreadCountResponse(
        unread_count=await count_unread(current_user)
    )


async def list_notifications(
    current_user,
    unread_only=False,
    page=1,
    page_size=20,
):
    filters = {"user_id": current_user.id}

    if unread_only:
        filters["is_read"] = False

    query = Notification.find(filters)
    total = await query.count()

    notifications = await (
        query.sort("-created_at")
        .skip((page - 1) * page_size)
        .limit(page_size)
        .to_list()
    )

    return NotificationListResponse(
        items=[
            notification_to_response(notification)
            for notification in notifications
        ],
        total=total,
        unread_count=await count_unread(current_user),
        page=page,
        page_size=page_size,
    )


async def mark_notification_read(
    notification_id,
    current_user,
):
    # Another user's notification gives the same 404
    # as a missing one.
    if not ObjectId.is_valid(notification_id):
        raise NotificationNotFoundError(
            "Notification not found."
        )

    notification = await Notification.find_one({
        "_id": ObjectId(notification_id),
        "user_id": current_user.id,
    })

    if notification is None:
        raise NotificationNotFoundError(
            "Notification not found."
        )

    if not notification.is_read:
        await notification.set({
            "is_read": True,
            "read_at": datetime.now(timezone.utc),
        })

    return notification_to_response(notification)


async def mark_all_notifications_read(current_user):
    result = await Notification.find({
        "user_id": current_user.id,
        "is_read": False,
    }).update({
        "$set": {
            "is_read": True,
            "read_at": datetime.now(timezone.utc),
        }
    })

    updated = (
        result.modified_count
        if result is not None
        else 0
    )

    return MarkAllReadResponse(
        updated=updated,
        unread_count=0,
    )