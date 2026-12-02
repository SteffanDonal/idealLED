"""Shared entity helpers."""
from homeassistant.helpers import device_registry
from homeassistant.helpers.entity import DeviceInfo

from .const import DOMAIN
from .idealled import IDEALLEDInstance


def device_info(instance: IDEALLEDInstance) -> DeviceInfo:
    """Device info without a name: the main light entity names the device.

    instance.name falls back to "IDL-xxxx" when the device was not seen at
    startup, which renamed the device in the registry (issue #51).
    """
    info = DeviceInfo(
        identifiers={(DOMAIN, instance.mac)},
        connections={(device_registry.CONNECTION_NETWORK_MAC, instance.mac)},
        model=instance._model,
        sw_version=instance.firmware_version,
    )
    # Only set when known, so a missing advert never blanks the device page
    if instance.advert_device_type:
        info["hw_version"] = instance.advert_device_type
    return info
