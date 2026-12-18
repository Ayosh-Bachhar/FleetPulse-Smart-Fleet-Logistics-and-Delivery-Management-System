import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.access_control import (
    get_current_user,
    require_csrf,
)
from app.controllers.notifications_controller import router

from app.integrations import discord_webhook_client as discord
from app.models.notification import Notification
from app.models.notification_event import (
    DiscordAlertStatus,
    NotificationEvent,
)
from app.models.order import OrderStatus
from app.models.user import Role

from app.services import delivery_proof_service
from app.services import notifications_service as service
from app.services import order_lifecycle_service


ORDER_ID = ObjectId("507f1f77bcf86cd799439060")
TRIP_ID = ObjectId("507f1f77bcf86cd799439061")
CUSTOMER_ID = ObjectId("507f1f77bcf86cd799439062")
DRIVER_ID = ObjectId("507f1f77bcf86cd799439063")
DRIVER_USER_ID = ObjectId("507f1f77bcf86cd799439064")
DISPATCHER_ID = ObjectId("507f1f77bcf86cd799439065")
DISPATCHER_2_ID = ObjectId("507f1f77bcf86cd799439066")
EVENT_ID = ObjectId("507f1f77bcf86cd799439067")
NOTIFICATION_ID = ObjectId("507f1f77bcf86cd799439068")

NOW = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)

WEBHOOK_URL = "https://discord.com/api/webhooks/123/secret-token"

BASE_URL = "/api/v1/notifications"


