import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pymongo.errors import DuplicateKeyError

from app.core.access_control import (
    get_current_user,
    require_csrf,
)
from app.controllers.delivery_proof_controller import (
    router,
)
from app.models.delivery_proof import (
    DeliveryProof,
    MAX_PROOF_PHOTO_BYTES,
)
from app.models.order import Order, OrderStatus
from app.models.trip import TripStatus
from app.models.user import Role

from app.schemas.delivery_proof_schemas import (
    DeliveryProofListResponse,
    DeliveryProofResponse,
    PendingDeliveryOrderListResponse,
)

from app.services import delivery_proof_service as service
from app.services.delivery_proof_service import (
    DeliveryProofConflictError,
    DeliveryProofNotFoundError,
    DeliveryProofPermissionError,
    DeliveryProofValidationError,
    build_proof_file_name,
    build_proof_filter,
    can_view_proof,
    clean_original_file_name,
    detect_image_type,
    ensure_order_can_be_proved,
    ensure_trip_orders_delivered,
    proof_file_path,
    proof_to_response,
    validate_proof_photo,
)
from app.services.dispatch_planning_service import (
    DispatchConflictError,
    complete_trip,
)


CUSTOMER_ID = ObjectId("507f1f77bcf86cd799439011")
OTHER_CUSTOMER_ID = ObjectId("507f1f77bcf86cd799439012")
ORDER_ID = ObjectId("507f1f77bcf86cd799439013")
TRIP_ID = ObjectId("507f1f77bcf86cd799439014")
DRIVER_ID = ObjectId("507f1f77bcf86cd799439015")
USER_ID = ObjectId("507f1f77bcf86cd799439016")
OTHER_DRIVER_ID = ObjectId("507f1f77bcf86cd799439017")
PROOF_ID = ObjectId("507f1f77bcf86cd799439018")

BASE_URL = "/api/v1/delivery-proofs"

JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 100
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
WEBP_BYTES = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 100

NOW = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------
# Fakes
# ------------------------------------------------------------

def fake_user(role, user_id=USER_ID):
    return SimpleNamespace(id=user_id, role=role)


def fake_order(
    status=OrderStatus.OUT_FOR_DELIVERY,
    trip_id=TRIP_ID,
    delivered_at=None,
):
    return SimpleNamespace(
        id=ORDER_ID,
        customer_id=CUSTOMER_ID,
        reference_code="FP-F10-TEST",
        pickup_address="Uttara, Dhaka",
        delivery_address="Mirpur, Dhaka",
        status=status,
        trip_id=trip_id,
        is_rush=False,
        updated_at=None,
        delivered_at=delivered_at,
    )


def fake_trip(
    status=TripStatus.DISPATCHED,
    driver_id=DRIVER_ID,
    order_ids=None,
):
    return SimpleNamespace(
        id=TRIP_ID,
        status=status,
        driver_id=driver_id,
        order_ids=(
            [ORDER_ID]
            if order_ids is None
            else order_ids
        ),
    )


def fake_driver(driver_id=DRIVER_ID):
    return SimpleNamespace(id=driver_id, user_id=USER_ID)


def fake_proof(
    customer_id=CUSTOMER_ID,
    driver_id=DRIVER_ID,
    file_name=f"{ORDER_ID}-abc.jpg",
):
    return SimpleNamespace(
        id=PROOF_ID,
        order_id=ORDER_ID,
        order_reference="FP-F10-TEST",
        trip_id=TRIP_ID,
        driver_id=driver_id,
        customer_id=customer_id,
        file_name=file_name,
        original_file_name="door.jpg",
        content_type="image/jpeg",
        size_bytes=len(JPEG_BYTES),
        uploaded_at=NOW,
    )


class FakeUpload:
    def __init__(self, data, filename="door.jpg"):
        self.data = data
        self.filename = filename
        self.read_sizes = []

    async def read(self, size=-1):
        self.read_sizes.append(size)
        return self.data if size < 0 else self.data[:size]

    async def close(self):
        pass


class FakeProofDocument:
    """Stands in for the Beanie document in service tests."""

    def __init__(self, **values):
        self.id = PROOF_ID
        self.__dict__.update(values)


