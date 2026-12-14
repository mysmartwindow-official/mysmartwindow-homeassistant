"""The MySmartWindow integration."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval

from .cloud import CannotConnect, InvalidToken, async_fetch_buildings
from .const import (
    CLOUD_REFRESH_INTERVAL,
    DOMAIN,
    PLATFORMS,
    SENSOR_OPS,
    SERVICE_BLIND,
    SERVICE_LED,
    SERVICE_OSCILO,
    STARTUP_CLOUD_TIMEOUT,
)
from .entity import window_device_info
from .helpers import (
    is_supported,
    iter_windows,
    model_code,
    relevant_data,
    window_services,
)
from .protocol import reset_state
from .refresher import CloudRefresher

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up MySmartWindow from a config entry."""
    stored = entry.data.get("devices", [])
    buildings = await _async_refresh_buildings(hass, entry, stored)

    await _async_migrate_sensor_unique_ids(hass, entry, stored, buildings)
    _async_remove_unsupported(hass, entry, buildings)

    windows = list(iter_windows(buildings))
    _LOGGER.debug("Setting up %d windows", len(windows))

    device_registry = dr.async_get(hass)
    current = set()
    for _home, room_name, window in windows:
        current.add((DOMAIN, window["Id_Window"]))
        device_registry.async_get_or_create(
            config_entry_id=entry.entry_id, **window_device_info(window, room_name)
        )

    refresher = CloudRefresher(hass, entry)
    entry.runtime_data = refresher
    entry.async_on_unload(
        async_track_time_interval(
            hass,
            refresher.async_periodic,
            timedelta(seconds=CLOUD_REFRESH_INTERVAL),
            cancel_on_shutdown=True,
        )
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

    if relevant_data(fresh) != relevant_data(stored):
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

    If an entity with the new unique id already exists, the old one is a
    duplicate (e.g. created by 1.0.5 installed over 1.0.6+, with a ``_2``
    entity id) and is removed: migrating it would raise and the whole entry
    would fail to load.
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

    entity_registry = er.async_get(hass)
    duplicates: list[str] = []

    @callback
    def _migrate(entity: er.RegistryEntry) -> dict[str, Any] | None:
        if entity.domain != "sensor":
            return None
        ip, sep, op = entity.unique_id.rpartition("-")
        window_id = ip_to_window.get(ip) if sep else None
        if not window_id:
            return None
        new_unique_id = f"{window_id}-{op}"
        if entity_registry.async_get_entity_id("sensor", DOMAIN, new_unique_id):
            duplicates.append(entity.entity_id)
            entity_registry.async_remove(entity.entity_id)
            return None
        return {"new_unique_id": new_unique_id}

    await er.async_migrate_entries(hass, entry.entry_id, _migrate)
    if duplicates:
        _LOGGER.warning(
            "Removed %d duplicate sensors left by an older version of the "
            "integration (%s); the original sensors are kept",
            len(duplicates),
            ", ".join(duplicates),
        )


# Platform of the entities whose unique id is the window id, and the service
# each one needs.
_WINDOW_ENTITY_SERVICES = {
    "cover": SERVICE_BLIND,
    "light": SERVICE_LED,
    "switch": SERVICE_OSCILO,
}


@callback
def _async_remove_unsupported(
    hass: HomeAssistant, entry: ConfigEntry, buildings: list[Any]
) -> None:
    """Remove entities of unsupported models and of services a window lacks.

    Only the models listed in SUPPORTED_MODELS are handled from 1.0.7; older
    versions created entities for every device (e.g. a blind for a C-Wall
    window). Their devices are removed by _async_remove_stale_devices.
    """
    entity_registry = er.async_get(hass)
    unsupported: dict[str, str] = {}
    services: dict[str, list[str]] = {}
    for _home, _room, window in iter_windows(buildings, supported_only=False):
        if is_supported(window):
            services[window["Id_Window"]] = window_services(window)
        else:
            unsupported[window["Id_Window"]] = model_code(window)

    removed_models: set[str] = set()
    removed = 0
    for entity in er.async_entries_for_config_entry(entity_registry, entry.entry_id):
        unique_id = entity.unique_id
        window_id = unique_id.split("-", 1)[0]
        if window_id in unsupported:
            removed_models.add(unsupported[window_id])
        elif (
            window_id in services
            and entity.domain in _WINDOW_ENTITY_SERVICES
            and _WINDOW_ENTITY_SERVICES[entity.domain] not in services[window_id]
        ):
            pass
        else:
            continue
        entity_registry.async_remove(entity.entity_id)
        removed += 1
    if removed_models:
        _LOGGER.warning(
            "Removed the entities of devices not supported by this integration "
            "(models %s). Supported: Connect-1, Connect-2, Connect-2 Security, "
            "C-Evo, Elite, C-Pulsar and C-Smart",
            ", ".join(sorted(removed_models)),
        )
    elif removed:
        _LOGGER.info("Removed %d entities of services the devices do not have", removed)


def _async_remove_stale_devices(
    hass: HomeAssistant, entry: ConfigEntry, current: set[tuple[str, str]]
) -> None:
    """Remove devices that are not a current, supported window.

    Up to 1.0.5 the platforms also registered one device per window name and
    one device per sensor; up to 1.0.6 every model got a device. Entities now
    attach to the window device, so those leftovers can be removed.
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
