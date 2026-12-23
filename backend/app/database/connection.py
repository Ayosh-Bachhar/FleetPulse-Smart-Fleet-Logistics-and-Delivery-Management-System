from pymongo import AsyncMongoClient
from beanie import init_beanie

from app.core.config import settings

from app.models.vehicle import Vehicle
from app.models.user import User
from app.models.driver import Driver
from app.models.maintenance_record import MaintenanceRecord
from app.models.order import Order
from app.models.trip import Trip
from app.models.trip_route import TripRoute
from app.models.position_update import PositionUpdate
from app.models.fuel_log import FuelLog
from app.models.pricing_rules import PricingRules
from app.models.delivery_proof import DeliveryProof
from app.models.notification import Notification
from app.models.notification_event import NotificationEvent

from app.models.shift import Shift
from app.models.external_api_cache import ExternalApiCache


# tz_aware: dates come back marked as UTC, so the
# browser can show them in the user's local time.
client = AsyncMongoClient(settings.MONGODB_URL, tz_aware=True,)


async def connect_to_database():
    await client.admin.command("ping")

    database = client[settings.DATABASE_NAME]

    await init_beanie(
        database=database,
        document_models=[
            Vehicle,
            User,
            Driver,
            Shift,
            ExternalApiCache,
            MaintenanceRecord,
            Order,
            Trip,
            TripRoute,
            PositionUpdate,
            FuelLog,
            PricingRules,
            DeliveryProof,
            Notification,
            NotificationEvent,
        ],
    )

    print(f"Connected to MongoDB: {settings.DATABASE_NAME}")


async def close_database_connection():
    await client.close()