def fake_order(**changes):
    values = dict(
        id=ORDER_ID,
        reference_code="FP-F18-TEST",
        customer_id=CUSTOMER_ID,
        trip_id=TRIP_ID,
        status=OrderStatus.WAREHOUSE,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def fake_trip():
    return SimpleNamespace(
        id=TRIP_ID,
        driver_id=DRIVER_ID,
    )


def fake_user(role, user_id=DISPATCHER_ID):
    return SimpleNamespace(
        id=user_id,
        full_name="Test User",
        role=role,
    )


def fake_notification(**changes):
    values = dict(
        id=NOTIFICATION_ID,
        user_id=CUSTOMER_ID,
        order_id=ORDER_ID,
        order_reference="FP-F18-TEST",
        order_status=OrderStatus.DELIVERED,
        title="Order FP-F18-TEST: Delivered",
        message="Your order FP-F18-TEST is now Delivered.",
        is_read=False,
        read_at=None,
        created_at=NOW,
    )
    values.update(changes)

    notification = SimpleNamespace(**values)

    async def set_values(changes):
        notification.__dict__.update(changes)

    notification.set = AsyncMock(side_effect=set_values)

    return notification


class FakeEvent:
    """Stands in for the NotificationEvent document."""

    def __init__(self, **values):
        self.id = EVENT_ID
        self.discord_status = DiscordAlertStatus.PENDING
        self.discord_error = None
        self.discord_sent_at = None
        self.__dict__.update(values)
        self.insert = AsyncMock()
        self.save = AsyncMock()


class FakeNotification:
    """Stands in for the Notification document."""

    insert_many = AsyncMock()

    def __init__(self, **values):
        self.__dict__.update(values)


def user_query(users):
    query = MagicMock()
    query.to_list = AsyncMock(return_value=users)

    return query


def recipient_patches(driver_user_id=DRIVER_USER_ID, dispatchers=None):
    if dispatchers is None:
        dispatchers = [
            SimpleNamespace(id=DISPATCHER_ID),
            SimpleNamespace(id=DISPATCHER_2_ID),
        ]

    driver = SimpleNamespace(
        id=DRIVER_ID,
        user_id=driver_user_id,
    )

    return (
        patch.object(
            service.Trip,
            "get",
            AsyncMock(return_value=fake_trip()),
        ),
        patch.object(
            service.Driver,
            "get",
            AsyncMock(return_value=driver),
        ),
        patch.object(
            service.User,
            "find",
            MagicMock(return_value=user_query(dispatchers)),
        ),
    )


def make_app(role=None, skip_csrf=True):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    if role is not None:
        app.dependency_overrides[
            get_current_user
        ] = lambda: fake_user(role)

    if skip_csrf:
        app.dependency_overrides[
            require_csrf
        ] = lambda: None

    return app


async def call_api(app, method, url):
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as http:
        return await http.request(method, url)


def discord_client(handler):
    """httpx.AsyncClient that answers with handler."""
    real_client = httpx.AsyncClient

    def factory(**kwargs):
        return real_client(
            transport=httpx.MockTransport(handler),
            **kwargs,
        )

    return patch.object(discord.httpx, "AsyncClient", factory)


def webhook(url):
    return patch.object(
        discord.settings,
        "DISCORD_WEBHOOK_URL",
        url,
    )


# ---------------------------------------------------
# Models
# ---------------------------------------------------

def test_notification_collection_names():
    assert Notification.Settings.name == "notifications"
    assert (
        NotificationEvent.Settings.name
        == "notification_events"
    )


def test_notification_defaults_unread():
    fields = Notification.model_fields

    assert fields["is_read"].default is False
    assert fields["read_at"].default is None


def test_one_notification_per_user_per_event():
    unique = [
        index for index in Notification.Settings.indexes
        if not isinstance(index, str)
        and index.document.get("unique")
    ]

    assert len(unique) == 1
    assert unique[0].document["key"] == {
        "event_id": 1,
        "user_id": 1,
    }


def test_event_discord_status_starts_pending():
    field = NotificationEvent.model_fields["discord_status"]

    assert field.default == DiscordAlertStatus.PENDING


# ---------------------------------------------------
# Discord webhook client
# ---------------------------------------------------

def test_discord_skipped_without_webhook_url():
    def handler(request):
        raise AssertionError("Discord must not be called")

    with webhook("  "), discord_client(handler):
        sent = asyncio.run(
            discord.send_discord_message("hello")
        )

    assert sent is False


def test_discord_rejects_non_discord_url():
    with webhook("https://example.com/hook"):
        with pytest.raises(discord.DiscordWebhookError):
            asyncio.run(
                discord.send_discord_message("hello")
            )


def test_discord_message_sent():
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["body"] = request.read()
        return httpx.Response(204)

    with webhook(WEBHOOK_URL), discord_client(handler):
        sent = asyncio.run(
            discord.send_discord_message("Order moved")
        )

    assert sent is True
    assert captured["url"] == WEBHOOK_URL
    assert b'"content":"Order moved"' in captured["body"]
    assert b'"username":"FleetPulse"' in captured["body"]


def test_discord_payload_blocks_mentions():
    payload = discord.build_discord_payload("@everyone")

    assert payload["allowed_mentions"] == {"parse": []}


def test_discord_long_message_is_cut():
    payload = discord.build_discord_payload("x" * 2500)

    assert len(payload["content"]) == discord.DISCORD_MAX_LENGTH
    assert payload["content"].endswith("...")


@pytest.mark.parametrize("status_code", [400, 404, 429, 500])
def test_discord_error_status_raises(status_code):
    def handler(request):
        return httpx.Response(status_code)

    with webhook(WEBHOOK_URL), discord_client(handler):
        with pytest.raises(discord.DiscordWebhookError) as error:
            asyncio.run(
                discord.send_discord_message("hello")
            )

    # The webhook URL is a secret: never in the error.
    assert "secret-token" not in str(error.value)


def test_discord_network_error_raises():
    def handler(request):
        raise httpx.ConnectError("offline", request=request)

    with webhook(WEBHOOK_URL), discord_client(handler):
        with pytest.raises(discord.DiscordWebhookError):
            asyncio.run(
                discord.send_discord_message("hello")
            )


# ---------------------------------------------------
# Notification text
# ---------------------------------------------------

def test_title_uses_status_label():
    assert (
        service.build_title(
            "FP-1",
            OrderStatus.OUT_FOR_DELIVERY,
        )
        == "Order FP-1: Out for Delivery"
    )


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        (
            Role.CUSTOMER,
            "Your order FP-1 is now Delivered.",
        ),
        (
            Role.DRIVER,
            "Order FP-1 on your trip is now Delivered.",
        ),
        (
            Role.DISPATCHER,
            "Order FP-1 moved from Out for Delivery "
            "to Delivered.",
        ),
    ],
)
def test_message_for_each_role(role, expected):
    assert service.build_message(
        role,
        "FP-1",
        OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.DELIVERED,
    ) == expected


