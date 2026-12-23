"""Add the FleetPulse demonstration vehicles to MongoDB Atlas.

Run from backend/:
    .\\.venv\\Scripts\\python.exe -m scripts.seed_vehicles

Safe to run more than once. Missing vehicles are created.
Existing demo vehicles only receive a volume capacity or
fuel type if they have none. Nothing else is changed.
"""

import asyncio

from datetime import datetime, timezone

from app.database.connection import (
    connect_to_database,
    close_database_connection,
)
from app.models.vehicle import Vehicle


DEMO_VEHICLES = (
    {
        "registration_number": "FP-DEMO-001",
        "vehicle_type": "Truck",
        "capacity_kg": 3500,
        "volume_capacity_m3": 18,
        "fuel_type": "Diesel",
        "status": "available",
    },
    {
        "registration_number": "FP-DEMO-002",
        "vehicle_type": "Van",
        "capacity_kg": 1000,
        "volume_capacity_m3": 6,
        "fuel_type": "Diesel",
        "status": "available",
    },
    {
        "registration_number": "FP-DEMO-003",
        "vehicle_type": "Truck",
        "capacity_kg": 5000,
        "volume_capacity_m3": 28,
        "fuel_type": "Diesel",
        "status": "maintenance",
    },
    {
        "registration_number": "FP-DEMO-004",
        "vehicle_type": "Mini Van",
        "capacity_kg": 700,
        "volume_capacity_m3": 3.5,
        "fuel_type": "Petrol",
        "status": "available",
    },
)

# Vehicles created by the first version of this script
# do not have these two values.
FILLABLE_FIELDS = ("volume_capacity_m3", "fuel_type")


def missing_details(vehicle, data):
    """Return only the values that the vehicle lacks."""

    return {
        field: data[field]
        for field in FILLABLE_FIELDS
        if getattr(vehicle, field) is None
    }


async def seed_vehicles():
    await connect_to_database()

    try:
        for data in DEMO_VEHICLES:
            registration = data["registration_number"]

            vehicle = await Vehicle.find_one(
                Vehicle.registration_number == registration
            )

            if vehicle is None:
                await Vehicle(**data).insert()
                print("Created:", registration)
                continue

            changes = missing_details(vehicle, data)

            if not changes:
                print("Already complete:", registration)
                continue

            await vehicle.set({
                **changes,
                "updated_at": datetime.now(timezone.utc),
            })

            print("Updated:", registration)

        print("Demo-vehicle seeding finished.")

    finally:
        await close_database_connection()


if __name__ == "__main__":
    asyncio.run(seed_vehicles())