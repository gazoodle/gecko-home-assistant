"""Sensor platform for Gecko."""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from geckolib import GeckoAutomationBase, GeckoErrorSensor, GeckoReminderType
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SENSOR
from .entity import GeckoEntity, GeckoEntityBase
from .spa_manager import GeckoSpaManager

_LOGGER = logging.getLogger(__name__)

_TEMP_UNIT_MAP: dict[str, str] = {
    "C": UnitOfTemperature.CELSIUS,
    "c": UnitOfTemperature.CELSIUS,
    "°C": UnitOfTemperature.CELSIUS,
    "F": UnitOfTemperature.FAHRENHEIT,
    "f": UnitOfTemperature.FAHRENHEIT,
    "°F": UnitOfTemperature.FAHRENHEIT,
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up sensor platform."""
    spaman: GeckoSpaManager = hass.data[DOMAIN][entry.entry_id]
    sensors: list = []
    if spaman.status_sensor is not None:
        sensors.append(
            GeckoSensor(spaman, entry, spaman.status_sensor, EntityCategory.DIAGNOSTIC)
        )
    if spaman.show_ping_sensor and spaman.ping_sensor is not None:
        sensors.append(
            GeckoSensor(spaman, entry, spaman.ping_sensor, EntityCategory.DIAGNOSTIC)
        )
    if spaman.last_data_sensor is not None:
        sensors.append(
            GeckoSensor(
                spaman, entry, spaman.last_data_sensor, EntityCategory.DIAGNOSTIC
            )
        )
    if spaman.radio_sensor is not None:
        sensors.append(
            GeckoSensor(
                spaman,
                entry,
                spaman.radio_sensor,
                EntityCategory.DIAGNOSTIC,
                SensorStateClass.MEASUREMENT,
            )
        )
    if spaman.channel_sensor is not None:
        sensors.append(
            GeckoSensor(spaman, entry, spaman.channel_sensor, EntityCategory.DIAGNOSTIC)
        )
    if spaman.can_use_facade and spaman.facade is not None:
        if spaman.facade.water_heater.current_temperature_sensor is not None:
            sensors.append(
                GeckoCurrentTemperatureSensor(
                    spaman,
                    entry,
                    spaman.facade.water_heater.current_temperature_sensor,
                    spaman.facade.water_heater,
                )
            )
        if spaman.facade.water_heater.target_temperature_sensor is not None:
            sensors.append(
                GeckoTemperatureSensor(
                    spaman, entry, spaman.facade.water_heater.target_temperature_sensor
                )
            )
        if spaman.facade.water_heater.real_target_temperature_sensor is not None:
            sensors.append(
                GeckoTemperatureSensor(
                    spaman,
                    entry,
                    spaman.facade.water_heater.real_target_temperature_sensor,
                )
            )
        sensors.extend(
            GeckoSensor(spaman, entry, sensor) for sensor in spaman.facade.sensors
        )
        if spaman.facade.reminders_manager.is_available:
            sensors.extend(
                GeckoReminderSensor(spaman, entry, reminder.reminder_type)
                for reminder in spaman.facade.reminders_manager.reminders
            )
        sensors.append(GeckoErrorTextSensor(spaman, entry, spaman.facade.error_sensor))
        if spaman.facade.mrsteam.is_available:
            sensors.append(
                GeckoSensor(spaman, entry, spaman.facade.mrsteam.remaining_runtime)
            )
    async_add_entities(sensors)
    spaman.platform_loaded(SENSOR)


class GeckoSensor(GeckoEntity, SensorEntity):
    """Gecko Sensor class."""

    def __init__(
        self,
        spaman: GeckoSpaManager,
        config_entry: ConfigEntry,
        automation_entity: GeckoAutomationBase,
        entity_category: EntityCategory | None = None,
        state_class: SensorStateClass | None = None,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(spaman, config_entry, automation_entity, entity_category)
        if state_class is not None:
            self._attr_state_class = state_class

    @property
    def native_value(self) -> Any:
        """Return the native value of the sensor."""
        return self._automation_entity.state

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Return the unit of measurement."""
        return self._automation_entity.unit_of_measurement

    @property
    def device_class(self) -> str | None:
        """Return the device class of the sensor."""
        return self._automation_entity.device_class


class GeckoTemperatureSensor(GeckoSensor):
    """Gecko temperature sensor with normalized units and statistics."""

    def __init__(
        self,
        spaman: GeckoSpaManager,
        config_entry: ConfigEntry,
        automation_entity: GeckoAutomationBase,
        entity_category: EntityCategory | None = None,
    ) -> None:
        """Initialize the temperature sensor."""
        super().__init__(
            spaman,
            config_entry,
            automation_entity,
            entity_category,
            SensorStateClass.MEASUREMENT,
        )

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Return the normalized HA temperature unit."""
        raw_unit = self._automation_entity.unit_of_measurement
        if raw_unit is None:
            return None
        return _TEMP_UNIT_MAP.get(raw_unit, raw_unit)

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return temperature device class."""
        return SensorDeviceClass.TEMPERATURE


class GeckoReminderSensor(GeckoEntityBase, SensorEntity):
    """Gecko reminder sensor class."""

    def __init__(
        self,
        spaman: GeckoSpaManager,
        config_entry: ConfigEntry,
        reminder_type: GeckoReminderType,
    ) -> None:
        """Initialize the reminder sensor."""
        super().__init__(
            spaman,
            config_entry,
            f"{spaman.unique_id}-{GeckoReminderType.to_string(reminder_type)}",
            f"{GeckoReminderSensor.type_to_name(reminder_type)} due",
            spaman.spa_name,
        )
        self._reminder_type = reminder_type
        self._watch(self.spaman.facade.reminders_manager, self._on_change)

    @property
    def native_value(self) -> datetime | None:
        """Get the sensor native value."""
        if self.spaman.facade is None:
            return None
        reminder = self.spaman.facade.reminders_manager.get_reminder(
            self._reminder_type
        )
        if reminder is None:
            return None
        today = datetime.now(tz=UTC).date()
        midnight = datetime(today.year, today.month, today.day, 0, 0, 0, 0, UTC)
        return midnight + timedelta(reminder.days)

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Get native unit of measurement."""
        return None

    @property
    def device_class(self) -> str:
        """Get device class."""
        return "timestamp"

    @property
    def icon(self) -> str:
        """Get icon."""
        return "mdi:reminder"

    @staticmethod
    def type_to_name(thetype: GeckoReminderType) -> str:  # noqa: PLR0911
        """Convert type to name."""
        # This should go via strings.json at some point
        if thetype == GeckoReminderType.RINSE_FILTER:
            return "Rinse filter"
        if thetype == GeckoReminderType.CLEAN_FILTER:
            return "Clean filter"
        if thetype == GeckoReminderType.CHANGE_WATER:
            return "Change water"
        if thetype == GeckoReminderType.CHECK_SPA:
            return "Check Spa"
        if thetype == GeckoReminderType.CHANGE_OZONATOR:
            return "Change Ozonator"
        if thetype == GeckoReminderType.CHANGE_VISION_CARTRIDGE:
            return "Change Vision cartridge"
        return "Unknown"

    def _on_change(self, _sender: Any, _old_value: Any, _new_value: Any) -> None:
        """Notify HA of the change."""
        if self.hass is not None:
            self.async_schedule_update_ha_state(force_refresh=True)


class GeckoErrorTextSensor(GeckoEntityBase, SensorEntity):
    """Gecko text error sensor class."""

    def __init__(
        self,
        spaman: GeckoSpaManager,
        config_entry: ConfigEntry,
        error_sensor: GeckoErrorSensor,
    ) -> None:
        """Initialize the error text sensor."""
        super().__init__(
            spaman,
            config_entry,
            f"{spaman.unique_id}-ERR",
            "Error(s)",
            spaman.spa_name,
        )
        self._error_sensor = error_sensor
        self._watch(self._error_sensor, self._on_change)
        self._entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> str | None:
        """Get native value."""
        if self.spaman.facade is None:
            return None
        return self._error_sensor.state

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Get unit of measurement."""
        return None

    @property
    def icon(self) -> str:
        """Get icon."""
        return "mdi:alert"

    def _on_change(self, _sender: Any, _old_value: Any, _new_value: Any) -> None:
        """Notify HA of the change."""
        if self.hass is not None:
            self.async_schedule_update_ha_state(force_refresh=True)


class GeckoCurrentTemperatureSensor(GeckoTemperatureSensor):
    """Current temperature sensor."""

    def __init__(
        self,
        spaman: GeckoSpaManager,
        config_entry: ConfigEntry,
        automation_entity: GeckoAutomationBase,
        valid_entity: GeckoAutomationBase,
        entity_category: EntityCategory | None = None,
    ) -> None:
        """Initialize the current temp sensor."""
        super().__init__(spaman, config_entry, automation_entity, entity_category)
        self.valid_entity = valid_entity
        self._watch(self.valid_entity, self._on_change)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        return {"temperature_valid": self.valid_entity.is_available}
