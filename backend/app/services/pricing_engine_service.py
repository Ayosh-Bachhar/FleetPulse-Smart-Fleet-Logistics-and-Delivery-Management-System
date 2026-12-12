from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.models.order import Order
from app.models.pricing_rules import (
    ACTIVE_RULES_NAME,
    DEFAULT_PRICING_RULES,
    OrderPrice,
    PricingRules,
)
from app.models.user import Role

from app.schemas.pricing_engine_schemas import (
    OrderPriceResponse,
    PriceBreakdownResponse,
    PricingRulesResponse,
)

from app.integrations.geoapify_routing_client import (
    GeoapifyRouteError,
    calculate_geoapify_route,
    geocode_address,
)
from app.integrations.openweather_weather_client import (
    get_current_weather,
)


# SRS F8 formula, also shown to users.
PRICE_FORMULA = (
    "distance x rate + weight charge + rush fee "
    "+ weather surcharge"
)

WEATHER_NONE = "none"
WEATHER_ADVERSE = "adverse"
WEATHER_SEVERE = "severe"
WEATHER_UNAVAILABLE = "unavailable"

MONEY = Decimal("0.01")


class PricingNotFoundError(Exception):
    pass


class PricingPermissionError(Exception):
    pass


class PricingConflictError(Exception):
    pass


class PricingUnavailableError(Exception):
    pass


@dataclass
class PricePoint:
    # F12's route client only needs these two values.
    latitude: float
    longitude: float


# ------------------------------------------------------------
# Pure helpers (no database, no API). F19/F20 can reuse.
# ------------------------------------------------------------

def to_money(value):
    return Decimal(str(value)).quantize(
        MONEY,
        rounding=ROUND_HALF_UP,
    )


def classify_weather(weather, severe_wind_speed_mps):
    """
    Turn an OpenWeather reading into a surcharge level.

    OpenWeather condition ids:
    2xx thunderstorm, 3xx drizzle, 5xx rain, 6xx snow,
    771 squall, 781 tornado, 800 clear, 80x clouds.
    """
    if weather.get("source") == WEATHER_UNAVAILABLE:
        return WEATHER_UNAVAILABLE

    condition_id = int(weather["condition_id"])
    wind_speed = weather.get("wind_speed_mps")

    if (
        200 <= condition_id < 300
        or condition_id in (771, 781)
        or (
            wind_speed is not None
            and wind_speed >= severe_wind_speed_mps
        )
    ):
        return WEATHER_SEVERE

    if 300 <= condition_id < 700:
        return WEATHER_ADVERSE

    return WEATHER_NONE


def weather_surcharge_for(level, rules):
    if level == WEATHER_SEVERE:
        return rules.severe_weather_surcharge

    if level == WEATHER_ADVERSE:
        return rules.adverse_weather_surcharge

    return 0


def calculate_price(
    distance_km,
    distance_source,
    weight_kg,
    is_rush,
    weather,
    rules,
):
    """
    total = distance x rate + weight charge
            + rush fee + weather surcharge

    Each line is rounded to 2 decimals first, so the
    lines shown to the user always add up to the total.
    """
    level = classify_weather(
        weather,
        rules.severe_wind_speed_mps,
    )

    distance_charge = to_money(
        Decimal(str(distance_km))
        * Decimal(str(rules.rate_per_km))
    )
    weight_charge = to_money(
        Decimal(str(weight_kg))
        * Decimal(str(rules.rate_per_kg))
    )
    rush_fee = to_money(rules.rush_fee if is_rush else 0)
    weather_surcharge = to_money(
        weather_surcharge_for(level, rules)
    )

    total = (
        distance_charge
        + weight_charge
        + rush_fee
        + weather_surcharge
    )

    return OrderPrice(
        currency=rules.currency,
        distance_km=round(float(distance_km), 3),
        distance_source=distance_source,
        is_distance_estimate=(
            distance_source == "demo_estimate"
        ),
        rate_per_km=rules.rate_per_km,
        distance_charge=float(distance_charge),
        weight_kg=weight_kg,
        rate_per_kg=rules.rate_per_kg,
        weight_charge=float(weight_charge),
        is_rush=is_rush,
        rush_fee=float(rush_fee),
        weather_level=level,
        weather_condition=weather.get("condition"),
        weather_description=weather.get("description"),
        wind_speed_mps=weather.get("wind_speed_mps"),
        weather_source=weather.get(
            "source",
            WEATHER_UNAVAILABLE,
        ),
        weather_surcharge=float(weather_surcharge),
        total=float(total),
        rules_name=rules.name,
        calculated_at=datetime.now(timezone.utc),
    )


def price_to_response(price):
    if price is None:
        return None

    return PriceBreakdownResponse(
        currency=price.currency,
        distance_km=price.distance_km,
        distance_source=price.distance_source,
        is_distance_estimate=price.is_distance_estimate,
        rate_per_km=price.rate_per_km,
        distance_charge=price.distance_charge,
        weight_kg=price.weight_kg,
        rate_per_kg=price.rate_per_kg,
        weight_charge=price.weight_charge,
        is_rush=price.is_rush,
        rush_fee=price.rush_fee,
        weather_level=price.weather_level,
        weather_condition=price.weather_condition,
        weather_description=price.weather_description,
        wind_speed_mps=price.wind_speed_mps,
        weather_source=price.weather_source,
        weather_surcharge=price.weather_surcharge,
        total=price.total,
        calculated_at=price.calculated_at,
    )


