import asyncio
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from bson import ObjectId
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import BACKEND_DIR
from app.database.connection import client

from app.models.delivery_proof import (
    DeliveryProof,
    MAX_PROOF_PHOTO_BYTES,
    PROOF_CONTENT_TYPES,
)
from app.models.order import Order, OrderStatus
from app.models.trip import Trip, TripStatus
from app.models.user import Role

from app.schemas.delivery_proof_schemas import (
    DeliveryProofListResponse,
    DeliveryProofResponse,
    PendingDeliveryOrder,
    PendingDeliveryOrderListResponse,
)

# F9 already knows how to find the Driver profile
# of a logged-in Driver user. Reuse it.
from app.services.order_lifecycle_service import (
    driver_for_user,
)

# F18 - Notify users when the status changes.
from app.services.notifications_service import (
    notify_order_status_change,
)

# Photos are stored on the server, outside the code.
# This folder is in .gitignore, so it is created here.
PROOF_UPLOAD_DIR = BACKEND_DIR / "uploads" / "proofs"


class DeliveryProofNotFoundError(Exception):
    pass


class DeliveryProofPermissionError(Exception):
    pass


class DeliveryProofConflictError(Exception):
    pass


class DeliveryProofValidationError(Exception):
    pass


# ------------------------------------------------------------
# Pure helpers (no database, no files)
# ------------------------------------------------------------

def detect_image_type(data):
    """
    Returns the real image type from the file's first
    bytes, or None. A renamed .txt or .exe is rejected
    even if it is called photo.jpg.
    """
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"

    if (
        len(data) >= 12
        and data[0:4] == b"RIFF"
        and data[8:12] == b"WEBP"
    ):
        return "image/webp"

    return None


def validate_proof_photo(data):
    """
    Accepts a JPEG, PNG or WebP photo of at most 5 MB.
    Returns its content type.
    """
    if not data:
        raise DeliveryProofValidationError(
            "Choose a photo to upload."
        )

    if len(data) > MAX_PROOF_PHOTO_BYTES:
        raise DeliveryProofValidationError(
            "The photo is larger than 5 MB."
        )

    content_type = detect_image_type(data)

    if content_type not in PROOF_CONTENT_TYPES:
        raise DeliveryProofValidationError(
            "Upload a JPEG, PNG or WebP photo."
        )

    return content_type


def clean_original_file_name(file_name):
    """
    Keeps the user's file name only for display.
    It is never used as a path on the server.
    """
    if not file_name:
        return None

    name = Path(
        str(file_name).replace("\\", "/")
    ).name.strip()

    return name[:255] or None


def build_proof_file_name(order_id, content_type):
    extension = PROOF_CONTENT_TYPES[content_type]

    return f"{order_id}-{uuid4().hex}.{extension}"


def proof_file_path(file_name):
    # .name removes any folder part, so a stored value
    # can never point outside the proofs folder.
    return PROOF_UPLOAD_DIR / Path(file_name).name


def ensure_order_can_be_proved(order, trip, driver):
    """
    SRS F10: the ASSIGNED driver uploads a photo for an
    order that is OUT FOR DELIVERY.

    Orders on other drivers' trips are reported as
    "not found", the same way F9 hides them.
    """
    if driver is None:
        raise DeliveryProofPermissionError(
            "Your account is not linked to a driver profile."
        )

    if (
        order.trip_id is None
        or trip is None
        or trip.id != order.trip_id
        or order.id not in trip.order_ids
        or trip.driver_id != driver.id
    ):
        raise DeliveryProofNotFoundError(
            "Order not found."
        )

    if order.status == OrderStatus.DELIVERED:
        raise DeliveryProofConflictError(
            "This order is already delivered."
        )

    if order.status != OrderStatus.OUT_FOR_DELIVERY:
        raise DeliveryProofConflictError(
            "Only Out for Delivery orders can be delivered. "
            "Start the delivery in Order Lifecycle first."
        )

    if trip.status != TripStatus.DISPATCHED:
        raise DeliveryProofConflictError(
            "This trip is no longer active."
        )


def can_view_proof(proof, current_user, driver=None):
    """
    Admins and Dispatchers see every proof.
    A Driver sees proofs they uploaded.
    A Customer sees proofs for their own orders.
    """
    if current_user.role in (
        Role.ADMIN,
        Role.DISPATCHER,
    ):
        return True

    if current_user.role == Role.CUSTOMER:
        return proof.customer_id == current_user.id

    if current_user.role == Role.DRIVER:
        return (
            driver is not None
            and proof.driver_id == driver.id
        )

    return False


