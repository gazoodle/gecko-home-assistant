"""GeckoEntity class."""

import logging
from contextlib import suppress
from typing import Any

from geckolib import GeckoAutomationBase, Observable
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, MAX_TARGET_TEMP_KEY, MIN_TARGET_TEMP_KEY
from .spa_manager import GeckoSpaManager

_LOGGER = logging.getLogger(__name__)


class GeckoEntityBase(Entity):
    """Base for all Gecko entities."""

    def __init__(
        self,
        spaman: GeckoSpaManager,
        config_entry: ConfigEntry,
        unique_id: str,
        name: str,
        parent_name: str,
    ) -> None:
        """Initialize the entity class."""
        self.spaman = spaman
        self.config_entry = config_entry
        self._unique_id = unique_id
        self._name = name
        self._parent_name = parent_name
        self._entity_category: str | None = None
        self._watched: list[Observable] = []
        _LOGGER.info("Setup entity %r", self)

    def _watch(self, observable: Observable) -> None:
        """Ask for change notifications from a geckolib observable."""
        if observable not in self._watched:
            self._watched.append(observable)

    async def async_added_to_hass(self) -> None:
        """Start watching, and stop again when Home Assistant removes the entity."""
        await super().async_added_to_hass()

        # Some observables (the status and ping sensors) outlive the platforms,
        # which are reloaded on every connection state change. An entity that
        # stayed in their observer lists would never be freed, so the watch is
        # tied to the entity's time in Home Assistant.
        for observable in self._watched:
            observable.watch(self._on_change)
            self.async_on_remove(lambda o=observable: self._unwatch(o))

    def _unwatch(self, observable: Observable) -> None:
        """Stop watching, whether or not geckolib has already dropped us."""
        # geckolib calls unwatch_all on every device when it tears a facade
        # down, which is before Home Assistant removes the entities. unwatch
        # raises if the observer has gone, and an exception here stops the
        # removal half way: the old state stays, and the entities made after
        # the reconnection are refused as duplicates.
        with suppress(ValueError):
            observable.unwatch(self._on_change)

    def _on_change(self, _sender: Any, _old_value: Any, _new_value: Any) -> None:
        """Notify HA of the change."""
        if self.hass is not None:
            self.async_schedule_update_ha_state(force_refresh=True)

    @property
    def unique_id(self) -> str:
        """Return a unique ID to use for this entity."""
        return self._unique_id

    @property
    def name(self) -> str:
        """Return the name of the entity."""
        return f"{self._parent_name}: {self._name}"

    @property
    def device_info(self) -> DeviceInfo | None:
        """Get device information."""
        facade = self.spaman.facade
        if facade is None:
            return DeviceInfo(
                identifiers={(DOMAIN, self.spaman.unique_id)},
                name=self.spaman.spa_name,
                manufacturer="Gecko Alliance",
            )
        return DeviceInfo(
            identifiers={(DOMAIN, self.spaman.unique_id)},
            name=self.spaman.spa_name,
            manufacturer="Gecko Alliance",
            model=f"{facade.spa.pack} {facade.spa.version}",
            sw_version=(
                f"SpaPack:v{facade.spa.revision} "
                f"Config:{facade.spa.config_version} "
                f"Log:{facade.spa.log_version}"
            ),
            hw_version=(
                f"EN:{facade.spa.intouch_version_en} CO:{facade.spa.intouch_version_co}"
            ),
        )

    @property
    def entity_category(self) -> str | None:
        """Return the entity category."""
        return self._entity_category

    @property
    def extra_state_attributes(self) -> str | None:
        """Return the extra state attributes."""
        return None

    @property
    def should_poll(self) -> bool:
        """Return false as we're a push model."""
        return False

    def __repr__(self) -> str:
        """Return a unique name."""
        return f"{self._name}/{self._unique_id}"


class GeckoEntity(GeckoEntityBase):
    """Entity base of Gecko items."""

    def __init__(
        self,
        spaman: GeckoSpaManager,
        config_entry: ConfigEntry,
        automation_entity: GeckoAutomationBase,
        entity_category: EntityCategory | None = None,
    ) -> None:
        """Initialize a gecko entity."""
        super().__init__(
            spaman,
            config_entry,
            automation_entity.unique_id,
            automation_entity.name,
            automation_entity.parent_name,
        )
        self._automation_entity = automation_entity
        if isinstance(automation_entity, Observable):
            self._watch(automation_entity)
        if entity_category is not None:
            self._entity_category = entity_category


class GeckoTemperatureControl:
    """
    Temperature members shared by the climate and water heater entities.

    List it before GeckoEntity so these win over the Home Assistant defaults.
    """

    _automation_entity: Any
    config_entry: ConfigEntry

    @property
    def native_temperature_unit(self) -> str:
        """Get the temperature unit of the spa."""
        return self._automation_entity.temperature_unit

    @property
    def native_current_temperature(self) -> float | None:
        """Get the current temperature, None while the spa can't vouch for it."""
        return self._automation_entity.current_temperature

    @property
    def native_target_temperature(self) -> float | None:
        """Get the target temperature."""
        return self._automation_entity.target_temperature

    @property
    def min_temp(self) -> float:
        """Get the minimum temperature, raised by the option if it is set."""
        return max(
            self._automation_entity.min_temp,
            self.config_entry.options.get(MIN_TARGET_TEMP_KEY, float("-inf")),
        )

    @property
    def max_temp(self) -> float:
        """Get the maximum temperature, lowered by the option if it is set."""
        return min(
            self._automation_entity.max_temp,
            self.config_entry.options.get(MAX_TARGET_TEMP_KEY, float("inf")),
        )

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the target temperature asynchronously."""
        await self._automation_entity.async_set_target_temperature(
            kwargs["temperature"]
        )
