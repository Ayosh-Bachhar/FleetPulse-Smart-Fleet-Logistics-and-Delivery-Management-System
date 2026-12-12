from datetime import timezone

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.models.driver import Driver
from app.models.fuel_log import (
    FUEL_COST_CURRENCY,
    FUEL_EFFICIENCY_LIMITS_KM_PER_L,
    FuelLog,
    calculate_efficiency,
    calculate_fuel_cost,
    evaluate_consumption,
)
from app.models.trip import Trip, TripStatus
from app.models.user import Role
from app.models.vehicle import Vehicle

from app.schemas.fuel_and_mileage_log_schemas import (
    FuelLogCreate,
    FuelLogResponse,
    FuelLogListResponse,
    FuelLogSummary,
    EligibleTripResponse,
    EfficiencyLimitResponse,
    FuelLimitsResponse,
)
from app.schemas.maintenance_alerts_schemas import (
    AddMileageRequest,
)
from app.services.maintenance_alerts_service import (
    add_vehicle_distance,
)


class FuelLogNotFoundError(Exception):
    pass


class FuelLogForbiddenError(Exception):
    pass


class FuelLogConflictError(Exception):
    pass


class FuelLogValidationError(Exception):
    pass


# Pure helpers (also reused by F19/F20)

def build_fuel_log_values(
    trip,
    vehicle,
    driver,
    data: FuelLogCreate,
    actor_user_id,
):
    distance = data.distance_km

    if distance is None:
        distance = trip.actual_distance_km

    if distance is None or distance <= 0:
        raise FuelLogValidationError(
            "Enter the trip distance. This trip has no "
            "actual distance recorded."
        )

    efficiency = calculate_efficiency(
        distance,
        data.fuel_litres,
    )

    unusual, note, minimum, maximum = evaluate_consumption(
        vehicle.vehicle_type,
        efficiency,
    )

    return {
        "trip_id": trip.id,
        "vehicle_id": vehicle.id,
        "driver_id": trip.driver_id,
        "recorded_by": actor_user_id,
        "vehicle_registration": vehicle.registration_number,
        "vehicle_type": vehicle.vehicle_type,
        "driver_name": (
            driver.full_name if driver else "Unknown driver"
        ),
        "distance_km": round(distance, 3),
        "fuel_litres": round(data.fuel_litres, 3),
        "fuel_price_per_litre": round(
            data.fuel_price_per_litre,
            2,
        ),
        "fuel_cost": calculate_fuel_cost(
            data.fuel_litres,
            data.fuel_price_per_litre,
        ),
        "currency": FUEL_COST_CURRENCY,
        "efficiency_km_per_l": efficiency,
        "expected_min_km_per_l": minimum,
        "expected_max_km_per_l": maximum,
        "is_unusual": unusual,
        "consumption_note": note,
        "notes": data.notes,
        "trip_completed_at": trip.completed_at,
    }


def summarize_fuel_logs(logs):
    total_distance = sum(log.distance_km for log in logs)
    total_litres = sum(log.fuel_litres for log in logs)

    return FuelLogSummary(
        log_count=len(logs),
        total_distance_km=round(total_distance, 3),
        total_fuel_litres=round(total_litres, 3),
        total_fuel_cost=round(
            sum(log.fuel_cost for log in logs),
            2,
        ),
        currency=FUEL_COST_CURRENCY,
        average_efficiency_km_per_l=calculate_efficiency(
            total_distance,
            total_litres,
        ),
        unusual_count=sum(
            1 for log in logs if log.is_unusual
        ),
    )


def as_utc(value):
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def fuel_log_to_response(log):
    return FuelLogResponse(
        id=str(log.id),
        trip_id=str(log.trip_id),
        vehicle_id=str(log.vehicle_id),
        driver_id=str(log.driver_id),
        recorded_by=str(log.recorded_by),
        vehicle_registration=log.vehicle_registration,
        vehicle_type=log.vehicle_type,
        driver_name=log.driver_name,
        distance_km=log.distance_km,
        fuel_litres=log.fuel_litres,
        fuel_price_per_litre=log.fuel_price_per_litre,
        fuel_cost=log.fuel_cost,
        currency=log.currency,
        efficiency_km_per_l=log.efficiency_km_per_l,
        expected_min_km_per_l=log.expected_min_km_per_l,
        expected_max_km_per_l=log.expected_max_km_per_l,
        is_unusual=log.is_unusual,
        consumption_note=log.consumption_note,
        notes=log.notes,
        trip_completed_at=as_utc(log.trip_completed_at),
        created_at=as_utc(log.created_at),
    )


def get_fuel_limits():
    return FuelLimitsResponse(
        currency=FUEL_COST_CURRENCY,
        limits=[
            EfficiencyLimitResponse(
                vehicle_type=name.title(),
                min_km_per_l=minimum,
                max_km_per_l=maximum,
            )
            for name, (minimum, maximum)
            in FUEL_EFFICIENCY_LIMITS_KM_PER_L.items()
        ],
    )


# Database helpers

async def driver_for_user(current_user):
    return await Driver.find_one({
        "user_id": current_user.id,
    })


async def get_trip_document(trip_id):
    if not ObjectId.is_valid(trip_id):
        raise FuelLogNotFoundError("Trip not found.")

    trip = await Trip.get(ObjectId(trip_id))

    if trip is None:
        raise FuelLogNotFoundError("Trip not found.")

    return trip