def build_proof_filter(current_user, driver=None):
    if current_user.role in (
        Role.ADMIN,
        Role.DISPATCHER,
    ):
        return {}

    if current_user.role == Role.CUSTOMER:
        return {"customer_id": current_user.id}

    if current_user.role == Role.DRIVER:
        if driver is None:
            return None

        return {"driver_id": driver.id}

    raise DeliveryProofPermissionError(
        "You cannot view delivery proofs."
    )


def proof_to_response(proof, order=None):
    return DeliveryProofResponse(
        id=str(proof.id),
        order_id=str(proof.order_id),
        order_reference=proof.order_reference,
        trip_id=str(proof.trip_id),
        driver_id=str(proof.driver_id),
        content_type=proof.content_type,
        size_bytes=proof.size_bytes,
        original_file_name=proof.original_file_name,
        uploaded_at=proof.uploaded_at,
        order_status=(
            order.status
            if order is not None
            else OrderStatus.DELIVERED
        ),
        delivered_at=(
            order.delivered_at
            if order is not None
            else None
        ),
        photo_url=(
            f"/api/v1/delivery-proofs/{proof.id}/photo"
        ),
    )


def pending_order_to_response(order):
    return PendingDeliveryOrder(
        id=str(order.id),
        reference_code=order.reference_code,
        pickup_address=order.pickup_address,
        delivery_address=order.delivery_address,
        is_rush=order.is_rush,
        status=order.status,
        trip_id=str(order.trip_id),
        updated_at=order.updated_at,
    )


# ------------------------------------------------------------
# Database and file helpers
# ------------------------------------------------------------

async def get_order_or_404(order_id):
    if not ObjectId.is_valid(order_id):
        raise DeliveryProofNotFoundError(
            "Order not found."
        )

    order = await Order.get(ObjectId(order_id))

    if order is None:
        raise DeliveryProofNotFoundError(
            "Order not found."
        )

    return order


async def read_upload(upload):
    # Read at most 5 MB + 1 byte, so a huge file is
    # rejected without loading all of it.
    data = await upload.read(
        MAX_PROOF_PHOTO_BYTES + 1
    )

    await upload.close()

    return data


async def save_photo_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    await asyncio.to_thread(path.write_bytes, data)


def delete_photo_file(path):
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


async def record_delivery(proof, order, now):
    """
    Saves the proof and marks the order Delivered in
    ONE transaction: either both happen or neither.

    The order is only changed if it is still Out for
    Delivery on the same trip (no double delivery).
    """
    try:
        async with client.start_session() as session:
            async with await session.start_transaction():
                await proof.insert(session=session)

                result = await Order.find_one(
                    {
                        "_id": order.id,
                        "status": (
                            OrderStatus.OUT_FOR_DELIVERY.value
                        ),
                        "trip_id": order.trip_id,
                    },
                    session=session,
                ).update(
                    {
                        "$set": {
                            "status": (
                                OrderStatus.DELIVERED.value
                            ),
                            "delivered_at": now,
                            "delivery_proof_id": proof.id,
                            "updated_at": now,
                        }
                    },
                    session=session,
                )

                if (
                    result is None
                    or result.modified_count != 1
                ):
                    raise DeliveryProofConflictError(
                        "Order was changed by another "
                        "request. Reload and try again."
                    )

    except DuplicateKeyError as exc:
        raise DeliveryProofConflictError(
            "A delivery proof has already been "
            "uploaded for this order."
        ) from exc

    except PyMongoError as exc:
        if exc.has_error_label(
            "TransientTransactionError"
        ):
            raise DeliveryProofConflictError(
                "Order was changed by another "
                "request. Reload and try again."
            ) from exc

        raise


async def count_undelivered_orders(trip, session=None):
    return await Order.find(
        {
            "_id": {"$in": trip.order_ids},
            "status": {
                "$ne": OrderStatus.DELIVERED.value,
            },
        },
        session=session,
    ).count()


async def ensure_trip_orders_delivered(
    trip,
    session=None,
):
    """
    Used by F11 complete_trip(). Delivered is only
    reached through F10, so a trip ends only after
    every order on it has an accepted proof photo.
    """
    remaining = await count_undelivered_orders(
        trip,
        session=session,
    )

    if remaining:
        noun, verb = (
            ("order", "needs")
            if remaining == 1
            else ("orders", "need")
        )

        raise DeliveryProofConflictError(
            f"{remaining} {noun} on this trip "
            f"still {verb} delivery proof. Complete the "
            "trip after every order is Delivered."
        )


# ------------------------------------------------------------
# Use cases
# ------------------------------------------------------------

