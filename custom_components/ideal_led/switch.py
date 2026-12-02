"""Switch platform for ideal_led integration."""
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN
from .entity import device_info
from .idealled import IDEALLEDInstance


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    instance = hass.data[DOMAIN][config_entry.entry_id]
    async_add_entities([IDEALLEDReverseSwitch(instance, config_entry.data["name"])])


class IDEALLEDReverseSwitch(SwitchEntity, RestoreEntity):
    """Reverse the direction of animated effects."""

    _attr_icon = "mdi:swap-horizontal"
    _attr_should_poll = False

    def __init__(self, instance: IDEALLEDInstance, name: str) -> None:
        self._instance = instance
        self._attr_name = f"{name} Reverse"
        self._attr_unique_id = f"{instance.mac}_reverse"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            self._instance._reverse = last.state == STATE_ON

    @property
    def device_info(self):
        return device_info(self._instance)

    @property
    def is_on(self) -> bool:
        return self._instance.reverse

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._instance.set_reverse(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._instance.set_reverse(False)
        self.async_write_ha_state()