def sample_response():
    return DeliveryProofResponse(
        id=str(PROOF_ID),
        order_id=str(ORDER_ID),
        order_reference="FP-F10-TEST",
        trip_id=str(TRIP_ID),
        driver_id=str(DRIVER_ID),
        content_type="image/jpeg",
        size_bytes=len(JPEG_BYTES),
        original_file_name="door.jpg",
        uploaded_at=NOW,
        order_status=OrderStatus.DELIVERED,
        delivered_at=NOW,
        photo_url=f"{BASE_URL}/{PROOF_ID}/photo",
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


async def call_api(app, method, url, **kwargs):
    transport = ASGITransport(app=app)

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        return await client.request(method, url, **kwargs)


# ------------------------------------------------------------
# Model
# ------------------------------------------------------------

def test_order_has_delivery_fields():
    fields = Order.model_fields

    assert fields["delivered_at"].default is None
    assert fields["delivery_proof_id"].default is None


def test_one_proof_per_order_index():
    indexes = DeliveryProof.Settings.indexes
    unique = [
        index for index in indexes
        if not isinstance(index, str)
        and index.document.get("unique")
    ]

    assert len(unique) == 1
    assert unique[0].document["key"] == {"order_id": 1}


def test_proof_collection_name():
    assert DeliveryProof.Settings.name == "delivery_proofs"


# ------------------------------------------------------------
# Photo checks
# ------------------------------------------------------------

@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (JPEG_BYTES, "image/jpeg"),
        (PNG_BYTES, "image/png"),
        (WEBP_BYTES, "image/webp"),
        (b"%PDF-1.7 not an image", None),
        (b"GIF89a" + b"\x00" * 10, None),
        (b"RIFF\x00\x00\x00\x00WAVE", None),
        (b"", None),
    ],
)
def test_detect_image_type(data, expected):
    assert detect_image_type(data) == expected


def test_valid_photo_returns_type():
    assert validate_proof_photo(PNG_BYTES) == "image/png"


def test_empty_photo_rejected():
    with pytest.raises(
        DeliveryProofValidationError,
        match="Choose a photo",
    ):
        validate_proof_photo(b"")


def test_photo_over_5mb_rejected():
    data = JPEG_BYTES + b"\x00" * MAX_PROOF_PHOTO_BYTES

    with pytest.raises(
        DeliveryProofValidationError,
        match="5 MB",
    ):
        validate_proof_photo(data)


def test_photo_of_exactly_5mb_accepted():
    data = JPEG_BYTES + b"\x00" * (
        MAX_PROOF_PHOTO_BYTES - len(JPEG_BYTES)
    )

    assert validate_proof_photo(data) == "image/jpeg"


def test_renamed_non_image_rejected():
    with pytest.raises(
        DeliveryProofValidationError,
        match="JPEG, PNG or WebP",
    ):
        validate_proof_photo(b"MZ fake program")


def test_original_file_name_cleaned():
    assert clean_original_file_name(
        "../../etc/passwd"
    ) == "passwd"
    assert clean_original_file_name(
        "C:\\Users\\me\\door.jpg"
    ) == "door.jpg"
    assert clean_original_file_name(None) is None
    assert clean_original_file_name("   ") is None
    assert len(
        clean_original_file_name("a" * 400 + ".jpg")
    ) == 255


def test_stored_file_name_is_generated():
    name = build_proof_file_name(ORDER_ID, "image/png")

    assert name.startswith(f"{ORDER_ID}-")
    assert name.endswith(".png")
    assert name != build_proof_file_name(
        ORDER_ID,
        "image/png",
    )


def test_proof_path_stays_in_folder():
    path = proof_file_path("../../secret.jpg")

    assert path.parent == service.PROOF_UPLOAD_DIR
    assert path.name == "secret.jpg"


# ------------------------------------------------------------
# Who may upload (SRS: assigned driver, Out for Delivery)
# ------------------------------------------------------------

def test_assigned_driver_can_prove_out_for_delivery():
    ensure_order_can_be_proved(
        fake_order(),
        fake_trip(),
        fake_driver(),
    )


