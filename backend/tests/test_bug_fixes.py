import asyncio

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from bson import ObjectId

from app.database.connection import client
from app.models.shift import ShiftStatus
from app.models.trip import TripStatus

from app.schemas.shift_roster_schemas import ShiftUpdate

from app.services.shift_roster_service import (
    ShiftConflictError,
    update_shift,
)


SERVICE = "app.services.shift_roster_service"


def make_shift():
    return SimpleNamespace(
        id=ObjectId(),
        driver_id=ObjectId(),
        vehicle_id=ObjectId(),
        status=ShiftStatus.SCHEDULED,
        updated_at=None,
        save=AsyncMock(),
    )


def run_update(shift, changes, active_trip):
    """Returns the Trip query used by the check."""

    find_trip = AsyncMock(return_value=active_trip)

    async def run():
        with (
            patch(
                f"{SERVICE}.get_shift_document",
                AsyncMock(return_value=shift),
            ),
            patch(
                f"{SERVICE}.Trip",
                SimpleNamespace(find_one=find_trip),
            ),
            patch(
                f"{SERVICE}.shift_to_response",
                AsyncMock(),
            ),
        ):
            await update_shift(
                str(shift.id),
                ShiftUpdate(**changes),
            )

    asyncio.run(run())

    return find_trip.await_args.args[0]


def test_database_dates_have_a_timezone():
    assert client.codec_options.tz_aware is True


@pytest.mark.parametrize("changes", [
    {"status": "cancelled"},
    {"status": "completed"},
    {"driver_id": "507f1f77bcf86cd799439011"},
])
def test_shift_with_active_trip_is_locked(changes):
    shift = make_shift()

    with pytest.raises(
        ShiftConflictError,
        match="trip on the road",
    ):
        run_update(shift, changes, SimpleNamespace())

    assert shift.status == ShiftStatus.SCHEDULED
    shift.save.assert_not_awaited()


@pytest.mark.parametrize("new_status", [
    ShiftStatus.CANCELLED,
    ShiftStatus.COMPLETED,
])
def test_shift_without_active_trip_can_change(new_status):
    shift = make_shift()

    query = run_update(
        shift,
        {"status": new_status.value},
        None,
    )

    assert query == {
        "shift_id": shift.id,
        "status": TripStatus.DISPATCHED.value,
    }

    assert shift.status == new_status
    shift.save.assert_awaited_once()