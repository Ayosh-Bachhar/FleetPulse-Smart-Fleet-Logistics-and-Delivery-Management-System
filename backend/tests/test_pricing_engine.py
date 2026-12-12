import asyncio

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from bson import ObjectId

import httpx
import pytest

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from pymongo.errors import DuplicateKeyError

from app.controllers.pricing_engine_controller import (
    router as pricing_router,
)
from app.core.access_control import (
    get_current_user,
    require_csrf,
)
from app.integrations import openweather_weather_client as weather_client
from app.integrations.geoapify_routing_client import (
    GeoapifyRouteError,
)
from app.models.pricing_rules import (
    DEFAULT_PRICING_RULES,
    OrderPrice,
    PRICE_CURRENCY,
)
from app.models.user import Role

from app.schemas.order_intake_schemas import OrderCreate
from app.schemas.pricing_engine_schemas import PriceQuoteRequest

from app.services import order_intake_service
from app.services import pricing_engine_service as service
from app.services.pricing_engine_service import (
    PRICE_FORMULA,
    PricingConflictError,
    PricingNotFoundError,
    PricingPermissionError,
    PricingUnavailableError,
    calculate_price,
    classify_weather,
    price_to_response,
    rules_to_response,
)


URL = "/api/v1/pricing"
ORDER_ID = "507f1f77bcf86cd799439031"
USER_ID = "507f1f77bcf86cd799439032"
OTHER_USER_ID = "507f1f77bcf86cd799439033"

PICKUP = "Uttara, Dhaka"
DELIVERY = "Mirpur, Dhaka"


def fake_rules(**overrides):
    return SimpleNamespace(
        name="standard",
        currency=PRICE_CURRENCY,
        **{**DEFAULT_PRICING_RULES, **overrides},
    )


def weather(condition_id=800, wind=2.0, source="openweather"):
    return {
        "condition_id": condition_id,
        "condition": "Clear",
        "description": "clear sky",
        "wind_speed_mps": wind,
        "source": source,
    }


UNAVAILABLE = {"source": "unavailable"}


def sample_price(**overrides):
    values = {
        "distance_km": 10,
        "distance_source": "geoapify",
        "weight_kg": 20,
        "is_rush": False,
        "weather": weather(),
        "rules": fake_rules(),
    }
    values.update(overrides)
    return calculate_price(**values)


def fake_user(role=Role.CUSTOMER, user_id=USER_ID):
    return SimpleNamespace(
        id=ObjectId(user_id),
        role=role,
        full_name="Test Customer",
        email="customer@example.com",
        is_active=True,
    )


def fake_order(price=None, customer_id=USER_ID):
    return SimpleNamespace(
        id=ObjectId(ORDER_ID),
        reference_code="FP-PRICE-001",
        customer_id=ObjectId(customer_id),
        pickup_address=PICKUP,
        delivery_address=DELIVERY,
        pickup_latitude=None,
        pickup_longitude=None,
        delivery_latitude=None,
        delivery_longitude=None,
        weight_kg=20,
        is_rush=True,
        price=price,
        updated_at=None,
        save=AsyncMock(),
    )


def quote_data(**overrides):
    return {
        "pickup_address": PICKUP,
        "delivery_address": DELIVERY,
        "weight_kg": 20,
        "is_rush": False,
        **overrides,
    }


def make_app(role=None, bypass_csrf=True):
    app = FastAPI()
    app.include_router(pricing_router, prefix="/api/v1")

    if role is not None:
        app.dependency_overrides[get_current_user] = (
            lambda: fake_user(role)
        )

    if bypass_csrf:
        app.dependency_overrides[require_csrf] = lambda: None

    return app


async def send(app, method, url, **kwargs):
    transport = ASGITransport(app=app)

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        return await client.request(method, url, **kwargs)


# Weather levels

@pytest.mark.parametrize(
    "condition_id, wind, expected",
    [
        (800, 2.0, "none"),        # clear
        (803, 2.0, "none"),        # clouds
        (701, 2.0, "none"),        # mist
        (300, 2.0, "adverse"),     # drizzle
        (500, 2.0, "adverse"),     # light rain
        (600, 2.0, "adverse"),     # snow
        (211, 2.0, "severe"),      # thunderstorm
        (771, 2.0, "severe"),      # squall
        (781, 2.0, "severe"),      # tornado
        (800, 10.8, "severe"),     # wind at the limit
        (800, 10.7, "none"),       # wind just below
        (800, None, "none"),       # no wind reported
    ],
)
def test_classify_weather(condition_id, wind, expected):
    level = classify_weather(
        weather(condition_id, wind),
        DEFAULT_PRICING_RULES["severe_wind_speed_mps"],
    )

    assert level == expected


