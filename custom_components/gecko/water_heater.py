"""Water heater platform for Gecko."""

import logging

from geckolib import GeckoAsyncFacade, GeckoWaterHeaterAbstract
from homeassistant.components.water_heater import (
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, WATER_HEATER
from .entity import GeckoEntity, GeckoTemperatureControl
from .spa_manager import GeckoSpaManager

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up climate platform."""
    spaman: GeckoSpaManager = hass.data[DOMAIN][entry.entry_id]
    if spaman.facade is not None:
        facade: GeckoAsyncFacade = spaman.facade
        water_heaters = []

        if spaman.facade.water_heater.is_available:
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


class GeckoHAWaterHeater(GeckoTemperatureControl, GeckoEntity, WaterHeaterEntity):
    """Gecko Water Heater class."""

    def __init__(
        self,
        spaman: GeckoSpaManager,
        config_entry: ConfigEntry,
        automation_entity: GeckoWaterHeaterAbstract,
    ) -> None:
        """Initialize Gecko climate entity."""
        self._attr_supported_features = WaterHeaterEntityFeature.TARGET_TEMPERATURE
        super().__init__(spaman, config_entry, automation_entity)

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        if self.spaman.facade.mrsteam.is_available:
            return "mdi:steam"
        return "mdi:hot-tub"

    @property
    def current_operation(self) -> str:
        """The current operation."""
        return self._automation_entity.current_operation
