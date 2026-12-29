"""Entity tests that need neither a spa nor a running Home Assistant."""

import asyncio
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from geckolib import GeckoReminderType, Observable
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.util import dt as dt_util

from custom_components.gecko import async_reload_entry
from custom_components.gecko.climate import GeckoClimate
from custom_components.gecko.config_flow import GeckoOptionsFlowHandler
from custom_components.gecko.const import (
    MAX_TARGET_TEMP_KEY,
    MIN_TARGET_TEMP_KEY,
    SHOW_PING_KEY,
)
from custom_components.gecko.date import GeckoReminderDate
from custom_components.gecko.sensor import (
    GeckoCurrentTemperatureSensor,
    GeckoReminderSensor,
    GeckoSensor,
)
from custom_components.gecko.water_heater import GeckoHAWaterHeater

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


def test_entity_can_be_removed_after_the_library_cleared_its_observers() -> None:
    """
    Removal must finish when geckolib has already dropped the observers.

    geckolib calls unwatch_all on every device when it tears a facade down,
    which is before Home Assistant removes the entities. A removal that raised
    left the old state behind, and the entities made after the reconnection
    were then refused as duplicates.
    """
    status = FakeSensor()

    async def remove_after_teardown() -> None:
        entity = GeckoSensor(SPAMAN, entry(), status)
        entity.hass = MagicMock(loop=asyncio.get_running_loop())
        await entity.async_added_to_hass()
        status.unwatch_all()
        await entity.async_remove()

    asyncio.run(remove_after_teardown())


def test_current_temperature_is_unknown_while_not_valid() -> None:
    """The sensor stays, with no value, while the pack flags TempNotValid."""
    heater = FakeHeater()
    heater.current_temperature = None

    sensor = GeckoCurrentTemperatureSensor(SPAMAN, entry(), FakeSensor(), heater)

    assert sensor.native_value is None
    assert sensor.native_unit_of_measurement == "°C"
    assert sensor.device_class is SensorDeviceClass.TEMPERATURE

    # The climate and water heater entities read the same value.
    climate = GeckoClimate(SPAMAN, entry(), heater, FakeSensor())
    water_heater = GeckoHAWaterHeater(SPAMAN, entry(), heater)
    assert climate.native_current_temperature is None
    assert water_heater.native_current_temperature is None


def test_text_sensor_with_no_unit_passes_through_unchanged() -> None:
    """The Onzen start and duration are strings such as 06:00, with no unit."""
    onzen_start = FakeSensor()
    onzen_start.state = "06:00"
    onzen_start.unit_of_measurement = None

    sensor = GeckoSensor(SPAMAN, entry(), onzen_start)

    assert sensor.native_unit_of_measurement is None
    assert sensor.device_class is None
    # Home Assistant rejects a non-numeric state on a sensor that has a unit
    # or a numeric device class, so ask it for the state it would record.
    assert sensor.state == "06:00"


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


@pytest.mark.parametrize(
    ("utc_offset", "hour", "minute"),
    [
        (2, 0, 5),  # the UTC date is still the day before
        (-8, 10, 0),  # the UTC date is the same
        (-8, 20, 0),  # the UTC date is already the day after
    ],
)
def test_reminders_count_from_the_local_date(
    utc_offset: int, hour: int, minute: int
) -> None:
    """A reminder is due on the same local date whatever the time zone."""
    manager = MagicMock(set_reminder=AsyncMock())
    manager.get_reminder.return_value = SimpleNamespace(days=1)
    spaman = SimpleNamespace(
        unique_id="spa",
        spa_name="Test Spa",
        facade=SimpleNamespace(reminders_manager=manager),
    )
    reminder_type = GeckoReminderType.RINSE_FILTER
    due_date = GeckoReminderDate(spaman, entry(), reminder_type)
    due_sensor = GeckoReminderSensor(spaman, entry(), reminder_type)

    local = timezone(timedelta(hours=utc_offset))
    now = datetime(2026, 10, 19, hour, minute, tzinfo=local)
    with (
        patch.object(dt_util, "DEFAULT_TIME_ZONE", local),
        patch.object(dt_util, "now", return_value=now),
    ):
        assert due_date.native_value.date() == date(2026, 10, 20)
        assert due_sensor.native_value == datetime(2026, 10, 20, tzinfo=local)
        asyncio.run(due_date.async_set_value(date(2026, 10, 20)))

    manager.set_reminder.assert_awaited_once_with(reminder_type, 1)


def test_reload_goes_through_home_assistant_so_the_listener_is_removed() -> None:
    """Issue 269: a hand-made unload and setup left the update listener behind."""
    hass = MagicMock()
    hass.config_entries.async_reload = AsyncMock()
    entry = SimpleNamespace(entry_id="entry")

    asyncio.run(async_reload_entry(hass, entry))

    hass.config_entries.async_reload.assert_awaited_once_with("entry")
