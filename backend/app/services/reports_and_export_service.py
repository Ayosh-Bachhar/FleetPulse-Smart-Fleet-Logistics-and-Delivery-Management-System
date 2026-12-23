import asyncio
import csv
from datetime import datetime, time, timedelta, timezone
from io import StringIO

from app.models.driver import Driver
from app.models.fuel_log import FuelLog
from app.models.position_update import PositionUpdate
from app.models.trip import Trip, TripStatus
from app.models.vehicle import Vehicle

from app.schemas.reports_and_export_schemas import (
    DelayReportResponse,
    DelayReportRow,
    FuelCostReportResponse,
    FuelCostReportRow,
    ReportPeriod,
)

from app.services.eta_prediction_service import (
    ETA_DELAY_THRESHOLD_MINUTES,
)
from app.services.fuel_and_mileage_log_service import (
    summarize_fuel_logs,
)
from app.services.role_dashboards_service import (
    BD_TIMEZONE,
    as_utc,
    build_performance,
    now_utc,
)


# Used when no dates are sent: the last 30 days.
DEFAULT_REPORT_DAYS = 30

# The longest period of one report (one leap year).
MAX_REPORT_DAYS = 366

RESULT_LABELS = {
    "on_time": "On time",
    "delayed": "Delayed",
    "not_measured": "Not measured",
}


class ReportValidationError(Exception):
    pass


# ---------------------------------------------------
# Report period
# ---------------------------------------------------

def check_year(day):
    if not 2000 <= day.year <= 2100:
        raise ReportValidationError(
            "Choose dates between 2000 and 2100."
        )


def build_period(date_from=None, date_to=None):
    """Fill in missing dates and check the period."""

    if date_to is None:
        date_to = now_utc().astimezone(BD_TIMEZONE).date()

    check_year(date_to)

    if date_from is None:
        date_from = date_to - timedelta(
            days=DEFAULT_REPORT_DAYS - 1
        )

    check_year(date_from)

    if date_from > date_to:
        raise ReportValidationError(
            "The start date must not be after the end date."
        )

    if (date_to - date_from).days >= MAX_REPORT_DAYS:
        raise ReportValidationError(
            f"Choose a period of at most "
            f"{MAX_REPORT_DAYS} days."
        )

    return ReportPeriod(
        date_from=date_from,
        date_to=date_to,
    )


def day_start(day):
    """Bangladesh midnight, as a UTC datetime."""

    return datetime.combine(
        day,
        time.min,
        tzinfo=BD_TIMEZONE,
    ).astimezone(timezone.utc)


def period_filter(period):
    """From the first day up to the end of the last day."""

    return {
        "$gte": day_start(period.date_from),
        "$lt": day_start(
            period.date_to + timedelta(days=1)
        ),
    }


def completed_trips_filter(period):
    return {
        "status": TripStatus.COMPLETED.value,
        "completed_at": period_filter(period),
    }


# ---------------------------------------------------
# Delivery delay report
# ---------------------------------------------------

def delay_result(trip):
    # Same rule as the F19 dashboards: only a vehicle
    # that reached the last stop has a final delay.
    if trip.eta_status != "arrived":
        return "not_measured"

    return "delayed" if trip.is_delayed else "on_time"


def trip_to_delay_row(trip, vehicle, driver, position):
    result = delay_result(trip)
    measured = result != "not_measured"

    return DelayReportRow(
        trip_id=str(trip.id),
        completed_at=as_utc(trip.completed_at),
        vehicle_registration=(
            vehicle.registration_number
            if vehicle is not None
            else "Unknown vehicle"
        ),
        driver_name=(
            driver.full_name
            if driver is not None
            else "Unknown driver"
        ),
        order_count=len(trip.order_ids),
        planned_arrival_at=as_utc(trip.planned_arrival_at),
        arrived_at=(
            as_utc(trip.arrived_at) if measured else None
        ),
        delay_minutes=(
            trip.eta_delay_minutes if measured else None
        ),
        result=result,
        gps_distance_km=(
            round(position.progress_m / 1000, 2)
            if position is not None
            else None
        ),
    )


async def find_by_ids(model, field, ids):
    """Load many documents with one query, keyed by field."""

    if not ids:
        return {}

    documents = await model.find({
        "_id" if field == "id" else field: {
            "$in": list(ids),
        },
    }).to_list()

    return {
        getattr(document, field): document
        for document in documents
    }


async def get_delay_report(date_from=None, date_to=None):
    period = build_period(date_from, date_to)

    trips = await (
        Trip.find(completed_trips_filter(period))
        .sort("-completed_at")
        .to_list()
    )

    vehicles, drivers, positions = await asyncio.gather(
        find_by_ids(
            Vehicle,
            "id",
            {trip.vehicle_id for trip in trips},
        ),
        find_by_ids(
            Driver,
            "id",
            {trip.driver_id for trip in trips},
        ),
        find_by_ids(
            PositionUpdate,
            "trip_id",
            {trip.id for trip in trips},
        ),
    )

    rows = [
        trip_to_delay_row(
            trip,
            vehicles.get(trip.vehicle_id),
            drivers.get(trip.driver_id),
            positions.get(trip.id),
        )
        for trip in trips
    ]

    delayed = [
        row for row in rows if row.result == "delayed"
    ]

    # Only the trips that were actually late.
    delays = [
        row.delay_minutes
        for row in delayed
        if row.delay_minutes is not None
    ]

    return DelayReportResponse(
        period=period,
        delay_limit_minutes=ETA_DELAY_THRESHOLD_MINUTES,
        performance=build_performance(
            completed=len(rows),
            measured=sum(
                row.result != "not_measured" for row in rows
            ),
            delayed=len(delayed),
        ),
        average_delay_minutes=(
            round(sum(delays) / len(delays), 1)
            if delays
            else None
        ),
        longest_delay_minutes=max(delays, default=None),
        rows=rows,
    )


