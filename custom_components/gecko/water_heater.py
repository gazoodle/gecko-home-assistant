"""Water heater platform for Gecko."""

import logging
from typing import Any

from geckolib import GeckoAsyncFacade, GeckoWaterHeaterAbstract
from homeassistant.components.water_heater import (
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, WATER_HEATER
from .entity import GeckoEntity
from .spa_manager import GeckoSpaManager

_LOGGER = logging.getLogger(__name__)


def _has_water_heater(facade: GeckoAsyncFacade) -> bool:
    """Return True if the spa exposes water heater temperature sensors."""
    heater = facade.water_heater
    return any(
        (
            heater.current_temperature_sensor is not None,
            heater.target_temperature_sensor is not None,
            heater.real_target_temperature_sensor is not None,
        )
    )


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up water heater platform."""
    spaman: GeckoSpaManager = hass.data[DOMAIN][entry.entry_id]
    if spaman.can_use_facade and spaman.facade is not None:
        facade: GeckoAsyncFacade = spaman.facade
        water_heaters = []

        if _has_water_heater(facade):
            water_heaters.append(
                GeckoHAWaterHeater(
                    spaman,
                    entry,
                    facade.water_heater,
                )
            )
        if spaman.facade.mrsteam.is_available:
            water_heaters.append(GeckoHAWaterHeater(spaman, entry, facade.mrsteam))

        async_add_entities(water_heaters)

    spaman.platform_loaded(WATER_HEATER)


class GeckoHAWaterHeater(GeckoEntity, WaterHeaterEntity):
    """Gecko Water Heater class."""

    def __init__(
        self,
        spaman: GeckoSpaManager,
        config_entry: ConfigEntry,
        automation_entity: GeckoWaterHeaterAbstract,
    ) -> None:
        """Initialize Gecko water heater entity."""
        self._attr_supported_features = WaterHeaterEntityFeature.TARGET_TEMPERATURE
        super().__init__(spaman, config_entry, automation_entity)

    @property
    def icon(self) -> str:
        """Return the icon of the water heater."""
        if (
            self.spaman.facade is not None
            and self.spaman.facade.mrsteam.is_available
        ):
            return "mdi:steam"
        return "mdi:hot-tub"

    @property
    def current_operation(self) -> str:
        """The current operation."""
        return self._automation_entity.current_operation

    @property
    def native_temperature_unit(self) -> str:
        """Get the native temperature unit."""
        return self._automation_entity.temperature_unit

    @property
    def native_current_temperature(self) -> float | None:
        """Get the native current temperature."""
        return self._automation_entity.current_temperature

    @property
    def native_target_temperature(self) -> float | None:
        """Get the native target temperature."""
        return self._automation_entity.target_temperature

    @property
    def min_temp(self) -> float:
        """Get the minimum temperature."""
        return self._automation_entity.min_temp

    @property
    def max_temp(self) -> float:
        """Get the maximum temperature."""
        return self._automation_entity.max_temp

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        return {"temperature_valid": self._automation_entity.is_available}

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the target temperature asynchronously."""
        await self._automation_entity.async_set_target_temperature(
            kwargs["temperature"]
        )