async def visibility_filter(current_user):
    """Drivers only see logs for their own trips."""

    if current_user.role != Role.DRIVER:
        return {}

    driver = await driver_for_user(current_user)

    if driver is None:
        return None

    return {"driver_id": driver.id}


async def check_trip_access(trip, current_user):
    if current_user.role != Role.DRIVER:
        return

    driver = await driver_for_user(current_user)

    if driver is None or driver.id != trip.driver_id:
        raise FuelLogForbiddenError(
            "This trip is not assigned to your "
            "Driver account."
        )


# Use cases

async def create_fuel_log(data: FuelLogCreate, current_user):
    trip = await get_trip_document(data.trip_id)

    await check_trip_access(trip, current_user)

    if trip.status != TripStatus.COMPLETED:
        raise FuelLogConflictError(
            "Fuel and mileage can be logged only "
            "for completed trips."
        )

    existing = await FuelLog.find_one({"trip_id": trip.id})

    if existing is not None:
        raise FuelLogConflictError(
            "A fuel log already exists for this trip."
        )

    vehicle = await Vehicle.get(trip.vehicle_id)

    if vehicle is None:
        raise FuelLogNotFoundError(
            "The trip's vehicle no longer exists."
        )

    driver = await Driver.get(trip.driver_id)

    values = build_fuel_log_values(
        trip,
        vehicle,
        driver,
        data,
        current_user.id,
    )

    log = FuelLog(**values)

    try:
        await log.insert()
    except DuplicateKeyError as exc:
        raise FuelLogConflictError(
            "A fuel log already exists for this trip."
        ) from exc

    # Keep the trip's actual distance in line with the log.
    if trip.actual_distance_km is None:
        trip.actual_distance_km = log.distance_km
        await trip.save()

    # F4 link: logged distance adds to the vehicle odometer
    # and can trigger a maintenance alert.
    await add_vehicle_distance(
        str(vehicle.id),
        AddMileageRequest(
            distance_km=log.distance_km,
            notes=f"F5 fuel log for trip {trip.id}",
        ),
        current_user.id,
    )

    return fuel_log_to_response(log)


async def list_fuel_logs(
    current_user,
    vehicle_id=None,
    unusual_only=False,
    page=1,
    page_size=10,
):
    base = await visibility_filter(current_user)

    if base is None:
        return FuelLogListResponse(
            items=[],
            total=0,
            page=page,
            page_size=page_size,
        )

    filters = dict(base)

    if vehicle_id:
        if not ObjectId.is_valid(vehicle_id):
            raise FuelLogNotFoundError("Vehicle not found.")

        filters["vehicle_id"] = ObjectId(vehicle_id)

    if unusual_only:
        filters["is_unusual"] = True

    query = FuelLog.find(filters)

    total = await query.count()

    logs = await (
        query.sort("-created_at")
        .skip((page - 1) * page_size)
        .limit(page_size)
        .to_list()
    )

    return FuelLogListResponse(
        items=[fuel_log_to_response(log) for log in logs],
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_fuel_log(log_id, current_user):
    if not ObjectId.is_valid(log_id):
        raise FuelLogNotFoundError("Fuel log not found.")

    log = await FuelLog.get(ObjectId(log_id))

    if log is None:
        raise FuelLogNotFoundError("Fuel log not found.")

    base = await visibility_filter(current_user)

    if base is None or (
        "driver_id" in base
        and base["driver_id"] != log.driver_id
    ):
        raise FuelLogForbiddenError(
            "This fuel log belongs to another driver."
        )

    return fuel_log_to_response(log)


async def get_fuel_summary(current_user, vehicle_id=None):
    base = await visibility_filter(current_user)

    if base is None:
        return summarize_fuel_logs([])

    filters = dict(base)

    if vehicle_id:
        if not ObjectId.is_valid(vehicle_id):
            raise FuelLogNotFoundError("Vehicle not found.")

        filters["vehicle_id"] = ObjectId(vehicle_id)

    logs = await FuelLog.find(filters).to_list()

    return summarize_fuel_logs(logs)


async def list_eligible_trips(current_user):
    """Completed trips that do not have a fuel log yet."""

    filters = {"status": TripStatus.COMPLETED.value}

    if current_user.role == Role.DRIVER:
        driver = await driver_for_user(current_user)

        if driver is None:
            return []

        filters["driver_id"] = driver.id

    trips = await (
        Trip.find(filters)
        .sort("-completed_at")
        .limit(100)
        .to_list()
    )

    if not trips:
        return []

    logged = await FuelLog.find({
        "trip_id": {"$in": [trip.id for trip in trips]},
    }).to_list()

    logged_ids = {log.trip_id for log in logged}

    results = []

    for trip in trips:
        if trip.id in logged_ids:
            continue

        vehicle = await Vehicle.get(trip.vehicle_id)
        driver = await Driver.get(trip.driver_id)

        results.append(
            EligibleTripResponse(
                trip_id=str(trip.id),
                vehicle_id=str(trip.vehicle_id),
                vehicle_registration=(
                    vehicle.registration_number
                    if vehicle else "Unknown vehicle"
                ),
                vehicle_type=(
                    vehicle.vehicle_type if vehicle else ""
                ),
                driver_name=(
                    driver.full_name
                    if driver else "Unknown driver"
                ),
                actual_distance_km=trip.actual_distance_km,
                estimated_distance_km=trip.estimated_distance_km,
                completed_at=as_utc(trip.completed_at),
            )
        )

    return results