async def list_pending_deliveries(current_user):
    if current_user.role != Role.DRIVER:
        raise DeliveryProofPermissionError(
            "Only Drivers upload delivery proof."
        )

    driver = await driver_for_user(current_user)

    if driver is None:
        return PendingDeliveryOrderListResponse(
            items=[],
            total=0,
        )

    trips = await Trip.find({
        "driver_id": driver.id,
        "status": TripStatus.DISPATCHED.value,
    }).to_list()

    trip_ids = [trip.id for trip in trips]

    if not trip_ids:
        return PendingDeliveryOrderListResponse(
            items=[],
            total=0,
        )

    orders = await Order.find({
        "trip_id": {"$in": trip_ids},
        "status": OrderStatus.OUT_FOR_DELIVERY.value,
    }).sort("reference_code").to_list()

    return PendingDeliveryOrderListResponse(
        items=[
            pending_order_to_response(order)
            for order in orders
        ],
        total=len(orders),
    )


async def submit_delivery_proof(
    order_id,
    upload,
    current_user,
):
    if current_user.role != Role.DRIVER:
        raise DeliveryProofPermissionError(
            "Only the assigned Driver can upload "
            "delivery proof."
        )

    order = await get_order_or_404(order_id)
    driver = await driver_for_user(current_user)

    trip = None

    if order.trip_id is not None:
        trip = await Trip.get(order.trip_id)

    ensure_order_can_be_proved(order, trip, driver)

    data = await read_upload(upload)
    content_type = validate_proof_photo(data)

    file_name = build_proof_file_name(
        order.id,
        content_type,
    )
    path = proof_file_path(file_name)

    now = datetime.now(timezone.utc)

    proof = DeliveryProof(
        order_id=order.id,
        trip_id=trip.id,
        driver_id=driver.id,
        uploaded_by=current_user.id,
        customer_id=order.customer_id,
        order_reference=order.reference_code,
        file_name=file_name,
        original_file_name=clean_original_file_name(
            upload.filename
        ),
        content_type=content_type,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        uploaded_at=now,
    )

    await save_photo_file(path, data)

    try:
        await record_delivery(proof, order, now)

    except Exception:
        # Not accepted: do not keep an orphan photo.
        delete_photo_file(path)
        raise

    updated_order = await Order.get(order.id)

    # F18 - The order is now Delivered. Notify the
    # customer, driver and dispatchers, and send the
    # Discord staff alert.
    await notify_order_status_change(
        updated_order or order,
        order.status,
        OrderStatus.DELIVERED,
        changed_by=current_user,
        trip=trip,
    )

    return proof_to_response(proof, updated_order)


async def list_delivery_proofs(
    current_user,
    page=1,
    page_size=10,
):
    driver = None

    if current_user.role == Role.DRIVER:
        driver = await driver_for_user(current_user)

    filters = build_proof_filter(
        current_user,
        driver,
    )

    if filters is None:
        return DeliveryProofListResponse(
            items=[],
            total=0,
            page=page,
            page_size=page_size,
        )

    query = DeliveryProof.find(filters)
    total = await query.count()

    proofs = await (
        query.sort("-uploaded_at")
        .skip((page - 1) * page_size)
        .limit(page_size)
        .to_list()
    )

    orders = {}

    if proofs:
        found = await Order.find({
            "_id": {
                "$in": [proof.order_id for proof in proofs],
            },
        }).to_list()

        orders = {order.id: order for order in found}

    return DeliveryProofListResponse(
        items=[
            proof_to_response(
                proof,
                orders.get(proof.order_id),
            )
            for proof in proofs
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_viewable_proof(proof, current_user):
    driver = None

    if current_user.role == Role.DRIVER:
        driver = await driver_for_user(current_user)

    if proof is None or not can_view_proof(
        proof,
        current_user,
        driver,
    ):
        raise DeliveryProofNotFoundError(
            "Delivery proof not found."
        )

    return proof


async def get_order_delivery_proof(
    order_id,
    current_user,
):
    if not ObjectId.is_valid(order_id):
        raise DeliveryProofNotFoundError(
            "Delivery proof not found."
        )

    proof = await DeliveryProof.find_one({
        "order_id": ObjectId(order_id),
    })

    proof = await get_viewable_proof(
        proof,
        current_user,
    )

    order = await Order.get(proof.order_id)

    return proof_to_response(proof, order)


async def get_proof_photo(proof_id, current_user):
    """
    Returns (file path, content type) for the photo.
    """
    if not ObjectId.is_valid(proof_id):
        raise DeliveryProofNotFoundError(
            "Delivery proof not found."
        )

    proof = await DeliveryProof.get(ObjectId(proof_id))

    proof = await get_viewable_proof(
        proof,
        current_user,
    )

    path = proof_file_path(proof.file_name)

    if not path.is_file():
        raise DeliveryProofNotFoundError(
            "The photo file is missing on the server."
        )

    return path, proof.content_type