def test_discord_alert_text():
    event = SimpleNamespace(
        order_reference="FP-1",
        from_status=OrderStatus.PLACED,
        to_status=OrderStatus.WAREHOUSE,
        changed_by_name="Rahim",
        changed_by_role=Role.DISPATCHER,
        created_at=NOW,
        recipient_count=3,
    )

    text = service.build_discord_alert(event)

    assert "Order **FP-1**: Placed -> Warehouse" in text
    assert "Changed by: Rahim (Dispatcher)" in text
    assert "2030-01-01 12:00 UTC" in text
    assert "In-app notifications sent: 3" in text


# ---------------------------------------------------
# Recipients
# ---------------------------------------------------

def test_recipients_customer_driver_and_dispatchers():
    trip_get, driver_get, user_find = recipient_patches()

    with trip_get as mocked_trip, driver_get, user_find as mocked_find:
        recipients = asyncio.run(
            service.find_recipients(fake_order())
        )

    assert recipients == {
        CUSTOMER_ID: Role.CUSTOMER,
        DRIVER_USER_ID: Role.DRIVER,
        DISPATCHER_ID: Role.DISPATCHER,
        DISPATCHER_2_ID: Role.DISPATCHER,
    }
    mocked_trip.assert_awaited_once_with(TRIP_ID)
    mocked_find.assert_called_once_with({
        "role": "dispatcher",
        "is_active": True,
    })


def test_recipients_without_trip_have_no_driver():
    trip_get, driver_get, user_find = recipient_patches()

    with trip_get as mocked_trip, driver_get as mocked_driver, user_find:
        recipients = asyncio.run(
            service.find_recipients(
                fake_order(trip_id=None)
            )
        )

    assert DRIVER_USER_ID not in recipients
    assert recipients[CUSTOMER_ID] == Role.CUSTOMER
    mocked_trip.assert_not_awaited()
    mocked_driver.assert_not_awaited()


def test_driver_without_login_is_skipped():
    trip_get, driver_get, user_find = recipient_patches(
        driver_user_id=None,
    )

    with trip_get, driver_get, user_find:
        recipients = asyncio.run(
            service.find_recipients(fake_order())
        )

    assert Role.DRIVER not in recipients.values()


def test_given_trip_is_not_loaded_again():
    trip_get, driver_get, user_find = recipient_patches()

    with trip_get as mocked_trip, driver_get, user_find:
        asyncio.run(
            service.find_recipients(
                fake_order(),
                trip=fake_trip(),
            )
        )

    mocked_trip.assert_not_awaited()


# ---------------------------------------------------
# Creating notifications
# ---------------------------------------------------

def run_create(send_result=False, send_error=None):
    recipients = {
        CUSTOMER_ID: Role.CUSTOMER,
        DRIVER_USER_ID: Role.DRIVER,
        DISPATCHER_ID: Role.DISPATCHER,
    }

    FakeNotification.insert_many = AsyncMock()

    send = AsyncMock(
        return_value=send_result,
        side_effect=send_error,
    )

    with (
        patch.object(
            service,
            "find_recipients",
            AsyncMock(return_value=recipients),
        ),
        patch.object(service, "NotificationEvent", FakeEvent),
        patch.object(service, "Notification", FakeNotification),
        patch.object(service, "send_discord_message", send),
    ):
        event = asyncio.run(
            service.create_status_notifications(
                fake_order(status=OrderStatus.OUT_FOR_DELIVERY),
                OrderStatus.WAREHOUSE,
                OrderStatus.OUT_FOR_DELIVERY,
                changed_by=fake_user(Role.DISPATCHER),
            )
        )

    notifications = FakeNotification.insert_many.await_args.args[0]

    return event, notifications, send