def test_user_without_driver_profile_blocked():
    with pytest.raises(DeliveryProofPermissionError):
        ensure_order_can_be_proved(
            fake_order(),
            fake_trip(),
            None,
        )


def test_other_driver_gets_not_found():
    with pytest.raises(DeliveryProofNotFoundError):
        ensure_order_can_be_proved(
            fake_order(),
            fake_trip(),
            fake_driver(OTHER_DRIVER_ID),
        )


def test_order_without_trip_not_found():
    with pytest.raises(DeliveryProofNotFoundError):
        ensure_order_can_be_proved(
            fake_order(trip_id=None),
            None,
            fake_driver(),
        )


def test_order_missing_from_trip_not_found():
    with pytest.raises(DeliveryProofNotFoundError):
        ensure_order_can_be_proved(
            fake_order(),
            fake_trip(order_ids=[ObjectId()]),
            fake_driver(),
        )


@pytest.mark.parametrize(
    "order_status",
    [
        OrderStatus.PLACED,
        OrderStatus.WAREHOUSE,
    ],
)
def test_order_not_out_for_delivery_rejected(order_status):
    with pytest.raises(
        DeliveryProofConflictError,
        match="Out for Delivery",
    ):
        ensure_order_can_be_proved(
            fake_order(status=order_status),
            fake_trip(),
            fake_driver(),
        )


def test_delivered_order_cannot_be_proved_again():
    with pytest.raises(
        DeliveryProofConflictError,
        match="already delivered",
    ):
        ensure_order_can_be_proved(
            fake_order(status=OrderStatus.DELIVERED),
            fake_trip(),
            fake_driver(),
        )


@pytest.mark.parametrize(
    "trip_status",
    [
        TripStatus.COMPLETED,
        TripStatus.CANCELLED,
    ],
)
def test_inactive_trip_rejected(trip_status):
    with pytest.raises(
        DeliveryProofConflictError,
        match="no longer active",
    ):
        ensure_order_can_be_proved(
            fake_order(),
            fake_trip(status=trip_status),
            fake_driver(),
        )


# ------------------------------------------------------------
# Who may view
# ------------------------------------------------------------

@pytest.mark.parametrize(
    "role",
    [Role.ADMIN, Role.DISPATCHER],
)
def test_staff_can_view_any_proof(role):
    assert can_view_proof(fake_proof(), fake_user(role))


def test_customer_views_only_own_proof():
    own = fake_user(Role.CUSTOMER, CUSTOMER_ID)
    other = fake_user(Role.CUSTOMER, OTHER_CUSTOMER_ID)

    assert can_view_proof(fake_proof(), own)
    assert not can_view_proof(fake_proof(), other)


def test_driver_views_only_own_proof():
    user = fake_user(Role.DRIVER)

    assert can_view_proof(
        fake_proof(),
        user,
        fake_driver(),
    )
    assert not can_view_proof(
        fake_proof(),
        user,
        fake_driver(OTHER_DRIVER_ID),
    )
    assert not can_view_proof(fake_proof(), user, None)


def test_proof_filters_by_role():
    assert build_proof_filter(fake_user(Role.ADMIN)) == {}
    assert build_proof_filter(
        fake_user(Role.DISPATCHER)
    ) == {}
    assert build_proof_filter(
        fake_user(Role.CUSTOMER, CUSTOMER_ID)
    ) == {"customer_id": CUSTOMER_ID}
    assert build_proof_filter(
        fake_user(Role.DRIVER),
        fake_driver(),
    ) == {"driver_id": DRIVER_ID}
    assert build_proof_filter(
        fake_user(Role.DRIVER),
        None,
    ) is None


def test_proof_response_shape():
    response = proof_to_response(
        fake_proof(),
        fake_order(
            status=OrderStatus.DELIVERED,
            delivered_at=NOW,
        ),
    )

    assert response.order_status == OrderStatus.DELIVERED
    assert response.delivered_at == NOW
    assert response.photo_url == (
        f"{BASE_URL}/{PROOF_ID}/photo"
    )
    assert "file_name" not in response.model_dump()


