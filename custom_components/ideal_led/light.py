import logging
import voluptuous as vol
from typing import Any, Optional

from .idealled import IDEALLEDInstance, PALETTE_BASIC, PALETTE_MULTICOLOUR
from .const import DOMAIN
from .entity import device_info
from . import protocol

from homeassistant.const import CONF_MAC, STATE_ON, EntityCategory
from homeassistant.exceptions import HomeAssistantError
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.components.light import (
    PLATFORM_SCHEMA,
    ATTR_BRIGHTNESS,
    ATTR_HS_COLOR,
    ATTR_RGB_COLOR,
    ATTR_EFFECT,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)

LOGGER = logging.getLogger(__name__)
PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend({vol.Required(CONF_MAC): cv.string})

PALETTE_NAMES = {
    "a": "Color A",
    "b": "Color B",
    **{key: f"Multicolor {letter}" for key, letter in zip(PALETTE_MULTICOLOUR, "ABCDEFG")},
}

RGB_SCHEMA = vol.All(vol.ExactSequence((cv.byte, cv.byte, cv.byte)), vol.Coerce(tuple))
ITEM_SCHEMA = vol.Schema(
    {
        vol.Optional("position"): cv.positive_int,
        vol.Optional("start"): cv.positive_int,
        vol.Optional("end"): cv.positive_int,
        vol.Required("rgb"): RGB_SCHEMA,
    }
)
ITEMS_SCHEMA = vol.All(cv.ensure_list, [ITEM_SCHEMA])
SCENE_SCHEMA = vol.Schema(
    {
        vol.Optional("effect"): cv.string,
        vol.Optional("rgb"): RGB_SCHEMA,
        vol.Optional("colors"): vol.All(cv.ensure_list, [RGB_SCHEMA]),
        vol.Optional("drawing"): ITEMS_SCHEMA,
        vol.Optional("speed"): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
        vol.Optional("reverse"): cv.boolean,
    }
)


async def async_setup_entry(hass, config_entry, async_add_devices):
    instance = hass.data[DOMAIN][config_entry.entry_id]
    # Don't fail setup if initial update fails - this can happen at HA startup
    # when Bluetooth proxies aren't fully ready yet. The entity will always
    # report as available so users can attempt to control it, and the actual
    # BLE connection will be made on-demand when a command is issued.
    try:
        await instance.update()
    except Exception as err:
        LOGGER.warning(
            "Initial connection to %s failed (%s), will retry on first command",
            config_entry.data.get("name", "unknown"),
            err
        )
    name = config_entry.data["name"]
    async_add_devices(
        [IDEALLEDLight(instance, name, config_entry.entry_id)]
        + [
            IDEALLEDPaletteLight(instance, name, key)
            for key in PALETTE_BASIC + PALETTE_MULTICOLOUR
        ]
    )

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        "draw", {vol.Required("items"): ITEMS_SCHEMA}, _service(lambda i, d: i.draw(d["items"]))
    )
    platform.async_register_entity_service(
        "fill", {vol.Required("rgb"): RGB_SCHEMA}, _service(lambda i, d: i.fill(d["rgb"]))
    )
    platform.async_register_entity_service(
        "upload_drawing",
        {vol.Required("items"): ITEMS_SCHEMA},
        _service(lambda i, d: i.upload_drawing(d["items"])),
    )
    platform.async_register_entity_service(
        "upload_scene_cycle",
        {
            vol.Required("interval"): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            vol.Required("scenes"): vol.All(
                cv.ensure_list, vol.Length(min=1, max=protocol.MAX_SCENES), [SCENE_SCHEMA]
            ),
        },
        _service(lambda i, d: i.upload_scene_cycle(d["interval"], d["scenes"])),
    )


def _service(action):
    """Wrap an instance call as an entity service for the main light."""

    async def handler(entity, call) -> None:
        if not isinstance(entity, IDEALLEDLight):
            raise HomeAssistantError(f"{entity.entity_id} is not an iDeal LED main light")
        try:
            await action(entity._instance, call.data)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        entity.async_write_ha_state()

    return handler