def test_unavailable_weather_is_its_own_level():
    assert classify_weather(UNAVAILABLE, 10.8) == "unavailable"


# The SRS formula

def test_formula_adds_all_four_parts():
    price = sample_price(
        distance_km=12.345,
        weight_kg=10,
        is_rush=True,
        weather=weather(500),
    )

    # 12.345 km x 25 = 308.625 -> 308.63
    assert price.distance_charge == 308.63
    # 10 kg x 5
    assert price.weight_charge == 50.0
    assert price.rush_fee == 150.0
    assert price.weather_surcharge == 50.0
    assert price.total == 558.63
    assert price.currency == "BDT"


def test_lines_always_add_up_to_total():
    price = sample_price(
        distance_km=7.777,
        weight_kg=3.333,
        is_rush=True,
        weather=weather(211),
    )

    lines = (
        Decimal(str(price.distance_charge))
        + Decimal(str(price.weight_charge))
        + Decimal(str(price.rush_fee))
        + Decimal(str(price.weather_surcharge))
    )

    assert lines == Decimal(str(price.total))


def test_no_rush_fee_for_normal_orders():
    price = sample_price(is_rush=False)

    assert price.rush_fee == 0
    assert price.total == 10 * 25 + 20 * 5


def test_severe_weather_uses_severe_surcharge():
    price = sample_price(weather=weather(211))

    assert price.weather_level == "severe"
    assert price.weather_surcharge == 120.0


def test_unavailable_weather_adds_no_surcharge():
    price = sample_price(weather=UNAVAILABLE)

    assert price.weather_level == "unavailable"
    assert price.weather_source == "unavailable"
    assert price.weather_surcharge == 0
    assert price.weather_condition is None


def test_price_keeps_rates_used():
    rules = fake_rules(rate_per_km=40, rate_per_kg=2)
    price = sample_price(rules=rules)

    assert price.rate_per_km == 40
    assert price.rate_per_kg == 2
    assert price.total == 10 * 40 + 20 * 2


def test_demo_distance_is_marked_as_estimate():
    assert sample_price(
        distance_source="demo_estimate"
    ).is_distance_estimate is True

    assert sample_price(
        distance_source="geoapify"
    ).is_distance_estimate is False


def test_zero_rates_give_zero_total():
    rules = fake_rules(
        rate_per_km=0,
        rate_per_kg=0,
        rush_fee=0,
        adverse_weather_surcharge=0,
        severe_weather_surcharge=0,
    )

    price = sample_price(
        rules=rules,
        is_rush=True,
        weather=weather(211),
    )

    assert price.total == 0


def test_price_response_copies_snapshot():
    price = sample_price(is_rush=True)
    response = price_to_response(price)

    assert response.total == price.total
    assert response.rush_fee == 150.0
    assert response.weather_level == "none"


def test_missing_price_response_is_none():
    assert price_to_response(None) is None


def test_rules_response_shows_formula():
    response = rules_to_response(fake_rules())

    assert response.formula == PRICE_FORMULA
    assert response.rate_per_km == 25.0
    assert response.currency == "BDT"


# Schemas

def test_quote_request_trims_addresses():
    data = PriceQuoteRequest(
        **quote_data(pickup_address="  Uttara,   Dhaka ")
    )

    assert data.pickup_address == "Uttara, Dhaka"


def test_quote_request_rejects_same_addresses():
    with pytest.raises(ValidationError):
        PriceQuoteRequest(
            **quote_data(delivery_address="uttara, dhaka")
        )


@pytest.mark.parametrize(
    "field, value",
    [
        ("weight_kg", 0),
        ("weight_kg", 50001),
        ("pickup_address", "abc"),
        ("total", 5),
    ],
)
def test_quote_request_rejects_bad_fields(field, value):
    with pytest.raises(ValidationError):
        PriceQuoteRequest(**quote_data(**{field: value}))


