from datetime import date

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Response,
)

from app.core.access_control import require_roles
from app.models.user import Role

from app.schemas.reports_and_export_schemas import (
    DelayReportResponse,
    FuelCostReportResponse,
)

from app.services.reports_and_export_service import (
    ReportValidationError,
    export_delay_report,
    export_fuel_cost_report,
    get_delay_report,
    get_fuel_cost_report,
)


# SRS F20 controller: ReportRouter.
# Authorized staff = the SRS actors Admin and Dispatcher.
router = APIRouter(
    prefix="/reports",
    tags=["Reports and Export"],
    dependencies=[
        Depends(require_roles(Role.ADMIN, Role.DISPATCHER)),
    ],
)


async def run_report(build_report, date_from, date_to):
    try:
        return await build_report(date_from, date_to)

    except ReportValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc


def csv_response(file_name, content):
    return Response(
        content=content,
        media_type="text/csv",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{file_name}"'
            ),
            # Reports are private: never keep a copy.
            "Cache-Control": "no-store",
        },
    )


@router.get(
    "/delays",
    response_model=DelayReportResponse,
)
async def delay_report_endpoint(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
):
    return await run_report(
        get_delay_report,
        date_from,
        date_to,
    )


@router.get("/delays/csv")
async def delay_report_csv_endpoint(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
):
    file_name, content = await run_report(
        export_delay_report,
        date_from,
        date_to,
    )

    return csv_response(file_name, content)


@router.get(
    "/fuel-costs",
    response_model=FuelCostReportResponse,
)
async def fuel_cost_report_endpoint(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
):
    return await run_report(
        get_fuel_cost_report,
        date_from,
        date_to,
    )


@router.get("/fuel-costs/csv")
async def fuel_cost_report_csv_endpoint(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
):
    file_name, content = await run_report(
        export_fuel_cost_report,
        date_from,
        date_to,
    )

    return csv_response(file_name, content)