class IDEALLEDLight(LightEntity, RestoreEntity):
    def __init__(
        self, idealledinstance: IDEALLEDInstance, name: str, entry_id: str
    ) -> None:
        self._instance = idealledinstance
        self._entry_id = entry_id
        self._attr_supported_color_modes = {ColorMode.HS}
        self._attr_color_mode = ColorMode.HS
        self._attr_supported_features = LightEntityFeature.EFFECT
        self._attr_name = name
        self._attr_unique_id = self._instance.mac
        self._instance.local_callback = self.light_local_callback

    async def async_added_to_hass(self) -> None:
        """Restore the last known state; the controller cannot be asked for it."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is None:
            return
        instance = self._instance
        instance._is_on = last.state == STATE_ON
        if (brightness := last.attributes.get(ATTR_BRIGHTNESS)) is not None:
            instance._brightness = brightness
        if (hs_color := last.attributes.get(ATTR_HS_COLOR)) is not None:
            instance._hs_color = tuple(hs_color)
        if last.attributes.get(ATTR_EFFECT) in instance.effect_list:
            instance._effect = last.attributes[ATTR_EFFECT]

    @property
    def available(self):
        # Always report as available so users can attempt to control the light.
        # The actual connection happens on command, which will succeed once
        # Bluetooth is ready. This avoids the chicken-and-egg problem where
        # an "unavailable" entity can't be controlled to trigger a connection.
        return True

    @property
    def brightness(self):
        return self._instance.brightness

    @property
    def is_on(self) -> Optional[bool]:
        return self._instance.is_on

    @property
    def effect_list(self):
        return self._instance.effect_list

    @property
    def effect(self):
        return self._instance._effect

    @property
    def hs_color(self):
        """Return the hs color value."""
        return self._instance.hs_color

    @property
    def firmware_version(self):
        return self._instance.firmware_version

    @property
    def device_info(self):
        """Return device info."""
        info = device_info(self._instance)
        info["name"] = self.name
        return info

    @property
    def should_poll(self):
        return False

    async def async_turn_on(self, **kwargs: Any) -> None:
        LOGGER.info("Turn on called.  kwargs: "+str(kwargs))
        if not self.is_on:
            await self._instance.turn_on()

        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if ATTR_EFFECT in kwargs:
            await self._instance.set_effect(
                kwargs[ATTR_EFFECT],
                brightness if brightness is not None else self._instance._brightness,
            )
        elif ATTR_HS_COLOR in kwargs:
            await self._instance.set_rgb_color(
                kwargs[ATTR_HS_COLOR],
                brightness if brightness is not None else self._instance._brightness,
            )
        elif brightness is not None:
            await self._instance.set_brightness(brightness)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._instance.turn_off()
        self.async_write_ha_state()

    async def async_update(self) -> None:
        LOGGER.debug("async update called")
        await self._instance.update()
        self.async_write_ha_state()

    def light_local_callback(self):
        self.async_write_ha_state()

    async def update_ha_state(self) -> None:
        await self._instance.update()
        self.async_write_ha_state()


class IDEALLEDPaletteLight(LightEntity, RestoreEntity):
    """A colour picker for one palette slot.  It does not light anything itself.

    Color A / B feed the Basic effects and are always on.  Multicolor A..G feed
    the Multicolour effects; the ones that are on are sent, in order.
    """

    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_color_mode = ColorMode.RGB
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:palette"
    _attr_should_poll = False

    def __init__(self, instance: IDEALLEDInstance, name: str, key: str) -> None:
        self._instance = instance
        self._key = key
        self._always_on = key in PALETTE_BASIC
        self._attr_name = f"{name} {PALETTE_NAMES[key]}"
        self._attr_unique_id = f"{instance.mac}_palette_{key}"
        self._attr_rgb_color = instance.palette(key)[0]
        self._attr_brightness = 255
        self._attr_is_on = True

    @property
    def device_info(self):
        return device_info(self._instance)

    @property
    def extra_state_attributes(self):
        # HA drops colour and brightness from the state while a light is off,
        # so keep our own copies for restoring.
        return {
            "palette_rgb": list(self._attr_rgb_color),
            "palette_brightness": self._attr_brightness,
        }

    def _effective_rgb(self) -> tuple[int, int, int]:
        return tuple(round(c * self._attr_brightness / 255) for c in self._attr_rgb_color)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            if not self._always_on:
                self._attr_is_on = last.state == STATE_ON
            if (rgb := last.attributes.get("palette_rgb")) is not None:
                self._attr_rgb_color = tuple(rgb)
            if (brightness := last.attributes.get("palette_brightness")) is not None:
                self._attr_brightness = brightness
        self._instance.restore_palette(self._key, self._effective_rgb(), self._attr_is_on)

    async def _push(self) -> None:
        await self._instance.set_palette(self._key, self._effective_rgb(), self._attr_is_on)
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._attr_is_on = True
        if ATTR_RGB_COLOR in kwargs:
            self._attr_rgb_color = tuple(kwargs[ATTR_RGB_COLOR])
        if ATTR_BRIGHTNESS in kwargs:
            self._attr_brightness = kwargs[ATTR_BRIGHTNESS]
        await self._push()

    async def async_turn_off(self, **kwargs: Any) -> None:
        if self._always_on:
            return
        self._attr_is_on = False
        await self._push()