# ------------------------------------------------------------
# Upload use case (database and transaction mocked)
# ------------------------------------------------------------

def run_submit(
    tmp_path,
    upload,
    user=None,
    order=None,
    trip=None,
    driver="default",
    record=None,
):
    order = order or fake_order()
    delivered = fake_order(
        status=OrderStatus.DELIVERED,
        delivered_at=NOW,
    )

    with (
        patch.object(service, "PROOF_UPLOAD_DIR", tmp_path),
        patch.object(service, "DeliveryProof", FakeProofDocument),
        patch.object(
            service.Order,
            "get",
            AsyncMock(side_effect=[order, delivered]),
        ),
        patch.object(
            service.Trip,
            "get",
            AsyncMock(return_value=trip or fake_trip()),
        ),
        patch.object(
            service,
            "driver_for_user",
            AsyncMock(
                return_value=(
                    fake_driver()
                    if driver == "default"
                    else driver
                )
            ),
        ),
        patch.object(
            service,
            "record_delivery",
            record or AsyncMock(),
        ) as mocked_record,
    ):
        result = asyncio.run(
            service.submit_delivery_proof(
                str(ORDER_ID),
                upload,
                user or fake_user(Role.DRIVER),
            )
        )

        return result, mocked_record


def test_upload_marks_order_delivered(tmp_path):
    result, mocked_record = run_submit(
        tmp_path,
        FakeUpload(JPEG_BYTES),
    )

    assert result.order_status == OrderStatus.DELIVERED
    assert result.delivered_at == NOW
    assert result.content_type == "image/jpeg"
    assert result.original_file_name == "door.jpg"

    proof, order, when = mocked_record.await_args.args

    assert proof.driver_id == DRIVER_ID
    assert proof.uploaded_by == USER_ID
    assert proof.customer_id == CUSTOMER_ID
    assert proof.trip_id == TRIP_ID
    assert len(proof.sha256) == 64
    assert order.id == ORDER_ID
    assert proof.uploaded_at == when

    saved = list(tmp_path.iterdir())

    assert len(saved) == 1
    assert saved[0].read_bytes() == JPEG_BYTES
    assert saved[0].name == proof.file_name


def test_upload_reads_at_most_limit_plus_one(tmp_path):
    upload = FakeUpload(PNG_BYTES)

    run_submit(tmp_path, upload)

    assert upload.read_sizes == [
        MAX_PROOF_PHOTO_BYTES + 1
    ]


def test_invalid_photo_saves_nothing(tmp_path):
    with pytest.raises(DeliveryProofValidationError):
        run_submit(
            tmp_path,
            FakeUpload(b"not a photo"),
        )

    assert list(tmp_path.iterdir()) == []


def test_failed_save_removes_photo(tmp_path):
    record = AsyncMock(
        side_effect=DeliveryProofConflictError(
            "already uploaded"
        )
    )

    with pytest.raises(DeliveryProofConflictError):
        run_submit(
            tmp_path,
            FakeUpload(JPEG_BYTES),
            record=record,
        )

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "role",
    [Role.ADMIN, Role.DISPATCHER, Role.CUSTOMER],
)
def test_only_drivers_upload(tmp_path, role):
    with pytest.raises(DeliveryProofPermissionError):
        run_submit(
            tmp_path,
            FakeUpload(JPEG_BYTES),
            user=fake_user(role),
        )


def test_other_driver_upload_not_found(tmp_path):
    with pytest.raises(DeliveryProofNotFoundError):
        run_submit(
            tmp_path,
            FakeUpload(JPEG_BYTES),
            driver=fake_driver(OTHER_DRIVER_ID),
        )

    assert list(tmp_path.iterdir()) == []


def test_invalid_order_id_not_found():
    with pytest.raises(DeliveryProofNotFoundError):
        asyncio.run(
            service.submit_delivery_proof(
                "not-an-id",
                FakeUpload(JPEG_BYTES),
                fake_user(Role.DRIVER),
            )
        )


# ------------------------------------------------------------
# The transaction (MongoDB session mocked)
# ------------------------------------------------------------

