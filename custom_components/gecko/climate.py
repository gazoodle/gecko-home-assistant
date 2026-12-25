"""Climate platform for Gecko."""

import logging

from geckolib import GeckoAsyncFacade, GeckoWaterCare, GeckoWaterHeater
from homeassistant.components.climate import ClimateEntity
from homeassistant.components.climate.const import (
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CLIMATE, DOMAIN
from .entity import GeckoEntity, GeckoTemperatureControl
from .spa_manager import GeckoSpaManager

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up climate platform."""
    spaman: GeckoSpaManager = hass.data[DOMAIN][entry.entry_id]
    if spaman.facade is not None and spaman.facade.water_heater.is_available:
        facade: GeckoAsyncFacade = spaman.facade
        async_add_entities(
            [
                GeckoClimate(
                    spaman,
                    entry,
                    facade.water_heater,
                    facade.water_care,
                )
            ]
        )
    spaman.platform_loaded(CLIMATE)


class GeckoClimate(GeckoTemperatureControl, GeckoEntity, ClimateEntity):
    """Gecko Climate class."""

    def __init__(
        self,
        spaman: GeckoSpaManager,
        config_entry: ConfigEntry,
        automation_entity: GeckoWaterHeater,
        water_care: GeckoWaterCare,
    ) -> None:
        """Initialize Gecko climate entity."""
        self._attr_hvac_modes = [HVACMode.AUTO]
        self._attr_hvac_mode = HVACMode.AUTO
        self._attr_supported_features = (
            ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.PRESET_MODE
        )
        super().__init__(spaman, config_entry, automation_entity)
        self._water_care = water_care
        if self._water_care.is_available:
            self._watch(self._water_care)

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:hot-tub"

    @property
    def hvac_action(self) -> str:
        """The current HVAC action."""
        # I happen to know that the operation modes match HA's modes but
        # they are proper cased, so we just move to lower ...
        return self._automation_entity.current_operation.lower()

    @property
    def preset_modes(self) -> list[str] | None:
        """List the water care modes."""
        return self._water_care.modes

    @property
    def preset_mode(self) -> str | None:
        """Get the current preset mode."""
        if self._water_care.mode is None:
            return "Waiting..."
        return self._water_care.modes[self._water_care.mode]

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set the preset mode asynchronously."""
        await self._water_care.async_set_mode(preset_mode)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Fake function to set HVAC mode."""