# ---------------------------------------------------
# Fuel cost report
# ---------------------------------------------------

def fuel_log_to_row(log):
    # F5 saved the vehicle and driver names on the log,
    # so old reports do not change after an edit.
    return FuelCostReportRow(
        trip_id=str(log.trip_id),
        completed_at=as_utc(log.trip_completed_at),
        vehicle_registration=log.vehicle_registration,
        vehicle_type=log.vehicle_type,
        driver_name=log.driver_name,
        distance_km=log.distance_km,
        fuel_litres=log.fuel_litres,
        fuel_price_per_litre=log.fuel_price_per_litre,
        fuel_cost=log.fuel_cost,
        currency=log.currency,
        efficiency_km_per_l=log.efficiency_km_per_l,
        is_unusual=log.is_unusual,
    )


async def get_fuel_cost_report(date_from=None, date_to=None):
    period = build_period(date_from, date_to)

    logs, completed_trips = await asyncio.gather(
        FuelLog.find({
            "trip_completed_at": period_filter(period),
        })
        .sort("-trip_completed_at")
        .to_list(),
        Trip.find(completed_trips_filter(period)).count(),
    )

    return FuelCostReportResponse(
        period=period,
        summary=summarize_fuel_logs(logs),
        # F5 allows one fuel log per completed trip.
        trips_without_fuel_log=max(
            0,
            completed_trips - len(logs),
        ),
        rows=[fuel_log_to_row(log) for log in logs],
    )


# ---------------------------------------------------
# CSV export
# ---------------------------------------------------

def csv_time(value):
    if value is None:
        return ""

    return (
        value.astimezone(BD_TIMEZONE)
        .strftime("%Y-%m-%d %H:%M")
    )


def csv_text(value):
    """
    Excel runs a cell that starts with one of these
    characters as a formula. A leading ' keeps it text.
    """
    if value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{value}"

    return value


# Column title -> value of one report row.
DELAY_CSV_COLUMNS = {
    "Trip ID": lambda row: row.trip_id,
    "Completed at (Bangladesh time)": (
        lambda row: csv_time(row.completed_at)
    ),
    "Vehicle": lambda row: csv_text(row.vehicle_registration),
    "Driver": lambda row: csv_text(row.driver_name),
    "Orders": lambda row: row.order_count,
    "Planned arrival (Bangladesh time)": (
        lambda row: csv_time(row.planned_arrival_at)
    ),
    "Actual arrival (Bangladesh time)": (
        lambda row: csv_time(row.arrived_at)
    ),
    "Delay (minutes)": lambda row: row.delay_minutes,
    "Result": lambda row: RESULT_LABELS[row.result],
    "GPS distance (km)": lambda row: row.gps_distance_km,
}

FUEL_COST_CSV_COLUMNS = {
    "Trip ID": lambda row: row.trip_id,
    "Completed at (Bangladesh time)": (
        lambda row: csv_time(row.completed_at)
    ),
    "Vehicle": lambda row: csv_text(row.vehicle_registration),
    "Vehicle type": lambda row: csv_text(row.vehicle_type),
    "Driver": lambda row: csv_text(row.driver_name),
    "Distance (km)": lambda row: row.distance_km,
    "Fuel (litres)": lambda row: row.fuel_litres,
    "Price per litre": lambda row: row.fuel_price_per_litre,
    "Fuel cost": lambda row: row.fuel_cost,
    "Currency": lambda row: row.currency,
    "Efficiency (km/L)": lambda row: row.efficiency_km_per_l,
    "Unusual consumption": (
        lambda row: "Yes" if row.is_unusual else "No"
    ),
}


def build_csv(columns, rows):
    output = StringIO(newline="")
    writer = csv.writer(output)

    writer.writerow(columns)

    for row in rows:
        writer.writerow([
            get_value(row)
            for get_value in columns.values()
        ])

    # "utf-8-sig" makes Excel show Bangla names correctly.
    return output.getvalue().encode("utf-8-sig")


def csv_file_name(report_name, period):
    return (
        f"fleetpulse-{report_name}-"
        f"{period.date_from}-to-{period.date_to}.csv"
    )


async def export_delay_report(date_from=None, date_to=None):
    """Returns (file name, CSV bytes)."""

    report = await get_delay_report(date_from, date_to)

    return (
        csv_file_name("delays", report.period),
        build_csv(DELAY_CSV_COLUMNS, report.rows),
    )


async def export_fuel_cost_report(
    date_from=None,
    date_to=None,
):
    """Returns (file name, CSV bytes)."""

    report = await get_fuel_cost_report(date_from, date_to)

    return (
        csv_file_name("fuel-costs", report.period),
        build_csv(FUEL_COST_CSV_COLUMNS, report.rows),
    )