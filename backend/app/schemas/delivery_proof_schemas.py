from datetime import datetime

from pydantic import BaseModel

from app.models.order import OrderStatus


class PendingDeliveryOrder(BaseModel):
    """
    An order the current driver can complete with a photo:
    Out for Delivery, on the driver's own dispatched trip.
    """

    id: str
    reference_code: str

    pickup_address: str
    delivery_address: str

    is_rush: bool
    status: OrderStatus
    trip_id: str

    updated_at: datetime | None


class PendingDeliveryOrderListResponse(BaseModel):
    items: list[PendingDeliveryOrder]
    total: int


class DeliveryProofResponse(BaseModel):
    id: str

    order_id: str
    order_reference: str
    trip_id: str
    driver_id: str

    content_type: str
    size_bytes: int
    original_file_name: str | None

    uploaded_at: datetime

    # The order after F10 (always "delivered").
    order_status: OrderStatus
    delivered_at: datetime | None

    # Relative API path of the photo.
    photo_url: str


class DeliveryProofListResponse(BaseModel):
    items: list[DeliveryProofResponse]
    total: int
    page: int
    page_size: int