class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def start_transaction(self):
        return FakeTransaction()


def run_record(modified_count=1, insert_error=None):
    proof = SimpleNamespace(
        id=PROOF_ID,
        insert=AsyncMock(side_effect=insert_error),
    )
    order = fake_order()

    query = MagicMock()
    query.update = AsyncMock(
        return_value=SimpleNamespace(
            modified_count=modified_count
        )
    )

    fake_client = SimpleNamespace(
        start_session=lambda: FakeSession()
    )

    with (
        patch.object(service, "client", fake_client),
        patch.object(
            service.Order,
            "find_one",
            MagicMock(return_value=query),
        ) as find_one,
    ):
        asyncio.run(
            service.record_delivery(proof, order, NOW)
        )

    return proof, find_one, query


def test_record_sets_delivered_and_timestamp():
    proof, find_one, query = run_record()

    proof.insert.assert_awaited_once()

    condition = find_one.call_args.args[0]

    assert condition == {
        "_id": ORDER_ID,
        "status": "out_for_delivery",
        "trip_id": TRIP_ID,
    }

    changes = query.update.await_args.args[0]["$set"]

    assert changes == {
        "status": "delivered",
        "delivered_at": NOW,
        "delivery_proof_id": PROOF_ID,
        "updated_at": NOW,
    }


def test_record_conflict_when_order_changed():
    with pytest.raises(
        DeliveryProofConflictError,
        match="changed by another request",
    ):
        run_record(modified_count=0)


def test_record_second_proof_rejected():
    with pytest.raises(
        DeliveryProofConflictError,
        match="already been uploaded",
    ):
        run_record(
            insert_error=DuplicateKeyError("dup")
        )


# ------------------------------------------------------------
# F11 trip completion now needs every order Delivered
# ------------------------------------------------------------

def test_trip_with_all_orders_delivered_passes():
    with patch.object(
        service,
        "count_undelivered_orders",
        AsyncMock(return_value=0),
    ):
        asyncio.run(
            ensure_trip_orders_delivered(fake_trip())
        )


def test_trip_with_undelivered_orders_blocked():
    with patch.object(
        service,
        "count_undelivered_orders",
        AsyncMock(return_value=2),
    ):
        with pytest.raises(
            DeliveryProofConflictError,
            match="2 orders on this trip",
        ):
            asyncio.run(
                ensure_trip_orders_delivered(fake_trip())
            )


def test_complete_trip_refused_until_delivered():
    trip = fake_trip()
    trip.save = AsyncMock()

    fake_client = SimpleNamespace(
        start_session=lambda: FakeSession()
    )

    with (
        patch(
            "app.services.dispatch_planning_service.client",
            fake_client,
        ),
        patch(
            "app.services.dispatch_planning_service"
            ".get_trip_document",
            AsyncMock(return_value=trip),
        ),
        patch.object(
            service,
            "count_undelivered_orders",
            AsyncMock(return_value=1),
        ),
    ):
        with pytest.raises(
            DispatchConflictError,
            match="1 order on this trip",
        ):
            asyncio.run(complete_trip(str(TRIP_ID)))

    trip.save.assert_not_awaited()
    assert trip.status == TripStatus.DISPATCHED


# ------------------------------------------------------------
# Lists and photo (database mocked)
# ------------------------------------------------------------

def test_pending_list_only_for_drivers():
    with pytest.raises(DeliveryProofPermissionError):
        asyncio.run(
            service.list_pending_deliveries(
                fake_user(Role.DISPATCHER)
            )
        )


def test_pending_list_empty_without_driver_profile():
    with patch.object(
        service,
        "driver_for_user",
        AsyncMock(return_value=None),
    ):
        result = asyncio.run(
            service.list_pending_deliveries(
                fake_user(Role.DRIVER)
            )
        )

    assert result.total == 0


