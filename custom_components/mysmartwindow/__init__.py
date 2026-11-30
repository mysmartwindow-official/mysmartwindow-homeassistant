"""The MySmartWindow integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN, PLATFORMS
from .helpers import iter_windows, window_title

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up MySmartWindow from a config entry."""
    buildings = entry.data.get("devices", [])
    windows = list(iter_windows(buildings))
    _LOGGER.debug("Loaded %d windows from the config entry", len(windows))

    device_registry = dr.async_get(hass)
    current = set()
    for _home, room_name, window in windows:
        window_id = window["Id_Window"]
        current.add((DOMAIN, window_id))
        device_registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, window_id)},
            manufacturer="MySmartWindow",
            model="Smart Window",
            name=window_title(room_name, window),
        )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    _async_remove_stale_devices(hass, entry, current)
    return True


def _async_remove_stale_devices(
    hass: HomeAssistant, entry: ConfigEntry, current: set[tuple[str, str]]
) -> None:
    """Remove devices that older versions created by name or by IP-op.

    Up to 1.0.5 the platforms also registered one device per window name and
    one device per sensor. Entities now attach to the window device, so those
    leftovers are empty and can be removed.
    """
    device_registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        if device.identifiers & current:
            continue
        _LOGGER.debug("Removing stale device %s", device.name)
        device_registry.async_remove_device(device.id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