def rules_to_response(rules):
    return PricingRulesResponse(
        currency=rules.currency,
        rate_per_km=rules.rate_per_km,
        rate_per_kg=rules.rate_per_kg,
        rush_fee=rules.rush_fee,
        adverse_weather_surcharge=(
            rules.adverse_weather_surcharge
        ),
        severe_weather_surcharge=(
            rules.severe_weather_surcharge
        ),
        severe_wind_speed_mps=rules.severe_wind_speed_mps,
        formula=PRICE_FORMULA,
    )


# ------------------------------------------------------------
# Database and API helpers
# ------------------------------------------------------------

async def get_active_rules():
    rules = await PricingRules.find_one(
        {"name": ACTIVE_RULES_NAME}
    )

    if rules is not None:
        return rules

    # First use: create the default rule set once.
    rules = PricingRules(
        name=ACTIVE_RULES_NAME,
        **DEFAULT_PRICING_RULES,
    )

    try:
        await rules.insert()
    except DuplicateKeyError:
        rules = await PricingRules.find_one(
            {"name": ACTIVE_RULES_NAME}
        )

    return rules


async def resolve_point(address, latitude=None, longitude=None):
    if latitude is not None and longitude is not None:
        return PricePoint(latitude, longitude), "saved"

    lat, lon, source = await geocode_address(address)

    return PricePoint(lat, lon), source


async def measure_distance(
    pickup_address,
    delivery_address,
    pickup_coords=(None, None),
    delivery_coords=(None, None),
):
    """
    Road distance from pickup to delivery using F12's
    Geoapify client. Returns (km, source, pickup_point).
    """
    try:
        pickup, pickup_source = await resolve_point(
            pickup_address,
            *pickup_coords,
        )
        delivery, delivery_source = await resolve_point(
            delivery_address,
            *delivery_coords,
        )

        route = await calculate_geoapify_route(
            [pickup, delivery],
            use_live_api=(
                "demo" not in (pickup_source, delivery_source)
            ),
        )

    except GeoapifyRouteError as exc:
        raise PricingUnavailableError(str(exc)) from exc

    distance_km = float(route["distance_m"]) / 1000

    return distance_km, route["source"], pickup


async def build_price(
    pickup_address,
    delivery_address,
    weight_kg,
    is_rush,
    pickup_coords=(None, None),
    delivery_coords=(None, None),
):
    rules = await get_active_rules()

    distance_km, distance_source, pickup = (
        await measure_distance(
            pickup_address,
            delivery_address,
            pickup_coords,
            delivery_coords,
        )
    )

    # Weather is checked where the delivery starts.
    weather = await get_current_weather(
        pickup.latitude,
        pickup.longitude,
    )

    return calculate_price(
        distance_km,
        distance_source,
        weight_kg,
        is_rush,
        weather,
        rules,
    )


async def price_order(order):
    """
    F6 calls this when an order is placed.
    Returns an OrderPrice (not saved here).
    """
    return await build_price(
        order.pickup_address,
        order.delivery_address,
        order.weight_kg,
        order.is_rush,
        pickup_coords=(
            getattr(order, "pickup_latitude", None),
            getattr(order, "pickup_longitude", None),
        ),
        delivery_coords=(
            getattr(order, "delivery_latitude", None),
            getattr(order, "delivery_longitude", None),
        ),
    )


def ensure_pricing_role(current_user):
    if current_user.role not in (
        Role.CUSTOMER,
        Role.DISPATCHER,
    ):
        raise PricingPermissionError(
            "You cannot use the pricing engine."
        )


async def get_visible_order(order_id, current_user):
    ensure_pricing_role(current_user)

    if not ObjectId.is_valid(order_id):
        raise PricingNotFoundError("Order not found.")

    order = await Order.get(ObjectId(order_id))

    # Customers only see their own orders. Return 404
    # so other customers' orders are not revealed.
    if order is None or (
        current_user.role == Role.CUSTOMER
        and order.customer_id != current_user.id
    ):
        raise PricingNotFoundError("Order not found.")

    return order


def order_price_response(order):
    return OrderPriceResponse(
        order_id=str(order.id),
        reference_code=order.reference_code,
        priced=order.price is not None,
        price=price_to_response(order.price),
    )


# ------------------------------------------------------------
# Use cases
# ------------------------------------------------------------

async def get_pricing_rules():
    return rules_to_response(await get_active_rules())


async def quote_price(data):
    # Nothing is saved. The order form shows this
    # before the customer places the order.
    price = await build_price(
        data.pickup_address,
        data.delivery_address,
        data.weight_kg,
        data.is_rush,
    )

    return price_to_response(price)


async def get_order_price(order_id, current_user):
    order = await get_visible_order(order_id, current_user)

    return order_price_response(order)


async def calculate_missing_order_price(
    order_id,
    current_user,
):
    """
    For orders placed before F8 existed, or whose price
    could not be calculated at placement. A stored price
    is never recalculated, so reports stay stable.
    """
    order = await get_visible_order(order_id, current_user)

    if order.price is not None:
        raise PricingConflictError(
            "This order already has a delivery charge."
        )

    order.price = await price_order(order)
    order.updated_at = datetime.now(timezone.utc)

    await order.save()

    return order_price_response(order)