def test_pending_list_uses_dispatched_trips():
    trip_query = MagicMock()
    trip_query.to_list = AsyncMock(
        return_value=[fake_trip()]
    )

    order_query = MagicMock()
    order_query.sort.return_value.to_list = AsyncMock(
        return_value=[fake_order()]
    )

    with (
        patch.object(
            service,
            "driver_for_user",
            AsyncMock(return_value=fake_driver()),
        ),
        patch.object(
            service.Trip,
            "find",
            MagicMock(return_value=trip_query),
        ) as trip_find,
        patch.object(
            service.Order,
            "find",
            MagicMock(return_value=order_query),
        ) as order_find,
    ):
        result = asyncio.run(
            service.list_pending_deliveries(
                fake_user(Role.DRIVER)
            )
        )

    assert trip_find.call_args.args[0] == {
        "driver_id": DRIVER_ID,
        "status": "dispatched",
    }
    assert order_find.call_args.args[0] == {
        "trip_id": {"$in": [TRIP_ID]},
        "status": "out_for_delivery",
    }
    assert result.total == 1
    assert result.items[0].reference_code == "FP-F10-TEST"


def test_photo_of_other_customer_hidden(tmp_path):
    with patch.object(
        service.DeliveryProof,
        "get",
        AsyncMock(return_value=fake_proof()),
    ):
        with pytest.raises(DeliveryProofNotFoundError):
            asyncio.run(
                service.get_proof_photo(
                    str(PROOF_ID),
                    fake_user(
                        Role.CUSTOMER,
                        OTHER_CUSTOMER_ID,
                    ),
                )
            )


def test_missing_photo_file_reported(tmp_path):
    with (
        patch.object(service, "PROOF_UPLOAD_DIR", tmp_path),
        patch.object(
            service.DeliveryProof,
            "get",
            AsyncMock(return_value=fake_proof()),
        ),
    ):
        with pytest.raises(
            DeliveryProofNotFoundError,
            match="missing",
        ):
            asyncio.run(
                service.get_proof_photo(
                    str(PROOF_ID),
                    fake_user(Role.ADMIN),
                )
            )


def test_owner_customer_gets_photo(tmp_path):
    proof = fake_proof()
    (tmp_path / proof.file_name).write_bytes(JPEG_BYTES)

    with (
        patch.object(service, "PROOF_UPLOAD_DIR", tmp_path),
        patch.object(
            service.DeliveryProof,
            "get",
            AsyncMock(return_value=proof),
        ),
    ):
        path, content_type = asyncio.run(
            service.get_proof_photo(
                str(PROOF_ID),
                fake_user(Role.CUSTOMER, CUSTOMER_ID),
            )
        )

    assert path.read_bytes() == JPEG_BYTES
    assert content_type == "image/jpeg"


# ------------------------------------------------------------
# Controller and permissions
# ------------------------------------------------------------

def test_driver_upload_endpoint_returns_201():
    app = make_app(Role.DRIVER)

    with patch(
        "app.controllers.delivery_proof_controller"
        ".submit_delivery_proof",
        AsyncMock(return_value=sample_response()),
    ) as mocked:
        response = asyncio.run(
            call_api(
                app,
                "POST",
                f"{BASE_URL}/orders/{ORDER_ID}",
                files={
                    "photo": (
                        "door.jpg",
                        JPEG_BYTES,
                        "image/jpeg",
                    )
                },
            )
        )

    assert response.status_code == 201
    assert response.json()["order_status"] == "delivered"
    assert mocked.await_args.args[0] == str(ORDER_ID)


def test_upload_without_photo_is_422():
    app = make_app(Role.DRIVER)

    response = asyncio.run(
        call_api(
            app,
            "POST",
            f"{BASE_URL}/orders/{ORDER_ID}",
        )
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "role",
    [Role.ADMIN, Role.DISPATCHER, Role.CUSTOMER],
)
def test_non_driver_upload_is_403(role):
    app = make_app(role)

    response = asyncio.run(
        call_api(
            app,
            "POST",
            f"{BASE_URL}/orders/{ORDER_ID}",
            files={
                "photo": (
                    "door.jpg",
                    JPEG_BYTES,
                    "image/jpeg",
                )
            },
        )
    )

    assert response.status_code == 403


