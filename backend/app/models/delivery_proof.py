from datetime import datetime, timezone

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel


# Photo types F10 accepts. The real type is checked
# from the file's first bytes, not from its name.
PROOF_CONTENT_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}

# 5 MB is enough for a phone photo.
MAX_PROOF_PHOTO_BYTES = 5 * 1024 * 1024


class DeliveryProof(Document):
    """
    F10 - One accepted delivery photo per order.

    The photo file is saved in backend/uploads/proofs/.
    This document stores who uploaded it, for which
    order and trip, and when.
    """

    order_id: PydanticObjectId
    trip_id: PydanticObjectId
    driver_id: PydanticObjectId

    # The Driver-role user who uploaded the photo.
    uploaded_by: PydanticObjectId

    # Copied from the order so customers can list
    # their own proofs without extra lookups.
    customer_id: PydanticObjectId
    order_reference: str

    # File name we generated (never the user's name).
    file_name: str = Field(max_length=120)
    original_file_name: str | None = Field(
        default=None,
        max_length=255,
    )
    content_type: str
    size_bytes: int = Field(
        gt=0,
        le=MAX_PROOF_PHOTO_BYTES,
    )
    sha256: str = Field(
        min_length=64,
        max_length=64,
    )

    uploaded_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    class Settings:
        name = "delivery_proofs"

        indexes = [
            # Only one proof can ever be accepted per order.
            IndexModel(
                [("order_id", ASCENDING)],
                unique=True,
                name="unique_order_delivery_proof",
            ),
            IndexModel(
                [("driver_id", ASCENDING), ("uploaded_at", DESCENDING)],
                name="proof_driver_uploaded",
            ),
            IndexModel(
                [("customer_id", ASCENDING), ("uploaded_at", DESCENDING)],
                name="proof_customer_uploaded",
            ),
            "trip_id",
        ]