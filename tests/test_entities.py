"""Entity tests that need neither a spa nor a running Home Assistant."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from geckolib import Observable
from homeassistant.components.sensor import SensorDeviceClass

from custom_components.gecko.climate import GeckoClimate
from custom_components.gecko.config_flow import GeckoOptionsFlowHandler
from custom_components.gecko.const import (
    MAX_TARGET_TEMP_KEY,
    MIN_TARGET_TEMP_KEY,
    SHOW_PING_KEY,
)
from custom_components.gecko.sensor import GeckoCurrentTemperatureSensor, GeckoSensor

SPAMAN = SimpleNamespace(unique_id="spa", spa_name="Test Spa", facade=None)


class FakeSensor(Observable):
    """Stands in for a geckolib sensor."""

    unique_id = "sensor"
    name = "Sensor"
    parent_name = "Test Spa"
    unit_of_measurement = "C"
    device_class = None
    state = 0.0
    is_available = True


class FakeHeater(FakeSensor):
    """Stands in for the geckolib water heater."""

    temperature_unit = "°C"
    current_temperature: float | None = 36.5
    target_temperature = 38.0
    min_temp = 8.0
    max_temp = 41.0


def entry(**options: float) -> SimpleNamespace:
    """Build a stand-in config entry."""
    return SimpleNamespace(options=options)


def test_entity_stops_watching_when_removed() -> None:
    """Each platform reload must leave no observers behind (issue 205)."""
    status = FakeSensor()

    async def reload_platform() -> None:
        entity = GeckoSensor(SPAMAN, entry(), status)
        entity.hass = MagicMock(loop=asyncio.get_running_loop())
        await entity.async_added_to_hass()
        assert status.has_observers
        await entity.async_remove()

    for _ in range(10):
        asyncio.run(reload_platform())

    assert not status.has_observers


def test_current_temperature_is_unknown_while_not_valid() -> None:
    """The sensor stays, with no value, while the pack flags TempNotValid."""
    heater = FakeHeater()
    heater.current_temperature = None

    sensor = GeckoCurrentTemperatureSensor(SPAMAN, entry(), FakeSensor(), heater)

    assert sensor.native_value is None
    assert sensor.native_unit_of_measurement == "°C"
    assert sensor.device_class is SensorDeviceClass.TEMPERATURE


def test_target_limits_narrow_but_never_widen_the_spa_range() -> None:
    """The limit options are clamped to what the spa allows."""
    heater, water_care = FakeHeater(), FakeSensor()

    def limits(**options: float) -> tuple[float, float]:
        climate = GeckoClimate(SPAMAN, entry(**options), heater, water_care)
        return climate.min_temp, climate.max_temp

    assert limits() == (8.0, 41.0)
    assert limits(**{MIN_TARGET_TEMP_KEY: 10, MAX_TARGET_TEMP_KEY: 38}) == (10, 38)
    assert limits(**{MIN_TARGET_TEMP_KEY: 2, MAX_TARGET_TEMP_KEY: 60}) == (8.0, 41.0)


def test_options_flow_rejects_crossed_limits_and_forgets_cleared_ones() -> None:
    """A cleared limit is removed, and min must be below max."""
    flow = GeckoOptionsFlowHandler(
        entry(**{SHOW_PING_KEY: False, MIN_TARGET_TEMP_KEY: 10})
    )

    crossed = {SHOW_PING_KEY: False, MIN_TARGET_TEMP_KEY: 39, MAX_TARGET_TEMP_KEY: 38}
    result = asyncio.run(flow.async_step_user(crossed))
    assert result["errors"] == {"base": "min_above_max"}

    flow._update_options = AsyncMock()  # noqa: SLF001
    asyncio.run(flow.async_step_user({SHOW_PING_KEY: True}))
    assert flow.options == {SHOW_PING_KEY: True}