def test_order_price_model_requires_positive_weight():
    with pytest.raises(ValidationError):
        OrderPrice(
            distance_km=1,
            distance_source="geoapify",
            rate_per_km=1,
            distance_charge=1,
            weight_kg=0,
            rate_per_kg=1,
            weight_charge=0,
            rush_fee=0,
            weather_level="none",
            weather_source="cache",
            weather_surcharge=0,
            total=1,
        )


# OpenWeather client (API mocked)

OPENWEATHER_BODY = {
    "weather": [
        {
            "id": 501,
            "main": "Rain",
            "description": "moderate rain",
        }
    ],
    "wind": {"speed": 4.1},
}


def test_parse_openweather_response():
    parsed = weather_client.parse_openweather_response(
        OPENWEATHER_BODY
    )

    assert parsed == {
        "condition_id": 501,
        "condition": "Rain",
        "description": "moderate rain",
        "wind_speed_mps": 4.1,
    }


def test_parse_rejects_missing_condition():
    with pytest.raises(weather_client.OpenWeatherError):
        weather_client.parse_openweather_response({})


def test_parse_ignores_bad_wind():
    body = {**OPENWEATHER_BODY, "wind": {"speed": "fast"}}

    parsed = weather_client.parse_openweather_response(body)

    assert parsed["wind_speed_mps"] is None


def test_cache_key_rounds_coordinates():
    assert weather_client.weather_cache_key(
        23.87591, 90.37951
    ) == "openweather:current:23.88:90.38"


class FakeHttpClient:
    calls = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, url, params=None):
        FakeHttpClient.calls.append((url, params))
        request = httpx.Request("GET", url)
        return httpx.Response(
            200,
            json=OPENWEATHER_BODY,
            request=request,
        )


def test_fetch_sends_coordinates_and_key():
    FakeHttpClient.calls = []

    with (
        patch.object(
            weather_client.httpx,
            "AsyncClient",
            FakeHttpClient,
        ),
        patch.object(
            weather_client.settings,
            "OPENWEATHER_API_KEY",
            "test-key",
        ),
    ):
        result = asyncio.run(
            weather_client.fetch_current_weather(
                23.8759, 90.3795
            )
        )

    url, params = FakeHttpClient.calls[0]

    assert url == weather_client.OPENWEATHER_URL
    assert params["lat"] == "23.8759"
    assert params["lon"] == "90.3795"
    assert params["appid"] == "test-key"
    assert params["units"] == "metric"
    assert result["condition"] == "Rain"


def test_weather_uses_fresh_cache_first():
    cached = {"condition_id": 800, "condition": "Clear"}

    with (
        patch.object(
            weather_client,
            "get_cached_payload",
            AsyncMock(return_value=cached),
        ),
        patch.object(
            weather_client,
            "fetch_current_weather",
            AsyncMock(),
        ) as fetch,
    ):
        result = asyncio.run(
            weather_client.get_current_weather(23.8, 90.4)
        )

    assert result["source"] == "cache"
    fetch.assert_not_awaited()


def test_weather_without_key_is_unavailable():
    with (
        patch.object(
            weather_client,
            "get_cached_payload",
            AsyncMock(return_value=None),
        ),
        patch.object(
            weather_client.settings,
            "OPENWEATHER_API_KEY",
            "",
        ),
        patch.object(
            weather_client,
            "fetch_current_weather",
            AsyncMock(),
        ) as fetch,
    ):
        result = asyncio.run(
            weather_client.get_current_weather(23.8, 90.4)
        )

    assert result == {"source": "unavailable"}
    fetch.assert_not_awaited()


def test_live_weather_is_cached():
    live = {
        "condition_id": 501,
        "condition": "Rain",
        "description": "moderate rain",
        "wind_speed_mps": 4.1,
    }

    with (
        patch.object(
            weather_client,
            "get_cached_payload",
            AsyncMock(return_value=None),
        ),
        patch.object(
            weather_client.settings,
            "OPENWEATHER_API_KEY",
            "test-key",
        ),
        patch.object(
            weather_client,
            "fetch_current_weather",
            AsyncMock(return_value=live),
        ),
        patch.object(
            weather_client,
            "save_cached_payload",
            AsyncMock(),
        ) as save,
    ):
        result = asyncio.run(
            weather_client.get_current_weather(23.8, 90.4)
        )

    assert result["source"] == "openweather"
    assert result["condition"] == "Rain"
    save.assert_awaited_once()
    assert save.await_args.kwargs["ttl_hours"] == 1


