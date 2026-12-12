import math

import httpx

from app.core.config import settings
from app.integrations.api_cache_helper import (
    get_cached_payload,
    save_cached_payload,
)


OPENWEATHER_URL = (
    "https://api.openweathermap.org/data/2.5/weather"
)

# Weather changes quickly, so a cached reading is only
# reused for one hour. Old readings are never used for
# pricing.
WEATHER_CACHE_HOURS = 1


class OpenWeatherError(Exception):
    pass


def weather_cache_key(latitude, longitude):
    # About 1 km precision, so nearby pickups share
    # one API call.
    return (
        f"openweather:current:"
        f"{latitude:.2f}:{longitude:.2f}"
    )


def parse_openweather_response(body):
    weather_list = body.get("weather")

    if not isinstance(weather_list, list) or not weather_list:
        raise OpenWeatherError(
            "OpenWeather returned no weather condition."
        )

    first = weather_list[0]

    try:
        condition_id = int(first["id"])
        condition = str(first["main"])
    except (KeyError, ValueError, TypeError) as exc:
        raise OpenWeatherError(
            "OpenWeather returned an invalid condition."
        ) from exc

    description = str(first.get("description") or condition)

    wind_speed = body.get("wind", {}).get("speed")

    try:
        wind_speed = (
            float(wind_speed)
            if wind_speed is not None
            else None
        )
    except (ValueError, TypeError):
        wind_speed = None

    if wind_speed is not None and (
        not math.isfinite(wind_speed) or wind_speed < 0
    ):
        wind_speed = None

    return {
        "condition_id": condition_id,
        "condition": condition,
        "description": description,
        "wind_speed_mps": wind_speed,
    }


async def fetch_current_weather(latitude, longitude):
    async with httpx.AsyncClient(timeout=8.0) as http:
        response = await http.get(
            OPENWEATHER_URL,
            params={
                "lat": f"{latitude:.4f}",
                "lon": f"{longitude:.4f}",
                "units": "metric",
                "appid": settings.OPENWEATHER_API_KEY.strip(),
            },
        )

        response.raise_for_status()
        body = response.json()

    return parse_openweather_response(body)


async def get_current_weather(latitude, longitude):
    """
    Return the current weather at a point.

    The result always has a "source":
    - openweather: fresh API reading
    - cache: reading saved in ApiCache within the hour
    - unavailable: no key, or the API failed
      (F8 then adds no weather surcharge and says so)
    """
    cache_key = weather_cache_key(latitude, longitude)

    cached = await get_cached_payload(cache_key)

    if cached is not None:
        return {**cached, "source": "cache"}

    if not settings.OPENWEATHER_API_KEY.strip():
        return {"source": "unavailable"}

    try:
        weather = await fetch_current_weather(
            latitude,
            longitude,
        )
    except (
        httpx.HTTPError,
        ValueError,
        OpenWeatherError,
    ):
        return {"source": "unavailable"}

    await save_cached_payload(
        cache_key,
        weather,
        ttl_hours=WEATHER_CACHE_HOURS,
    )

    return {**weather, "source": "openweather"}