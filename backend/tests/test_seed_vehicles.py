from types import SimpleNamespace

import pytest

from app.schemas.fleet_management_schemas import VehicleCreate

from scripts.seed_orders import SAMPLE_ORDERS
from scripts.seed_vehicles import (
    DEMO_VEHICLES,
    missing_details,
)


DEMO_VEHICLE = DEMO_VEHICLES[0]


@pytest.mark.parametrize("data", DEMO_VEHICLES)
def test_demo_vehicle_passes_the_fleet_form_rules(data):
    vehicle = VehicleCreate(**data)

    assert vehicle.volume_capacity_m3 > 0
    assert vehicle.fuel_type


@pytest.mark.parametrize("data", DEMO_VEHICLES)
def test_demo_vehicle_can_carry_all_demo_orders(data):
    weight = sum(o["weight_kg"] for o in SAMPLE_ORDERS)
    volume = sum(o["volume_m3"] for o in SAMPLE_ORDERS)

    assert weight <= data["capacity_kg"]
    assert volume <= data["volume_capacity_m3"]


def test_old_demo_vehicle_gets_both_values():
    vehicle = SimpleNamespace(
        volume_capacity_m3=None,
        fuel_type=None,
    )

    assert missing_details(vehicle, DEMO_VEHICLE) == {
        "volume_capacity_m3": 18,
        "fuel_type": "Diesel",
    }


def test_values_you_entered_are_never_replaced():
    vehicle = SimpleNamespace(
        volume_capacity_m3=9.5,
        fuel_type=None,
    )

    assert missing_details(vehicle, DEMO_VEHICLE) == {
        "fuel_type": "Diesel",
    }


def test_complete_vehicle_needs_no_change():
    vehicle = SimpleNamespace(
        volume_capacity_m3=9.5,
        fuel_type="Electric",
    )

    assert missing_details(vehicle, DEMO_VEHICLE) == {}