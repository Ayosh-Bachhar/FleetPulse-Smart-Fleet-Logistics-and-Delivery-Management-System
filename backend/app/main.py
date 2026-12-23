import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Authentication Controllers
from app.controllers.accounts.register_controller import (
    router as register_router,
)
from app.controllers.accounts.login_controller import (
    router as login_router,
)
from app.controllers.accounts.logout_controller import (
    router as logout_router,
)
from app.controllers.accounts.password_reset_controller import (
    router as password_reset_router,
)

# F1 - Fleet Management
from app.controllers.fleet_management_controller import (
    router as fleet_management_router,
)

# F2 - Driver Management
from app.controllers.driver_management_controller import (
    router as driver_management_router,
)

# F3 - Shift Roster
from app.controllers.shift_roster_controller import (
    router as shift_roster_router,
)

# F4 - Maintenance Alerts
from app.controllers.maintenance_alerts_controller import (
    router as maintenance_alerts_router,
)

# F11 - Dispatch Planning
from app.controllers.dispatch_planning_controller import (
    router as dispatch_planning_router,
)

# F12 - Route Distance and Time
from app.controllers.route_distance_and_time_controller import (
    router as route_distance_and_time_router,
)

# F13 - Stop Sequencing
from app.controllers.stop_sequencing_controller import (
    router as stop_sequencing_router,
)

# F14 - Simulated GPS
from app.controllers.simulated_gps_controller import (
    router as simulated_gps_router,
)
from app.scheduler.gps_simulation_scheduler import (
    gps_simulation_loop,
)

# F6 - Order Intake
from app.controllers.order_intake_controller import (
    router as order_intake_router,
)

# F9 - Order Lifecycle
from app.controllers.order_lifecycle_controller import (
    router as order_lifecycle_router,
)

# F5 - Fuel and Mileage Log
from app.controllers.fuel_and_mileage_log_controller import (
    router as fuel_and_mileage_log_router,
)

# F7 - Capacity Check
from app.controllers.capacity_check_controller import (
    router as capacity_check_router,
)

# F8 - Pricing Engine
from app.controllers.pricing_engine_controller import (
    router as pricing_engine_router,
)

# F10 - Delivery Proof
from app.controllers.delivery_proof_controller import (
    router as delivery_proof_router,
)

# F15 - ETA Prediction
from app.controllers.eta_prediction_controller import (
    router as eta_prediction_router,
)

# F16 - Map View
from app.controllers.map_view_controller import (
    router as map_view_router,
)

# F17 - Public Tracking
from app.controllers.public_tracking_controller import (
    router as public_tracking_router,
)

# F18 - Notifications
from app.controllers.notifications_controller import (
    router as notifications_router,
)

# F19 - Role Dashboards
from app.controllers.role_dashboards_controller import (
    router as role_dashboards_router,
)

# F20 - Reports and Export
from app.controllers.reports_and_export_controller import (
    router as reports_and_export_router,
)

# Configuration and Database
from app.core.config import settings

from app.database.connection import (
    connect_to_database,
    close_database_connection,
)


# Application Lifecycle
@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_to_database()

    # F14 - Run GPS simulation every 5 seconds.
    gps_task = asyncio.create_task(
        gps_simulation_loop()
    )

    try:
        yield

    finally:
        # Stop GPS scheduler during application shutdown.
        gps_task.cancel()

        try:
            await gps_task
        except asyncio.CancelledError:
            pass

        await close_database_connection()


# FastAPI Application
app = FastAPI(
    title="FleetPulse API",
    description="Smart Fleet Logistics and Delivery Management System",
    version="1.0.0",
    lifespan=lifespan,
)


# CORS Configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Authentication
app.include_router(
    register_router,
    prefix="/api/v1",
)
app.include_router(
    login_router,
    prefix="/api/v1",
)
app.include_router(
    logout_router,
    prefix="/api/v1",
)
app.include_router(
    password_reset_router,
    prefix="/api/v1",
)


# Health Check
@app.get("/api/v1/health", tags=["Health"])
async def health_check():
    return {
        "status": "healthy",
        "application": "FleetPulse",
        "message": "Backend is running successfully",
    }


# F1 - Fleet Management
app.include_router(
    fleet_management_router,
    prefix="/api/v1",
)


# F2 - Driver Management
app.include_router(
    driver_management_router,
    prefix="/api/v1",
)


# F3 - Shift Roster
app.include_router(
    shift_roster_router,
    prefix="/api/v1",
)


# F4 - Maintenance Alerts
app.include_router(
    maintenance_alerts_router,
    prefix="/api/v1",
)


# F11 - Dispatch Planning
app.include_router(
    dispatch_planning_router,
    prefix="/api/v1",
)


# F12 - Route Distance and Time
app.include_router(
    route_distance_and_time_router,
    prefix="/api/v1",
)


# F13 - Stop Sequencing
app.include_router(
    stop_sequencing_router,
    prefix="/api/v1",
)


# F14 - Simulated GPS
app.include_router(
    simulated_gps_router,
    prefix="/api/v1",
)

# F6 - Order Intake
app.include_router(
    order_intake_router,
    prefix="/api/v1",
)

# F9 - Order Lifecycle
app.include_router(
    order_lifecycle_router,
    prefix="/api/v1",
)

# F5 - Fuel and Mileage Log
app.include_router(
    fuel_and_mileage_log_router,
    prefix="/api/v1",
)

# F7 - Capacity Check
app.include_router(
    capacity_check_router,
    prefix="/api/v1",
)

# F8 - Pricing Engine
app.include_router(
    pricing_engine_router,
    prefix="/api/v1",
)

# F10 - Delivery Proof
app.include_router(
    delivery_proof_router,
    prefix="/api/v1",
)

# F15 - ETA Prediction
app.include_router(
    eta_prediction_router,
    prefix="/api/v1",
)

# F16 - Map View
app.include_router(
    map_view_router,
    prefix="/api/v1",
)

# F17 - Public Tracking
app.include_router(
    public_tracking_router,
    prefix="/api/v1",
)

# F18 - Notifications
app.include_router(
    notifications_router,
    prefix="/api/v1",
)

# F19 - Role Dashboards
app.include_router(
    role_dashboards_router,
    prefix="/api/v1",
)

# F20 - Reports and Export
app.include_router(
    reports_and_export_router,
    prefix="/api/v1",
)