def test_api_failure_is_unavailable_and_not_cached():
    with (
        patch.object(
            weather_client,
            "get_cached_payload",
            AsyncMock(return_value=None),
        ),
        patch.object(
            weather_client.settings,
            "OPENWEATHER_API_KEY",
            "test-key",
        ),
        patch.object(
            weather_client,
            "fetch_current_weather",
            AsyncMock(side_effect=httpx.ConnectError("down")),
        ),
        patch.object(
            weather_client,
            "save_cached_payload",
            AsyncMock(),
        ) as save,
    ):
        result = asyncio.run(
            weather_client.get_current_weather(23.8, 90.4)
        )

    assert result == {"source": "unavailable"}
    save.assert_not_awaited()


# Distance (F12 Geoapify client mocked)

ROUTE = {"distance_m": 12345.0, "source": "geoapify"}


def test_distance_uses_saved_coordinates_without_geocoding():
    with (
        patch.object(service, "geocode_address", AsyncMock()) as geo,
        patch.object(
            service,
            "calculate_geoapify_route",
            AsyncMock(return_value=ROUTE),
        ) as route,
    ):
        km, source, pickup = asyncio.run(
            service.measure_distance(
                PICKUP,
                DELIVERY,
                (23.87, 90.37),
                (23.80, 90.36),
            )
        )

    geo.assert_not_awaited()
    assert km == 12.345
    assert source == "geoapify"
    assert pickup.latitude == 23.87
    assert route.await_args.kwargs["use_live_api"] is True


def test_demo_addresses_do_not_call_live_routing():
    with (
        patch.object(
            service,
            "geocode_address",
            AsyncMock(return_value=(23.87, 90.37, "demo")),
        ),
        patch.object(
            service,
            "calculate_geoapify_route",
            AsyncMock(
                return_value={
                    "distance_m": 1000,
                    "source": "demo_estimate",
                }
            ),
        ) as route,
    ):
        km, source, _ = asyncio.run(
            service.measure_distance(PICKUP, DELIVERY)
        )

    assert route.await_args.kwargs["use_live_api"] is False
    assert source == "demo_estimate"
    assert km == 1


def test_unknown_address_makes_pricing_unavailable():
    with patch.object(
        service,
        "geocode_address",
        AsyncMock(side_effect=GeoapifyRouteError("no key")),
    ):
        with pytest.raises(PricingUnavailableError):
            asyncio.run(
                service.measure_distance(PICKUP, DELIVERY)
            )


def test_build_price_checks_weather_at_pickup():
    with (
        patch.object(
            service,
            "get_active_rules",
            AsyncMock(return_value=fake_rules()),
        ),
        patch.object(
            service,
            "measure_distance",
            AsyncMock(
                return_value=(
                    10,
                    "geoapify",
                    service.PricePoint(23.87, 90.37),
                )
            ),
        ),
        patch.object(
            service,
            "get_current_weather",
            AsyncMock(return_value=weather(500)),
        ) as get_weather,
    ):
        price = asyncio.run(
            service.build_price(PICKUP, DELIVERY, 20, True)
        )

    get_weather.assert_awaited_once_with(23.87, 90.37)
    assert price.total == 250 + 100 + 150 + 50


# Pricing rules in MongoDB (mocked)

def rules_class(find_results, insert_error=None):
    # Stands in for the Beanie PricingRules class, so no
    # database is needed.
    fake = MagicMock()
    fake.find_one = AsyncMock(side_effect=find_results)
    fake.return_value.insert = AsyncMock(
        side_effect=insert_error
    )
    return fake


def test_existing_rules_are_used():
    rules = fake_rules(rate_per_km=30)
    fake = rules_class([rules])

    with patch.object(service, "PricingRules", fake):
        result = asyncio.run(service.get_active_rules())

    assert result is rules
    fake.assert_not_called()


def test_default_rules_created_on_first_use():
    fake = rules_class([None])

    with patch.object(service, "PricingRules", fake):
        result = asyncio.run(service.get_active_rules())

    fake.assert_called_once_with(
        name="standard",
        **DEFAULT_PRICING_RULES,
    )
    result.insert.assert_awaited_once()


