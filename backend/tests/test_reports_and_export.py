import asyncio
import csv
from contextlib import ExitStack, contextmanager
from datetime import date, datetime, timedelta, timezone
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.access_control import get_current_user
from app.controllers.reports_and_export_controller import router

from app.models.trip import TripStatus
from app.models.user import Role

from app.services import reports_and_export_service as service


# 12:00 UTC = 18:00 in Bangladesh, on 10 January.
NOW = datetime(2030, 1, 10, 12, 0, tzinfo=timezone.utc)

DAY_FROM = date(2030, 1, 1)
DAY_TO = date(2030, 1, 10)

URL = "/api/v1/reports"
PERIOD_QUERY = "?date_from=2030-01-01&date_to=2030-01-10"

ALL_URLS = [
    f"{URL}/delays",
    f"{URL}/delays/csv",
    f"{URL}/fuel-costs",
    f"{URL}/fuel-costs/csv",
]


# ---------------------------------------------------
# A small in-memory database
#
# It applies the real filters of the service, so the
# tests prove which records reach a report.
# ---------------------------------------------------

def value_matches(value, condition):
    if not isinstance(condition, dict):
        return value == condition

    checks = {
        "$in": lambda: value in condition["$in"],
        "$gte": lambda: (
            value is not None
            and value >= condition["$gte"]
        ),
        "$lt": lambda: (
            value is not None
            and value < condition["$lt"]
        ),
    }

    return all(checks[name]() for name in condition)


def matches(document, filters):
    return all(
        value_matches(
            getattr(document, "id" if field == "_id" else field),
            condition,
        )
        for field, condition in filters.items()
    )


class FakeQuery:
    def __init__(self, documents):
        self.documents = documents

    def sort(self, field):
        self.documents = sorted(
            self.documents,
            key=lambda item: getattr(item, field.lstrip("-")),
            reverse=field.startswith("-"),
        )

        return self

    async def count(self):
        return len(self.documents)

    async def to_list(self):
        return list(self.documents)


class FakeModel:
    def __init__(self, documents):
        self.documents = documents

    def find(self, filters):
        return FakeQuery([
            document
            for document in self.documents
            if matches(document, filters)
        ])


# ---------------------------------------------------
# Sample records
# ---------------------------------------------------

VAN = SimpleNamespace(
    id=ObjectId(),
    registration_number="DHA-11-2233",
)

DRIVER = SimpleNamespace(
    id=ObjectId(),
    full_name="Rahim Uddin",
)