def test_event_records_the_status_change():
    event, _, _ = run_create()

    event.insert.assert_awaited_once()
    assert event.order_id == ORDER_ID
    assert event.order_reference == "FP-F18-TEST"
    assert event.from_status == OrderStatus.WAREHOUSE
    assert event.to_status == OrderStatus.OUT_FOR_DELIVERY
    assert event.changed_by == DISPATCHER_ID
    assert event.changed_by_role == Role.DISPATCHER
    assert event.recipient_count == 3


def test_one_notification_per_recipient():
    _, notifications, _ = run_create()

    by_user = {
        item.user_id: item for item in notifications
    }

    assert set(by_user) == {
        CUSTOMER_ID,
        DRIVER_USER_ID,
        DISPATCHER_ID,
    }
    assert by_user[CUSTOMER_ID].message == (
        "Your order FP-F18-TEST is now Out for Delivery."
    )
    assert by_user[DRIVER_USER_ID].recipient_role == Role.DRIVER

    for item in notifications:
        assert item.event_id == EVENT_ID
        assert item.order_status == OrderStatus.OUT_FOR_DELIVERY
        assert item.title == (
            "Order FP-F18-TEST: Out for Delivery"
        )


def test_discord_alert_sent():
    event, _, send = run_create(send_result=True)

    send.assert_awaited_once()
    assert "FP-F18-TEST" in send.await_args.args[0]
    assert event.discord_status == DiscordAlertStatus.SENT
    assert event.discord_sent_at is not None
    event.save.assert_awaited_once()


def test_discord_alert_skipped_without_url():
    event, _, _ = run_create(send_result=False)

    assert event.discord_status == DiscordAlertStatus.SKIPPED
    assert event.discord_sent_at is None


def test_discord_failure_keeps_notifications():
    event, notifications, _ = run_create(
        send_error=discord.DiscordWebhookError(
            "Discord rate limit reached."
        ),
    )

    assert len(notifications) == 3
    assert event.discord_status == DiscordAlertStatus.FAILED
    assert event.discord_error == "Discord rate limit reached."


def test_notify_never_raises():
    with patch.object(
        service,
        "create_status_notifications",
        AsyncMock(side_effect=RuntimeError("database down")),
    ):
        result = asyncio.run(
            service.notify_order_status_change(
                fake_order(),
                OrderStatus.PLACED,
                OrderStatus.WAREHOUSE,
            )
        )

    assert result is None


# ---------------------------------------------------
# F9 and F10 call F18
# ---------------------------------------------------

def test_f9_status_change_notifies():
    order = fake_order(status=OrderStatus.PLACED, trip_id=None)
    updated = fake_order(status=OrderStatus.WAREHOUSE, trip_id=None)
    user = fake_user(Role.DISPATCHER)

    find_one = MagicMock()
    find_one.return_value.update = AsyncMock(
        return_value=SimpleNamespace(modified_count=1)
    )

    with (
        patch.object(
            order_lifecycle_service,
            "get_order_document",
            AsyncMock(return_value=order),
        ),
        patch.object(
            order_lifecycle_service,
            "authorize_order_view",
            AsyncMock(return_value=(None, None)),
        ),
        patch.object(
            order_lifecycle_service.Order,
            "find_one",
            find_one,
        ),
        patch.object(
            order_lifecycle_service.Order,
            "get",
            AsyncMock(return_value=updated),
        ),
        patch.object(
            order_lifecycle_service,
            "order_to_lifecycle_response",
            AsyncMock(return_value="response"),
        ),
        patch.object(
            order_lifecycle_service,
            "notify_order_status_change",
            AsyncMock(),
        ) as notify,
    ):
        asyncio.run(
            order_lifecycle_service.change_order_status(
                str(ORDER_ID),
                OrderStatus.WAREHOUSE,
                user,
            )
        )

    notify.assert_awaited_once_with(
        updated,
        OrderStatus.PLACED,
        OrderStatus.WAREHOUSE,
        changed_by=user,
        trip=None,
    )


