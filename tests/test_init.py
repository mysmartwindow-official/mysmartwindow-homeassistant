"""Setup, unload, devices and migration from 1.0.5."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.mysmartwindow.const import CLOUD_API_URL, DOMAIN

from .simulator import BEARER, FakeWindow, cloud_buildings


async def test_setup_creates_expected_entities(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """Full window gets all entities, basic window only what it has."""
    assert setup_integration.state is ConfigEntryState.LOADED
    entity_ids = sorted(hass.states.async_entity_ids())
    assert entity_ids == [
        "cover.cocina_ventana",
        "cover.salon_ventana",
        "light.salon_ventana",
        "sensor.salon_ventana_co2",
        "sensor.salon_ventana_humedad",
        "sensor.salon_ventana_temperatura",
        "switch.salon_ventana",
    ]


async def test_one_device_per_window(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """Every entity of a window hangs from a single device."""
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    devices = dr.async_entries_for_config_entry(
        device_registry, setup_integration.entry_id
    )
    assert sorted(d.name for d in devices) == ["Cocina - Ventana", "Salon - Ventana"]
    salon = next(d for d in devices if d.name == "Salon - Ventana")
    assert salon.identifiers == {(DOMAIN, "WIN-EVO-1")}
    entities = er.async_entries_for_device(entity_registry, salon.id)
    assert len(entities) == 6


async def test_nested_api_format_is_supported(
    hass: HomeAssistant, fake_window: FakeWindow
) -> None:
    """The documented {"Room": …}/{"Window": …} format also works."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"cloud_token": "t", "devices": cloud_buildings(nested=True)},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert len(hass.states.async_entity_ids()) == 7


async def test_empty_account(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock
) -> None:
    """An account without windows loads without entities or errors."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(CLOUD_API_URL, json={"Remote_Data": {"Creator_Buildings": []}})
    entry = MockConfigEntry(domain=DOMAIN, data={"cloud_token": "t", "devices": []})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.async_entity_ids() == []


async def test_unload_and_reload(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """The entry unloads cleanly and loads again."""
    assert await hass.config_entries.async_unload(setup_integration.entry_id)
    await hass.async_block_till_done()
    assert setup_integration.state is ConfigEntryState.NOT_LOADED
    assert await hass.config_entries.async_setup(setup_integration.entry_id)
    await hass.async_block_till_done()
    assert setup_integration.state is ConfigEntryState.LOADED
    assert len(hass.states.async_entity_ids()) == 7


async def test_migration_from_1_0_5_registry(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Leftover devices of 1.0.5 are removed and entities keep their ids."""
    config_entry.add_to_hass(hass)
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    # What 1.0.5 left behind: a device per window name and one per sensor.
    by_name = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, "Ventana")},
        name="Salon - Ventana",
    )
    sensor_device = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, "127.0.0.1-4")},
        name="Salon - Ventana - Sensor 4",
    )
    old_sensor = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        "127.0.0.1-4",
        config_entry=config_entry,
        device_id=sensor_device.id,
        suggested_object_id="salon_ventana_sensor_4",
    )
    old_cover = entity_registry.async_get_or_create(
        "cover",
        DOMAIN,
        "WIN-EVO-1",
        config_entry=config_entry,
        suggested_object_id="salon_ventana",
    )

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert device_registry.async_get(by_name.id) is None
    assert device_registry.async_get(sensor_device.id) is None
    # Entity ids (and therefore user automations) are preserved.
    migrated = entity_registry.async_get(old_sensor.entity_id)
    assert migrated is not None
    assert migrated.unique_id == "WIN-EVO-1-4"
    assert hass.states.get("sensor.salon_ventana_sensor_4").state == "22.5"
    assert hass.states.get(old_cover.entity_id) is not None
    window_device = next(
        d
        for d in dr.async_entries_for_config_entry(
            device_registry, config_entry.entry_id
        )
        if (DOMAIN, "WIN-EVO-1") in d.identifiers
    )
    assert entity_registry.async_get(old_sensor.entity_id).device_id == window_device.id


async def test_unsupported_sensors_are_removed(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Sensors of ops no longer polled are removed; supported ones keep their id."""
    config_entry.add_to_hass(hass)
    entity_registry = er.async_get(hass)
    kept = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        "WIN-EVO-1-4",
        config_entry=config_entry,
        suggested_object_id="my_temperature",
    )
    for unique_id in ("WIN-EVO-1-6", "WIN-EVO-1-605", "127.0.0.1-68"):
        entity_registry.async_get_or_create(
            "sensor", DOMAIN, unique_id, config_entry=config_entry
        )

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    sensors = sorted(
        e.unique_id
        for e in er.async_entries_for_config_entry(
            entity_registry, config_entry.entry_id
        )
        if e.domain == "sensor"
    )
    assert sensors == ["WIN-EVO-1-4", "WIN-EVO-1-5", "WIN-EVO-1-58"]
    assert entity_registry.async_get(kept.entity_id) is not None
    assert hass.states.get("sensor.my_temperature").state == "22.5"


async def test_unload_resets_protocol_state(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """Unloading forgets per-device locks and back-off."""
    from custom_components.mysmartwindow import protocol

    assert protocol._locks
    assert await hass.config_entries.async_unload(setup_integration.entry_id)
    assert not protocol._locks


async def test_bearer_never_logged(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    fake_window: FakeWindow,
    caplog,
) -> None:
    """The home bearer must not appear in the logs, even at debug level."""
    caplog.set_level(logging.DEBUG)
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        "cover", "close_cover", {"entity_id": "cover.salon_ventana"}, blocking=True
    )
    assert BEARER not in caplog.text
    assert fake_window.requests  # the device was actually contacted


async def test_new_device_appears_after_restart(
    hass: HomeAssistant, fake_window: FakeWindow
) -> None:
    """Windows added in the app show up on the next start (no re-install)."""
    stored = cloud_buildings()
    stored[0]["Home"]["Rooms"] = stored[0]["Home"]["Rooms"][:1]  # only Salon
    entry = MockConfigEntry(domain=DOMAIN, data={"cloud_token": "t", "devices": stored})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert "cover.cocina_ventana" in hass.states.async_entity_ids()
