"""The MySmartWindow integration."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .cloud import CannotConnect, InvalidToken, async_fetch_buildings
from .const import DOMAIN, PLATFORMS, SENSOR_OPS, STARTUP_CLOUD_TIMEOUT
from .helpers import iter_windows, window_title
from .protocol import reset_state

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up MySmartWindow from a config entry."""
    stored = entry.data.get("devices", [])
    buildings = await _async_refresh_buildings(hass, entry, stored)

    await _async_migrate_sensor_unique_ids(hass, entry, stored, buildings)

    windows = list(iter_windows(buildings))
    _LOGGER.debug("Setting up %d windows", len(windows))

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


async def _async_refresh_buildings(
    hass: HomeAssistant, entry: ConfigEntry, stored: list[Any]
) -> list[Any]:
    """Fetch fresh IPs/tokens from the cloud, falling back to stored data.

    Up to 1.0.5 the data was frozen at setup, so a new device IP (DHCP) or a
    new home token silently broke the integration until it was re-added.
    """
    token = entry.data.get("cloud_token")
    if not token:
        return stored
    try:
        fresh = await async_fetch_buildings(hass, token, STARTUP_CLOUD_TIMEOUT)
    except InvalidToken:
        _LOGGER.warning(
            "The MySmartWindow access token is no longer valid; using the data "
            "saved at setup. If devices stop responding, remove and add the "
            "integration again with a new token"
        )
        return stored
    except CannotConnect:
        _LOGGER.info("MySmartWindow cloud not reachable; using saved device data")
        return stored

    if not any(True for _ in iter_windows(fresh)) and any(
        True for _ in iter_windows(stored)
    ):
        _LOGGER.warning("The cloud returned no windows; keeping the saved data")
        return stored

    if fresh != stored:
        _LOGGER.info("Device data updated from the MySmartWindow cloud")
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "devices": fresh}
        )
    return fresh


async def _async_migrate_sensor_unique_ids(
    hass: HomeAssistant, entry: ConfigEntry, stored: list[Any], fresh: list[Any]
) -> None:
    """Move sensor unique ids from ``<ip>-<op>`` to ``<window id>-<op>``.

    The IP can change; the window id does not. Entity ids are preserved.
    """
    ip_to_window: dict[str, str | None] = {}
    for data in (stored, fresh):
        for _home, _room, window in iter_windows(data):
            ip = window.get("Ip")
            if not ip:
                continue
            known = ip_to_window.get(ip, window["Id_Window"])
            # Two windows behind the same IP: ambiguous, leave untouched.
            ip_to_window[ip] = known if known == window["Id_Window"] else None

    @callback
    def _migrate(entity: er.RegistryEntry) -> dict[str, Any] | None:
        if entity.domain != "sensor":
            return None
        ip, sep, op = entity.unique_id.rpartition("-")
        window_id = ip_to_window.get(ip) if sep else None
        if not window_id:
            return None
        return {"new_unique_id": f"{window_id}-{op}"}

    await er.async_migrate_entries(hass, entry.entry_id, _migrate)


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


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate old config entries."""
    if entry.version > 1:
        return False
    if entry.minor_version < 2:
        _async_disable_extra_sensors(hass, entry)
        hass.config_entries.async_update_entry(entry, minor_version=2)
    return True


@callback
def _async_disable_extra_sensors(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Disable (not remove) sensors of operations that are no longer polled.

    Up to 1.0.6 every operation listed by the cloud was polled as a sensor,
    including ones already shown by other entities (blind position, window
    and LED state) and undocumented ones that answer nothing useful. Polling
    them all overloaded the devices. They are disabled once, keeping their
    entity id and history; users can enable them again and they stay enabled.
    """
    entity_registry = er.async_get(hass)
    disabled = 0
    for entity in er.async_entries_for_config_entry(entity_registry, entry.entry_id):
        if entity.domain != "sensor" or entity.disabled_by is not None:
            continue
        _, sep, op = entity.unique_id.rpartition("-")
        if sep and op.isdigit() and int(op) not in SENSOR_OPS:
            entity_registry.async_update_entity(
                entity.entity_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION
            )
            disabled += 1
    if disabled:
        _LOGGER.info(
            "Disabled %d sensors that duplicate other entities or are not "
            "documented; they can be enabled again in the entity settings",
            disabled,
        )


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        reset_state()
    return unloaded
