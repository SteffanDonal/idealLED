"""Button platform for ideal_led integration."""
from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import device_info
from .idealled import IDEALLEDInstance


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    instance = hass.data[DOMAIN][config_entry.entry_id]
    async_add_entities([IDEALLEDLocateButton(instance, config_entry.data["name"])])


class IDEALLEDLocateButton(ButtonEntity):
    """Make the string show its locate pattern."""

    _attr_icon = "mdi:crosshairs-gps"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, instance: IDEALLEDInstance, name: str) -> None:
        self._instance = instance
        self._attr_name = f"{name} Locate"
        self._attr_unique_id = f"{instance.mac}_locate"

    @property
    def device_info(self):
        return device_info(self._instance)

    async def async_press(self) -> None:
        await self._instance.locate()