def test_f9_conflict_does_not_notify():
    find_one = MagicMock()
    find_one.return_value.update = AsyncMock(
        return_value=SimpleNamespace(modified_count=0)
    )

    with (
        patch.object(
            order_lifecycle_service,
            "get_order_document",
            AsyncMock(
                return_value=fake_order(
                    status=OrderStatus.PLACED,
                    trip_id=None,
                )
            ),
        ),
        patch.object(
            order_lifecycle_service,
            "authorize_order_view",
            AsyncMock(return_value=(None, None)),
        ),
        patch.object(
            order_lifecycle_service.Order,
            "find_one",
            find_one,
        ),
        patch.object(
            order_lifecycle_service,
            "notify_order_status_change",
            AsyncMock(),
        ) as notify,
    ):
        with pytest.raises(
            order_lifecycle_service.LifecycleConflictError
        ):
            asyncio.run(
                order_lifecycle_service.change_order_status(
                    str(ORDER_ID),
                    OrderStatus.WAREHOUSE,
                    fake_user(Role.DISPATCHER),
                )
            )

    notify.assert_not_awaited()


class FakeUpload:
    filename = "door.jpg"

    def __init__(self, data):
        self.data = data

    async def read(self, size=-1):
        return self.data if size < 0 else self.data[:size]

    async def close(self):
        pass


class FakeProof:
    def __init__(self, **values):
        self.id = ObjectId()
        self.__dict__.update(values)


def run_proof_upload(tmp_path, record):
    order = fake_order(status=OrderStatus.OUT_FOR_DELIVERY)
    delivered = fake_order(
        status=OrderStatus.DELIVERED,
        delivered_at=NOW,
    )
    trip = SimpleNamespace(
        id=TRIP_ID,
        driver_id=DRIVER_ID,
        status="dispatched",
        order_ids=[ORDER_ID],
    )
    user = fake_user(Role.DRIVER, DRIVER_USER_ID)
    proof_service = delivery_proof_service

    with (
        patch.object(proof_service, "PROOF_UPLOAD_DIR", tmp_path),
        patch.object(proof_service, "DeliveryProof", FakeProof),
        patch.object(
            proof_service.Order,
            "get",
            AsyncMock(side_effect=[order, delivered]),
        ),
        patch.object(
            proof_service.Trip,
            "get",
            AsyncMock(return_value=trip),
        ),
        patch.object(
            proof_service,
            "driver_for_user",
            AsyncMock(
                return_value=SimpleNamespace(id=DRIVER_ID)
            ),
        ),
        patch.object(
            proof_service,
            "ensure_order_can_be_proved",
            MagicMock(),
        ),
        patch.object(proof_service, "record_delivery", record),
        patch.object(
            proof_service,
            "proof_to_response",
            MagicMock(return_value="response"),
        ),
        patch.object(
            proof_service,
            "notify_order_status_change",
            AsyncMock(),
        ) as notify,
    ):
        try:
            asyncio.run(
                proof_service.submit_delivery_proof(
                    str(ORDER_ID),
                    FakeUpload(b"\xff\xd8\xff" + b"0" * 100),
                    user,
                )
            )
        except RuntimeError:
            pass

    return notify, delivered, user, trip


