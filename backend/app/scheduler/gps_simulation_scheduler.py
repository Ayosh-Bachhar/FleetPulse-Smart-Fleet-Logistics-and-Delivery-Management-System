import asyncio
import logging

from app.services.simulated_gps_service import (
    GPS_INTERVAL_SECONDS,
    tick_running_simulations,
)
from app.services.eta_prediction_service import (
    refresh_trip_etas,
)


logger = logging.getLogger(__name__)


async def gps_simulation_loop():
    """
    F14 backend scheduler.

    Runs independently of React/browser requests.
    It advances running simulations every 5 seconds.
    F15 then recalculates each trip's ETA from the
    new positions.
    """
    while True:
        await asyncio.sleep(GPS_INTERVAL_SECONDS)

        try:
            await tick_running_simulations()

        except Exception:
            logger.exception(
                "F14 GPS scheduler encountered an error."
            )

        # F15 - ETA prediction after the vehicles move.
        try:
            await refresh_trip_etas()

        except Exception:
            logger.exception(
                "F15 ETA update encountered an error."
            )