def test_upload_needs_csrf():
    app = make_app(Role.DRIVER, skip_csrf=False)

    response = asyncio.run(
        call_api(
            app,
            "POST",
            f"{BASE_URL}/orders/{ORDER_ID}",
            files={
                "photo": (
                    "door.jpg",
                    JPEG_BYTES,
                    "image/jpeg",
                )
            },
        )
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "CSRF validation failed."
    )


def test_unauthenticated_request_is_401():
    app = make_app()

    response = asyncio.run(
        call_api(app, "GET", BASE_URL)
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (DeliveryProofNotFoundError("Order not found."), 404),
        (DeliveryProofPermissionError("No."), 403),
        (DeliveryProofConflictError("Already."), 409),
        (DeliveryProofValidationError("Bad photo."), 422),
    ],
)
def test_upload_errors_mapped(error, code):
    app = make_app(Role.DRIVER)

    with patch(
        "app.controllers.delivery_proof_controller"
        ".submit_delivery_proof",
        AsyncMock(side_effect=error),
    ):
        response = asyncio.run(
            call_api(
                app,
                "POST",
                f"{BASE_URL}/orders/{ORDER_ID}",
                files={
                    "photo": (
                        "door.jpg",
                        JPEG_BYTES,
                        "image/jpeg",
                    )
                },
            )
        )

    assert response.status_code == code
    assert response.json()["detail"] == str(error)


def test_pending_orders_endpoint_for_driver():
    app = make_app(Role.DRIVER)

    with patch(
        "app.controllers.delivery_proof_controller"
        ".list_pending_deliveries",
        AsyncMock(
            return_value=PendingDeliveryOrderListResponse(
                items=[],
                total=0,
            )
        ),
    ):
        response = asyncio.run(
            call_api(
                app,
                "GET",
                f"{BASE_URL}/pending-orders",
            )
        )

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0}


def test_pending_orders_endpoint_blocks_dispatcher():
    app = make_app(Role.DISPATCHER)

    response = asyncio.run(
        call_api(
            app,
            "GET",
            f"{BASE_URL}/pending-orders",
        )
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "role",
    [
        Role.ADMIN,
        Role.DISPATCHER,
        Role.DRIVER,
        Role.CUSTOMER,
    ],
)
def test_list_endpoint_for_all_roles(role):
    app = make_app(role)

    with patch(
        "app.controllers.delivery_proof_controller"
        ".list_delivery_proofs",
        AsyncMock(
            return_value=DeliveryProofListResponse(
                items=[sample_response()],
                total=1,
                page=2,
                page_size=5,
            )
        ),
    ) as mocked:
        response = asyncio.run(
            call_api(
                app,
                "GET",
                BASE_URL,
                params={"page": 2, "page_size": 5},
            )
        )

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert mocked.await_args.kwargs == {
        "page": 2,
        "page_size": 5,
    }


def test_list_endpoint_limits_page_size():
    app = make_app(Role.ADMIN)

    response = asyncio.run(
        call_api(
            app,
            "GET",
            BASE_URL,
            params={"page_size": 500},
        )
    )

    assert response.status_code == 422


def test_order_proof_endpoint_not_found():
    app = make_app(Role.CUSTOMER)

    with patch(
        "app.controllers.delivery_proof_controller"
        ".get_order_delivery_proof",
        AsyncMock(
            side_effect=DeliveryProofNotFoundError(
                "Delivery proof not found."
            )
        ),
    ):
        response = asyncio.run(
            call_api(
                app,
                "GET",
                f"{BASE_URL}/orders/{ORDER_ID}",
            )
        )

    assert response.status_code == 404


def test_photo_endpoint_returns_image(tmp_path):
    photo = tmp_path / "proof.jpg"
    photo.write_bytes(JPEG_BYTES)

    app = make_app(Role.DISPATCHER)

    with patch(
        "app.controllers.delivery_proof_controller"
        ".get_proof_photo",
        AsyncMock(return_value=(photo, "image/jpeg")),
    ):
        response = asyncio.run(
            call_api(
                app,
                "GET",
                f"{BASE_URL}/{PROOF_ID}/photo",
            )
        )

    assert response.status_code == 200
    assert response.content == JPEG_BYTES
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == (
        "private, no-store"
    )