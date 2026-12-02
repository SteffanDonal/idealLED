"""Number platform for ideal_led integration."""
import logging
from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import device_info
from .idealled import IDEALLEDInstance

LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the number platform."""
    instance = hass.data[DOMAIN][config_entry.entry_id]
    async_add_entities(
        [
            IDEALLEDSpeedSlider(instance, "Effect Speed", config_entry.entry_id),
            IDEALLEDMicSensitivity(instance, config_entry.data["name"]),
        ]
    )


class IDEALLEDSpeedSlider(RestoreNumber):
    """Representation of an IDEAL LED effect speed slider."""

    def __init__(
        self, instance: IDEALLEDInstance, name: str, entry_id: str
    ) -> None:
        """Initialize the speed slider."""
        self._instance = instance
        self._entry_id = entry_id
        self._attr_name = f"{instance.name} {name}"
        self._attr_unique_id = f"{instance.mac}_effect_speed"
        self._attr_native_min_value = 1
        self._attr_native_max_value = 100
        self._attr_native_step = 1
        self._attr_mode = NumberMode.SLIDER
        self._attr_icon = "mdi:speedometer"

        # Register callback for updates from the device
        self._instance.speed_local_callback = self.speed_local_callback

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            self._instance._effect_speed = max(1, min(100, int(last.native_value)))

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return device_info(self._instance)

    @property
    def native_value(self) -> float:
        """Return the current effect speed."""
        return self._instance._effect_speed

    async def async_set_native_value(self, value: float) -> None:
        """Set the effect speed."""
        LOGGER.debug(f"Setting effect speed to {int(value)}")
        await self._instance.set_effect_speed(int(value))
        self.async_write_ha_state()

    @callback
    def speed_local_callback(self) -> None:
        """Handle updates from the device."""
        self.async_write_ha_state()


class IDEALLEDMicSensitivity(RestoreNumber):
    """Sensitivity of the controller's microphone, for the Microphone effects."""

    _attr_native_min_value = 10
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER
    _attr_icon = "mdi:microphone"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, instance: IDEALLEDInstance, name: str) -> None:
        self._instance = instance
        self._attr_name = f"{name} Microphone sensitivity"
        self._attr_unique_id = f"{instance.mac}_mic_sensitivity"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            self._instance._mic_sensitivity = max(10, min(100, int(last.native_value)))

    @property
    def device_info(self) -> DeviceInfo:
        return device_info(self._instance)

    @property
    def native_value(self) -> float:
        return self._instance.mic_sensitivity

    async def async_set_native_value(self, value: float) -> None:
        await self._instance.set_mic_sensitivity(int(value))
        self.async_write_ha_state()