def make_trip(**changes):
    values = dict(
        id=ObjectId(),
        vehicle_id=VAN.id,
        driver_id=DRIVER.id,
        order_ids=[ObjectId(), ObjectId()],
        status=TripStatus.COMPLETED,
        completed_at=NOW - timedelta(days=1),
        eta_status="arrived",
        planned_arrival_at=NOW - timedelta(days=1, hours=2),
        arrived_at=NOW - timedelta(days=1, hours=2),
        eta_delay_minutes=0.0,
        is_delayed=False,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def make_fuel_log(trip, **changes):
    values = dict(
        id=ObjectId(),
        trip_id=trip.id,
        trip_completed_at=trip.completed_at,
        vehicle_registration="DHA-11-2233",
        vehicle_type="Van",
        driver_name="Rahim Uddin",
        distance_km=100.0,
        fuel_litres=10.0,
        fuel_price_per_litre=120.0,
        fuel_cost=1200.0,
        currency="BDT",
        efficiency_km_per_l=10.0,
        is_unusual=False,
    )
    values.update(changes)

    return SimpleNamespace(**values)


def make_position(trip, progress_m):
    return SimpleNamespace(
        id=ObjectId(),
        trip_id=trip.id,
        progress_m=progress_m,
    )


def make_world():
    on_time = make_trip(
        completed_at=NOW - timedelta(days=1),
        eta_delay_minutes=-4.0,
    )
    late = make_trip(
        completed_at=NOW - timedelta(days=2),
        eta_delay_minutes=25.0,
        is_delayed=True,
    )
    very_late = make_trip(
        completed_at=NOW - timedelta(days=3),
        eta_delay_minutes=60.5,
        is_delayed=True,
    )
    # Completed before the simulation reached the end.
    unmeasured = make_trip(
        completed_at=NOW - timedelta(days=4),
        eta_status="en_route",
        arrived_at=None,
        eta_delay_minutes=99.0,
        is_delayed=True,
    )
    old = make_trip(
        completed_at=NOW - timedelta(days=60),
        eta_delay_minutes=500.0,
        is_delayed=True,
    )
    active = make_trip(
        status=TripStatus.DISPATCHED,
        completed_at=None,
        is_delayed=True,
    )
    cancelled = make_trip(
        status=TripStatus.CANCELLED,
        completed_at=None,
    )

    return SimpleNamespace(
        on_time=on_time,
        late=late,
        very_late=very_late,
        unmeasured=unmeasured,
        old=old,
        trips=[
            old,
            unmeasured,
            on_time,
            active,
            very_late,
            cancelled,
            late,
        ],
        fuel_logs=[
            make_fuel_log(
                old,
                fuel_cost=99999.0,
            ),
            make_fuel_log(on_time),
            make_fuel_log(
                late,
                distance_km=50.0,
                fuel_litres=12.5,
                fuel_cost=1500.25,
                efficiency_km_per_l=4.0,
                is_unusual=True,
            ),
        ],
        positions=[
            make_position(on_time, 12345.0),
            make_position(unmeasured, 4000.0),
        ],
    )


@contextmanager
def database(world):
    models = {
        "Trip": world.trips,
        "FuelLog": world.fuel_logs,
        "PositionUpdate": world.positions,
        "Vehicle": [VAN],
        "Driver": [DRIVER],
    }

    with ExitStack() as stack:
        for name, documents in models.items():
            stack.enter_context(
                patch.object(
                    service,
                    name,
                    FakeModel(documents),
                )
            )

        stack.enter_context(
            patch.object(service, "now_utc", lambda: NOW)
        )

        yield


def run(world, use_case, date_from=DAY_FROM, date_to=DAY_TO):
    with database(world):
        return asyncio.run(use_case(date_from, date_to))


def read_csv(content):
    text = content.decode("utf-8-sig")

    return list(csv.DictReader(StringIO(text, newline="")))


# ---------------------------------------------------
# Report period
# ---------------------------------------------------

def test_default_period_is_the_last_30_days():
    with patch.object(service, "now_utc", lambda: NOW):
        period = service.build_period()

    assert period.date_to == date(2030, 1, 10)
    assert period.date_from == date(2029, 12, 12)


def test_default_period_uses_the_bangladesh_day():
    # 20:00 UTC is already the next day in Bangladesh.
    late_evening = datetime(
        2030, 1, 10, 20, 0, tzinfo=timezone.utc
    )

    with patch.object(service, "now_utc", lambda: late_evening):
        period = service.build_period()

    assert period.date_to == date(2030, 1, 11)


def test_only_end_date_gives_30_days_before_it():
    period = service.build_period(date_to=date(2030, 1, 30))

    assert period.date_from == date(2030, 1, 1)


def test_one_day_is_a_valid_period():
    period = service.build_period(DAY_TO, DAY_TO)

    assert period.date_from == period.date_to


def test_longest_valid_period():
    start = date(2028, 1, 1)

    assert service.build_period(
        start,
        start + timedelta(days=365),
    )

    with pytest.raises(service.ReportValidationError):
        service.build_period(
            start,
            start + timedelta(days=366),
        )


@pytest.mark.parametrize(
    ("date_from", "date_to"),
    [
        (date(2030, 1, 10), date(2030, 1, 9)),
        (date(1999, 12, 31), date(2000, 1, 1)),
        (None, date(1, 1, 1)),
        (date(9999, 12, 31), date(9999, 12, 31)),
    ],
)
def test_invalid_periods(date_from, date_to):
    with pytest.raises(service.ReportValidationError):
        service.build_period(date_from, date_to)


def test_period_filter_covers_whole_bangladesh_days():
    period = service.build_period(DAY_FROM, DAY_TO)

    assert service.period_filter(period) == {
        "$gte": datetime(
            2029, 12, 31, 18, 0, tzinfo=timezone.utc
        ),
        "$lt": datetime(
            2030, 1, 10, 18, 0, tzinfo=timezone.utc
        ),
    }


@pytest.mark.parametrize(
    ("completed_at", "included"),
    [
        (datetime(2029, 12, 31, 17, 59, 59), False),
        (datetime(2029, 12, 31, 18, 0), True),
        (datetime(2030, 1, 10, 17, 59, 59), True),
        (datetime(2030, 1, 10, 18, 0), False),
    ],
)
def test_first_and_last_day_are_included(
    completed_at,
    included,
):
    world = make_world()
    world.trips = [
        make_trip(
            completed_at=completed_at.replace(
                tzinfo=timezone.utc
            )
        )
    ]

    report = run(world, service.get_delay_report)

    assert len(report.rows) == int(included)


# ---------------------------------------------------
# Delay report
# ---------------------------------------------------

def test_delay_report_has_only_completed_trips_of_the_period():
    world = make_world()

    report = run(world, service.get_delay_report)

    # Newest first. No old, active or cancelled trip.
    assert [row.trip_id for row in report.rows] == [
        str(world.on_time.id),
        str(world.late.id),
        str(world.very_late.id),
        str(world.unmeasured.id),
    ]


def test_delay_report_results():
    report = run(make_world(), service.get_delay_report)

    assert [row.result for row in report.rows] == [
        "on_time",
        "delayed",
        "delayed",
        "not_measured",
    ]


def test_delay_report_summary():
    report = run(make_world(), service.get_delay_report)

    assert report.performance.completed_trips == 4
    assert report.performance.measured_trips == 3
    assert report.performance.on_time_trips == 1
    assert report.performance.delayed_trips == 2
    assert report.performance.on_time_percent == 33.3

    # (25 + 60.5) / 2, without the early trip.
    assert report.average_delay_minutes == 42.8
    assert report.longest_delay_minutes == 60.5
    assert report.delay_limit_minutes == 10


def test_unmeasured_trip_shows_no_delay():
    report = run(make_world(), service.get_delay_report)
    row = report.rows[-1]

    assert row.delay_minutes is None
    assert row.arrived_at is None

    # The last GPS position shows how far it got.
    assert row.gps_distance_km == 4.0


def test_delay_row_details():
    row = run(make_world(), service.get_delay_report).rows[0]

    assert row.vehicle_registration == "DHA-11-2233"
    assert row.driver_name == "Rahim Uddin"
    assert row.order_count == 2
    assert row.delay_minutes == -4.0
    assert row.gps_distance_km == 12.35


def test_deleted_vehicle_and_driver_do_not_break_the_report():
    world = make_world()
    world.trips = [
        make_trip(
            vehicle_id=ObjectId(),
            driver_id=ObjectId(),
        )
    ]

    row = run(world, service.get_delay_report).rows[0]

    assert row.vehicle_registration == "Unknown vehicle"
    assert row.driver_name == "Unknown driver"
    assert row.gps_distance_km is None


def test_times_from_mongodb_get_a_timezone():
    world = make_world()
    world.trips = [
        make_trip(
            arrived_at=datetime(2030, 1, 9, 10, 0),
        )
    ]

    row = run(world, service.get_delay_report).rows[0]

    assert row.arrived_at.tzinfo is not None


def test_empty_delay_report():
    world = make_world()
    world.trips = []

    report = run(world, service.get_delay_report)

    assert report.rows == []
    assert report.performance.on_time_percent is None
    assert report.average_delay_minutes is None
    assert report.longest_delay_minutes is None


# ---------------------------------------------------
# Fuel cost report
# ---------------------------------------------------

def test_fuel_cost_report_has_only_logs_of_the_period():
    world = make_world()

    report = run(world, service.get_fuel_cost_report)

    assert [row.trip_id for row in report.rows] == [
        str(world.on_time.id),
        str(world.late.id),
    ]


def test_fuel_cost_report_summary():
    report = run(make_world(), service.get_fuel_cost_report)

    assert report.summary.log_count == 2
    assert report.summary.total_fuel_cost == 2700.25
    assert report.summary.total_distance_km == 150.0
    assert report.summary.total_fuel_litres == 22.5
    assert report.summary.average_efficiency_km_per_l == 6.67
    assert report.summary.unusual_count == 1
    assert report.summary.currency == "BDT"


def test_fuel_cost_report_counts_missing_logs():
    report = run(make_world(), service.get_fuel_cost_report)

    # 4 completed trips in the period, 2 have a log.
    assert report.trips_without_fuel_log == 2


def test_empty_fuel_cost_report():
    world = make_world()
    world.trips = []
    world.fuel_logs = []

    report = run(world, service.get_fuel_cost_report)

    assert report.rows == []
    assert report.summary.total_fuel_cost == 0
    assert report.trips_without_fuel_log == 0


# ---------------------------------------------------
# CSV export
# ---------------------------------------------------

def test_delay_csv_has_the_same_data_as_the_report():
    world = make_world()

    report = run(world, service.get_delay_report)
    file_name, content = run(
        world,
        service.export_delay_report,
    )
    lines = read_csv(content)

    assert file_name == (
        "fleetpulse-delays-2030-01-01-to-2030-01-10.csv"
    )
    assert [line["Trip ID"] for line in lines] == [
        row.trip_id for row in report.rows
    ]
    assert [line["Delay (minutes)"] for line in lines] == [
        "-4.0",
        "25.0",
        "60.5",
        "",
    ]
    assert [line["Result"] for line in lines] == [
        "On time",
        "Delayed",
        "Delayed",
        "Not measured",
    ]


def test_csv_times_are_bangladesh_times():
    _, content = run(
        make_world(),
        service.export_delay_report,
    )
    line = read_csv(content)[0]

    # 12:00 UTC on 9 January.
    assert line["Completed at (Bangladesh time)"] == (
        "2030-01-09 18:00"
    )


def test_fuel_cost_csv_has_the_same_data_as_the_report():
    world = make_world()

    report = run(world, service.get_fuel_cost_report)
    file_name, content = run(
        world,
        service.export_fuel_cost_report,
    )
    lines = read_csv(content)

    assert file_name == (
        "fleetpulse-fuel-costs-2030-01-01-to-2030-01-10.csv"
    )
    assert len(lines) == len(report.rows)
    assert sum(
        float(line["Fuel cost"]) for line in lines
    ) == report.summary.total_fuel_cost
    assert [
        line["Unusual consumption"] for line in lines
    ] == ["No", "Yes"]


def test_empty_csv_still_has_the_header():
    world = make_world()
    world.trips = []

    _, content = run(world, service.export_delay_report)
    text = content.decode("utf-8-sig")

    assert text.startswith("Trip ID,Completed at")
    assert text.count("\r\n") == 1


def test_csv_starts_with_the_excel_utf8_mark():
    _, content = run(
        make_world(),
        service.export_delay_report,
    )

    assert content.startswith(b"\xef\xbb\xbf")


def test_csv_keeps_commas_quotes_and_bangla_text():
    world = make_world()
    name = 'রহিম "Boss", Uddin'
    world.fuel_logs = [
        make_fuel_log(world.on_time, driver_name=name)
    ]

    _, content = run(world, service.export_fuel_cost_report)

    assert read_csv(content)[0]["Driver"] == name


@pytest.mark.parametrize(
    "value",
    ["=1+1", "+880", "-2", "@SUM(A1)", "\t=1", "\r=1"],
)
def test_csv_text_is_never_an_excel_formula(value):
    assert service.csv_text(value) == f"'{value}"


def test_csv_text_keeps_normal_text():
    assert service.csv_text("DHA-11-2233") == "DHA-11-2233"


# ---------------------------------------------------
# API (ReportRouter)
# ---------------------------------------------------

def make_app(role=None):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    if role is not None:
        app.dependency_overrides[
            get_current_user
        ] = lambda: SimpleNamespace(id=ObjectId(), role=role)

    return app


def call_api(url, role=None):
    async def send():
        async with AsyncClient(
            transport=ASGITransport(app=make_app(role)),
            base_url="http://test",
        ) as http:
            return await http.get(url)

    with database(make_world()):
        return asyncio.run(send())


@pytest.mark.parametrize("url", ALL_URLS)
def test_api_requires_login(url):
    assert call_api(url).status_code == 401


@pytest.mark.parametrize("url", ALL_URLS)
@pytest.mark.parametrize("role", [Role.DRIVER, Role.CUSTOMER])
def test_api_refuses_other_roles(url, role):
    assert call_api(url, role).status_code == 403


@pytest.mark.parametrize("url", ALL_URLS)
@pytest.mark.parametrize("role", [Role.ADMIN, Role.DISPATCHER])
def test_api_allows_authorized_staff(url, role):
    response = call_api(url + PERIOD_QUERY, role)

    assert response.status_code == 200


def test_api_returns_the_report():
    data = call_api(
        f"{URL}/delays{PERIOD_QUERY}",
        Role.ADMIN,
    ).json()

    assert data["period"] == {
        "date_from": "2030-01-01",
        "date_to": "2030-01-10",
    }
    assert len(data["rows"]) == 4


def test_api_sends_the_csv_as_a_download():
    response = call_api(
        f"{URL}/fuel-costs/csv{PERIOD_QUERY}",
        Role.DISPATCHER,
    )

    assert response.headers["content-type"] == (
        "text/csv; charset=utf-8"
    )
    assert response.headers["content-disposition"] == (
        'attachment; filename="fleetpulse-fuel-costs-'
        '2030-01-01-to-2030-01-10.csv"'
    )
    assert response.headers["cache-control"] == "no-store"
    assert len(read_csv(response.content)) == 2


@pytest.mark.parametrize("url", ALL_URLS)
def test_api_explains_an_invalid_period(url):
    response = call_api(
        f"{url}?date_from=2030-01-10&date_to=2030-01-01",
        Role.ADMIN,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "The start date must not be after the end date."
    )


def test_api_refuses_text_that_is_not_a_date():
    response = call_api(
        f"{URL}/delays?date_from=yesterday",
        Role.ADMIN,
    )

    assert response.status_code == 422