def test_rules_created_by_another_request_are_reused():
    existing = fake_rules()
    fake = rules_class(
        [None, existing],
        insert_error=DuplicateKeyError("dup"),
    )

    with patch.object(service, "PricingRules", fake):
        result = asyncio.run(service.get_active_rules())

    assert result is existing


# Order prices (database mocked)

def run_with_order(order, coroutine_factory):
    with patch.object(
        service.Order,
        "get",
        AsyncMock(return_value=order),
    ):
        return asyncio.run(coroutine_factory())


def test_customer_sees_own_order_price():
    order = fake_order(price=sample_price())

    result = run_with_order(
        order,
        lambda: service.get_order_price(
            ORDER_ID, fake_user(Role.CUSTOMER)
        ),
    )

    assert result.priced is True
    assert result.price.total == order.price.total


def test_customer_cannot_see_other_customer_price():
    order = fake_order(customer_id=OTHER_USER_ID)

    with pytest.raises(PricingNotFoundError):
        run_with_order(
            order,
            lambda: service.get_order_price(
                ORDER_ID, fake_user(Role.CUSTOMER)
            ),
        )


def test_dispatcher_sees_any_order_price():
    order = fake_order(customer_id=OTHER_USER_ID)

    result = run_with_order(
        order,
        lambda: service.get_order_price(
            ORDER_ID, fake_user(Role.DISPATCHER)
        ),
    )

    assert result.priced is False
    assert result.price is None


def test_invalid_order_id_is_not_found():
    with pytest.raises(PricingNotFoundError):
        asyncio.run(
            service.get_order_price(
                "bad-id", fake_user(Role.DISPATCHER)
            )
        )


@pytest.mark.parametrize("role", [Role.ADMIN, Role.DRIVER])
def test_other_roles_cannot_read_prices(role):
    with pytest.raises(PricingPermissionError):
        asyncio.run(
            service.get_order_price(ORDER_ID, fake_user(role))
        )


def test_stored_price_is_never_recalculated():
    order = fake_order(price=sample_price())

    with pytest.raises(PricingConflictError):
        run_with_order(
            order,
            lambda: service.calculate_missing_order_price(
                ORDER_ID, fake_user(Role.DISPATCHER)
            ),
        )

    order.save.assert_not_awaited()


def test_unpriced_order_gets_price_saved():
    order = fake_order()
    price = sample_price(is_rush=True)

    with patch.object(
        service,
        "price_order",
        AsyncMock(return_value=price),
    ):
        result = run_with_order(
            order,
            lambda: service.calculate_missing_order_price(
                ORDER_ID, fake_user(Role.DISPATCHER)
            ),
        )

    order.save.assert_awaited_once()
    assert order.price is price
    assert order.updated_at is not None
    assert result.priced is True


def test_price_order_passes_order_values():
    order = fake_order()
    order.pickup_latitude = 23.87
    order.pickup_longitude = 90.37

    with patch.object(
        service,
        "build_price",
        AsyncMock(return_value="price"),
    ) as build:
        asyncio.run(service.price_order(order))

    build.assert_awaited_once_with(
        PICKUP,
        DELIVERY,
        20,
        True,
        pickup_coords=(23.87, 90.37),
        delivery_coords=(None, None),
    )


def test_quote_saves_nothing():
    with patch.object(
        service,
        "build_price",
        AsyncMock(return_value=sample_price()),
    ):
        result = asyncio.run(
            service.quote_price(
                PriceQuoteRequest(**quote_data())
            )
        )

    assert result.total == 350.0


# F6 order placement stores the F8 price

class FakeOrder(SimpleNamespace):
    def __init__(self, **kwargs):
        super().__init__(
            id=ObjectId(ORDER_ID),
            reference_code="FP-NEW-001",
            public_tracking_uuid="track-1",
            updated_at=None,
            price=None,
            **kwargs,
        )
        self.insert = AsyncMock()


def place_order(price_result):
    customer = fake_user(Role.CUSTOMER)

    data = OrderCreate(
        pickup_address=PICKUP,
        delivery_address=DELIVERY,
        weight_kg=20,
        length_cm=50,
        width_cm=40,
        height_cm=30,
        is_rush=True,
    )

    with (
        patch.object(order_intake_service, "Order", FakeOrder),
        patch.object(
            order_intake_service,
            "price_order",
            AsyncMock(**price_result),
        ),
    ):
        return asyncio.run(
            order_intake_service.create_order(data, customer)
        )