def test_f10_delivery_notifies(tmp_path):
    notify, delivered, user, trip = run_proof_upload(
        tmp_path,
        AsyncMock(),
    )

    notify.assert_awaited_once_with(
        delivered,
        OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.DELIVERED,
        changed_by=user,
        trip=trip,
    )


def test_f10_rejected_delivery_does_not_notify(tmp_path):
    notify, _, _, _ = run_proof_upload(
        tmp_path,
        AsyncMock(side_effect=RuntimeError("rejected")),
    )

    notify.assert_not_awaited()


# ---------------------------------------------------
# Reading and marking notifications
# ---------------------------------------------------

def notification_query(items, total=None):
    query = MagicMock()
    query.sort.return_value = query
    query.skip.return_value = query
    query.limit.return_value = query
    query.to_list = AsyncMock(return_value=items)
    query.count = AsyncMock(
        return_value=len(items) if total is None else total
    )

    return query


def test_list_only_own_notifications():
    user = fake_user(Role.CUSTOMER, CUSTOMER_ID)
    query = notification_query([fake_notification()])

    with patch.object(
        service.Notification,
        "find",
        MagicMock(return_value=query),
    ) as find:
        result = asyncio.run(
            service.list_notifications(user)
        )

    assert find.call_args_list[0].args[0] == {
        "user_id": CUSTOMER_ID,
    }
    assert result.total == 1
    assert result.unread_count == 1
    assert result.items[0].id == str(NOTIFICATION_ID)
    assert result.items[0].order_status == OrderStatus.DELIVERED
    query.sort.assert_called_once_with("-created_at")


def test_list_unread_only_filter():
    user = fake_user(Role.CUSTOMER, CUSTOMER_ID)
    query = notification_query([])

    with patch.object(
        service.Notification,
        "find",
        MagicMock(return_value=query),
    ) as find:
        asyncio.run(
            service.list_notifications(
                user,
                unread_only=True,
                page=2,
                page_size=5,
            )
        )

    assert find.call_args_list[0].args[0] == {
        "user_id": CUSTOMER_ID,
        "is_read": False,
    }
    query.skip.assert_called_once_with(5)
    query.limit.assert_called_once_with(5)


def test_unread_count():
    user = fake_user(Role.DRIVER, DRIVER_USER_ID)
    query = notification_query([], total=4)

    with patch.object(
        service.Notification,
        "find",
        MagicMock(return_value=query),
    ) as find:
        result = asyncio.run(
            service.get_unread_count(user)
        )

    assert result.unread_count == 4
    find.assert_called_once_with({
        "user_id": DRIVER_USER_ID,
        "is_read": False,
    })


def test_mark_read_invalid_id_is_not_found():
    with pytest.raises(service.NotificationNotFoundError):
        asyncio.run(
            service.mark_notification_read(
                "not-an-id",
                fake_user(Role.CUSTOMER),
            )
        )


def test_mark_read_other_users_notification_is_not_found():
    with patch.object(
        service.Notification,
        "find_one",
        AsyncMock(return_value=None),
    ) as find_one:
        with pytest.raises(service.NotificationNotFoundError):
            asyncio.run(
                service.mark_notification_read(
                    str(NOTIFICATION_ID),
                    fake_user(Role.CUSTOMER, CUSTOMER_ID),
                )
            )

    assert find_one.await_args.args[0] == {
        "_id": NOTIFICATION_ID,
        "user_id": CUSTOMER_ID,
    }


def test_mark_read_sets_read_time():
    notification = fake_notification()

    with patch.object(
        service.Notification,
        "find_one",
        AsyncMock(return_value=notification),
    ):
        result = asyncio.run(
            service.mark_notification_read(
                str(NOTIFICATION_ID),
                fake_user(Role.CUSTOMER, CUSTOMER_ID),
            )
        )

    notification.set.assert_awaited_once()
    assert result.is_read is True
    assert result.read_at is not None


