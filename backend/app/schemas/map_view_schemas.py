from datetime import datetime
from typing import Literal

from pydantic import BaseModel


# F16 - Map View (SRS R16).
# Coordinates are always (latitude, longitude),
# which is the order Leaflet expects.


class MapVehiclePosition(BaseModel):
    """
    The simulated vehicle position from F14.
    gps_status "not_started" means F14 was never
    started; the marker is then at the first point.
    """
    latitude: float
    longitude: float
    gps_status: str
    speed_kmh: float
    progress_percent: float
    remaining_route_km: float
    updated_at: datetime | None = None


class MapStop(BaseModel):
    sequence: int
    kind: Literal["pickup", "delivery"]
    address: str
    latitude: float
    longitude: float
    order_id: str
    order_reference: str | None = None
    order_status: str | None = None


class MapTripItem(BaseModel):
    """
    One trip on the overview map.
    vehicle is None when the trip has no usable
    F12 route (nothing can be drawn).
    """
    trip_id: str
    vehicle_registration: str
    driver_name: str
    trip_status: str
    order_count: int

    route_available: bool
    vehicle: MapVehiclePosition | None = None

    # F15 - ETA service values used for highlighting.
    eta_status: str
    eta_at: datetime | None = None
    eta_delay_minutes: float | None = None
    is_delayed: bool


class MapTripListResponse(BaseModel):
    items: list[MapTripItem]
    total: int
    delayed_count: int


class MapTripDetailResponse(MapTripItem):
    """
    One trip with everything the map draws:
    the stops, the route line and the vehicle.
    """
    stops: list[MapStop]

    # [[latitude, longitude], ...] in driving order.
    route_points: list[list[float]]

    route_distance_km: float
    route_duration_min: float
    route_source: str
    route_optimized: bool

    planned_arrival_at: datetime | None = None
    arrived_at: datetime | None = None
    delay_threshold_minutes: int