def test_new_order_is_saved_with_price():
    price = sample_price(is_rush=True)

    response = place_order({"return_value": price})

    assert response.price.total == price.total
    assert response.price.rush_fee == 150.0
    assert response.pricing_error is None


def test_order_is_still_placed_when_pricing_fails():
    response = place_order(
        {"side_effect": PricingUnavailableError("no key")}
    )

    assert response.price is None
    assert "could not be calculated" in response.pricing_error
    assert response.reference_code == "FP-NEW-001"


# Controller and permissions

@pytest.mark.parametrize(
    "role",
    [Role.CUSTOMER, Role.DISPATCHER],
)
def test_rules_endpoint_for_both_actors(role):
    with patch(
        "app.controllers.pricing_engine_controller"
        ".get_pricing_rules",
        AsyncMock(return_value=rules_to_response(fake_rules())),
    ):
        response = asyncio.run(
            send(make_app(role), "GET", f"{URL}/rules")
        )

    assert response.status_code == 200
    assert response.json()["formula"] == PRICE_FORMULA


def test_quote_endpoint_returns_breakdown():
    with patch(
        "app.controllers.pricing_engine_controller.quote_price",
        AsyncMock(return_value=price_to_response(sample_price())),
    ):
        response = asyncio.run(
            send(
                make_app(Role.CUSTOMER),
                "POST",
                f"{URL}/quote",
                json=quote_data(),
            )
        )

    assert response.status_code == 200
    assert response.json()["total"] == 350.0


def test_quote_unavailable_returns_422_with_reason():
    with patch(
        "app.controllers.pricing_engine_controller.quote_price",
        AsyncMock(
            side_effect=PricingUnavailableError(
                "Address could not be located."
            )
        ),
    ):
        response = asyncio.run(
            send(
                make_app(Role.CUSTOMER),
                "POST",
                f"{URL}/quote",
                json=quote_data(),
            )
        )

    assert response.status_code == 422
    assert "could not be calculated" in response.json()["detail"]


def test_quote_invalid_body_returns_422():
    response = asyncio.run(
        send(
            make_app(Role.CUSTOMER),
            "POST",
            f"{URL}/quote",
            json=quote_data(weight_kg=-1),
        )
    )

    assert response.status_code == 422


def test_order_price_not_found_returns_404():
    with patch(
        "app.controllers.pricing_engine_controller"
        ".get_order_price",
        AsyncMock(side_effect=PricingNotFoundError("x")),
    ):
        response = asyncio.run(
            send(
                make_app(Role.CUSTOMER),
                "GET",
                f"{URL}/orders/{ORDER_ID}",
            )
        )

    assert response.status_code == 404


def test_calculate_existing_price_returns_409():
    with patch(
        "app.controllers.pricing_engine_controller"
        ".calculate_missing_order_price",
        AsyncMock(side_effect=PricingConflictError("x")),
    ):
        response = asyncio.run(
            send(
                make_app(Role.DISPATCHER),
                "POST",
                f"{URL}/orders/{ORDER_ID}",
            )
        )

    assert response.status_code == 409


@pytest.mark.parametrize("role", [Role.ADMIN, Role.DRIVER])
def test_other_roles_get_403(role):
    app = make_app(role)

    for method, url, body in (
        ("GET", f"{URL}/rules", None),
        ("POST", f"{URL}/quote", quote_data()),
        ("GET", f"{URL}/orders/{ORDER_ID}", None),
        ("POST", f"{URL}/orders/{ORDER_ID}", None),
    ):
        response = asyncio.run(
            send(app, method, url, json=body)
        )
        assert response.status_code == 403


def test_unauthenticated_rejected():
    response = asyncio.run(
        send(make_app(), "GET", f"{URL}/rules")
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "url",
    [f"{URL}/quote", f"{URL}/orders/{ORDER_ID}"],
)
def test_post_endpoints_require_csrf(url):
    response = asyncio.run(
        send(
            make_app(Role.CUSTOMER, bypass_csrf=False),
            "POST",
            url,
            json=quote_data(),
        )
    )

    assert response.status_code == 403