def test_mark_read_twice_changes_nothing():
    notification = fake_notification(is_read=True, read_at=NOW)

    with patch.object(
        service.Notification,
        "find_one",
        AsyncMock(return_value=notification),
    ):
        result = asyncio.run(
            service.mark_notification_read(
                str(NOTIFICATION_ID),
                fake_user(Role.CUSTOMER, CUSTOMER_ID),
            )
        )

    notification.set.assert_not_awaited()
    assert result.read_at == NOW


def test_mark_all_read():
    query = MagicMock()
    query.update = AsyncMock(
        return_value=SimpleNamespace(modified_count=3)
    )

    with patch.object(
        service.Notification,
        "find",
        MagicMock(return_value=query),
    ) as find:
        result = asyncio.run(
            service.mark_all_notifications_read(
                fake_user(Role.DISPATCHER)
            )
        )

    find.assert_called_once_with({
        "user_id": DISPATCHER_ID,
        "is_read": False,
    })
    assert result.updated == 3
    assert result.unread_count == 0


# ---------------------------------------------------
# API (NotificationRouter)
# ---------------------------------------------------

def sample_list():
    return service.NotificationListResponse(
        items=[
            service.notification_to_response(
                fake_notification()
            )
        ],
        total=1,
        unread_count=1,
        page=1,
        page_size=20,
    )


def test_api_requires_login():
    response = asyncio.run(
        call_api(make_app(), "GET", BASE_URL)
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "role",
    [
        Role.ADMIN,
        Role.DISPATCHER,
        Role.DRIVER,
        Role.CUSTOMER,
    ],
)
def test_api_list_for_every_role(role):
    with patch(
        "app.controllers.notifications_controller"
        ".list_notifications",
        AsyncMock(return_value=sample_list()),
    ) as mocked:
        response = asyncio.run(
            call_api(
                make_app(role),
                "GET",
                f"{BASE_URL}?unread_only=true&page_size=5",
            )
        )

    assert response.status_code == 200
    assert response.json()["unread_count"] == 1
    assert mocked.await_args.kwargs == {
        "unread_only": True,
        "page": 1,
        "page_size": 5,
    }


def test_api_unread_count():
    with patch(
        "app.controllers.notifications_controller"
        ".get_unread_count",
        AsyncMock(
            return_value=service.UnreadCountResponse(
                unread_count=2
            )
        ),
    ):
        response = asyncio.run(
            call_api(
                make_app(Role.CUSTOMER),
                "GET",
                f"{BASE_URL}/unread-count",
            )
        )

    assert response.status_code == 200
    assert response.json() == {"unread_count": 2}


def test_api_mark_read_requires_csrf():
    response = asyncio.run(
        call_api(
            make_app(Role.CUSTOMER, skip_csrf=False),
            "PATCH",
            f"{BASE_URL}/{NOTIFICATION_ID}/read",
        )
    )

    assert response.status_code == 403


def test_api_mark_read_not_found():
    with patch(
        "app.controllers.notifications_controller"
        ".mark_notification_read",
        AsyncMock(
            side_effect=service.NotificationNotFoundError(
                "Notification not found."
            )
        ),
    ):
        response = asyncio.run(
            call_api(
                make_app(Role.CUSTOMER),
                "PATCH",
                f"{BASE_URL}/{NOTIFICATION_ID}/read",
            )
        )

    assert response.status_code == 404
    assert response.json()["detail"] == "Notification not found."


def test_api_mark_all_read():
    with patch(
        "app.controllers.notifications_controller"
        ".mark_all_notifications_read",
        AsyncMock(
            return_value=service.MarkAllReadResponse(
                updated=2,
                unread_count=0,
            )
        ),
    ):
        response = asyncio.run(
            call_api(
                make_app(Role.DRIVER),
                "PATCH",
                f"{BASE_URL}/read-all",
            )
        )

    assert response.status_code == 200
    assert response.json() == {
        "updated": 2,
        "unread_count": 0,
    }