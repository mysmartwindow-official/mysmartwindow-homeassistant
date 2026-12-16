"""Setup, unload, devices and migration from 1.0.5."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.mysmartwindow.const import CLOUD_API_URL, DOMAIN

from .simulator import BASIC_ID, BEARER, FULL_ID, FakeWindow, cloud_buildings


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
        "sensor.cocina_ventana_ip",
        "sensor.salon_ventana_apertura",
        "sensor.salon_ventana_calidad_del_aire",
        "sensor.salon_ventana_co2",
        "sensor.salon_ventana_humedad",
        "sensor.salon_ventana_iaq",
        "sensor.salon_ventana_ip",
        "sensor.salon_ventana_nivel_co2",
        "sensor.salon_ventana_nivel_voc",
        "sensor.salon_ventana_presion",
        "sensor.salon_ventana_temperatura",
        "sensor.salon_ventana_voc",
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
    assert salon.identifiers == {(DOMAIN, FULL_ID)}
    entities = er.async_entries_for_device(entity_registry, salon.id)
    assert len(entities) == 14
    # Model, firmware and MAC from the cloud data.
    assert salon.model == "Connect-2 Plus"
    assert salon.model_id == "AC110"
    assert salon.sw_version == "0.2.1.12.1"
    assert (dr.CONNECTION_NETWORK_MAC, "aa:bb:cc:dd:ee:ff") in salon.connections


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
    assert len(hass.states.async_entity_ids()) == 16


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
    assert len(hass.states.async_entity_ids()) == 16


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
        FULL_ID,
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
    assert migrated.unique_id == f"{FULL_ID}-4"
    assert hass.states.get("sensor.salon_ventana_sensor_4").state == "22.5"
    assert hass.states.get(old_cover.entity_id) is not None
    window_device = next(
        d
        for d in dr.async_entries_for_config_entry(
            device_registry, config_entry.entry_id
        )
        if (DOMAIN, FULL_ID) in d.identifiers
    )
    assert entity_registry.async_get(old_sensor.entity_id).device_id == window_device.id


async def test_migration_removes_duplicates_of_migrated_sensors(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_window: FakeWindow, caplog
) -> None:
    """1.0.5 installed over 1.0.6+ leaves "<ip>-<op>" copies: they are removed.

    Migrating them to the window id already in use raised ValueError and the
    whole entry failed to load (seen on Home Assistant 2026.11.3).
    """
    config_entry.add_to_hass(hass)
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    # The sensor of 1.0.6+, with the entity id used by the user's automations.
    kept = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{FULL_ID}-4",
        config_entry=config_entry,
        suggested_object_id="salon_ventana_sensor_4",
    )
    # What 1.0.5 created afterwards: a device per sensor and "_2" copies.
    sensor_device = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, "127.0.0.1-4")},
        name="Salon - Ventana - Sensor 4",
    )
    duplicate = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        "127.0.0.1-4",
        config_entry=config_entry,
        device_id=sensor_device.id,
        suggested_object_id="salon_ventana_sensor_4",
    )
    assert duplicate.entity_id == "sensor.salon_ventana_sensor_4_2"
    # A 1.0.5 sensor without a newer copy is still migrated.
    migrated = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        "127.0.0.1-5",
        config_entry=config_entry,
        suggested_object_id="salon_ventana_sensor_5",
    )

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert entity_registry.async_get(duplicate.entity_id) is None
    assert hass.states.get(duplicate.entity_id) is None
    assert entity_registry.async_get(kept.entity_id).unique_id == f"{FULL_ID}-4"
    assert hass.states.get("sensor.salon_ventana_sensor_4").state == "22.5"
    assert entity_registry.async_get(migrated.entity_id).unique_id == f"{FULL_ID}-5"
    assert device_registry.async_get(sensor_device.id) is None
    assert caplog.text.count("duplicate sensors") == 1
    assert "Removed 1 duplicate sensors" in caplog.text


async def test_migration_follows_old_ips_and_skips_ambiguous_ones(
    hass: HomeAssistant, fake_window: FakeWindow, caplog
) -> None:
    """Saved and fresh IPs are both migrated; swapped IPs and other platforms not."""
    # Saved at setup: the full window at .9 and the basic one at .1. The cloud
    # now reports .1 and .2, so .1 belonged to two windows.
    stored = cloud_buildings(ip="127.0.0.9", basic_ip="127.0.0.1")
    entry = MockConfigEntry(
        domain=DOMAIN, data={"cloud_token": "t", "devices": stored}, minor_version=2
    )
    entry.add_to_hass(hass)
    entity_registry = er.async_get(hass)
    old_ip = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        "127.0.0.9-4",
        config_entry=entry,
        suggested_object_id="salon_temperatura",
    ).entity_id
    ambiguous = entity_registry.async_get_or_create(
        "sensor", DOMAIN, "127.0.0.1-5", config_entry=entry
    ).entity_id
    other_platform = entity_registry.async_get_or_create(
        "light", DOMAIN, "127.0.0.9-68", config_entry=entry
    ).entity_id

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entity_registry.async_get(old_ip).unique_id == f"{FULL_ID}-4"
    assert hass.states.get("sensor.salon_temperatura").state == "22.5"
    assert entity_registry.async_get(ambiguous).unique_id == "127.0.0.1-5"
    assert entity_registry.async_get(other_platform).unique_id == "127.0.0.9-68"
    assert "duplicate sensors" not in caplog.text


async def test_extra_sensors_are_disabled_once(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock
) -> None:
    """Existing sensors of extra ops are disabled, not removed, and only once."""
    data = cloud_buildings()
    data[0]["Home"]["Rooms"][0]["Windows"][0]["Sensors"] += [
        {"Op": op, "Value": 0} for op in (6, 605, 68)
    ]
    aioclient_mock.clear_requests()
    aioclient_mock.get(CLOUD_API_URL, json={"Remote_Data": {"Creator_Buildings": data}})
    config_entry = MockConfigEntry(
        domain=DOMAIN, data={"cloud_token": "t", "devices": data}
    )
    config_entry.add_to_hass(hass)
    assert config_entry.minor_version == 1
    entity_registry = er.async_get(hass)
    kept = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{FULL_ID}-4",
        config_entry=config_entry,
        suggested_object_id="my_temperature",
    )
    extra = {
        unique_id: entity_registry.async_get_or_create(
            "sensor", DOMAIN, unique_id, config_entry=config_entry
        ).entity_id
        for unique_id in (f"{FULL_ID}-6", f"{FULL_ID}-605", "127.0.0.1-68")
    }

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.minor_version == 2
    for entity_id in extra.values():
        entry = entity_registry.async_get(entity_id)
        assert entry is not None, entity_id  # kept, with its entity id
        assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert entity_registry.async_get(kept.entity_id).disabled_by is None
    assert hass.states.get("sensor.my_temperature").state == "22.5"
    # 6 and 68 are read by the cover and the light; 605 by nobody.
    assert 605 not in fake_window.ops()

    # The user enables one again: it stays enabled after a restart.
    entity_id = extra[f"{FULL_ID}-6"]
    entity_registry.async_update_entity(entity_id, disabled_by=None)
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert entity_registry.async_get(entity_id).disabled_by is None
    # Polled again like any other sensor (the device reports 60).
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=20))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(entity_id).state == "60"


async def test_future_major_version_is_refused(hass: HomeAssistant) -> None:
    """An entry from a newer major version is not loaded."""
    entry = MockConfigEntry(domain=DOMAIN, data={"devices": []}, version=2)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR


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


async def test_unsupported_models_are_removed(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock, caplog
) -> None:
    """Devices of unsupported models (e.g. C-Wall) lose their entities and device."""
    from .simulator import UNSUPPORTED_ID

    data = cloud_buildings()
    cwall = dict(data[0]["Home"]["Rooms"][0]["Windows"][0])
    cwall.update({"Id_Window": UNSUPPORTED_ID, "Name": "Muro", "Ip": "127.0.0.3"})
    data[0]["Home"]["Rooms"][0]["Windows"].append(cwall)
    # A supported window without S3 (1.0.6 created a blind for every window).
    data[0]["Home"]["Rooms"][1]["Windows"][0]["Services"] = ["S13"]
    aioclient_mock.clear_requests()
    aioclient_mock.get(CLOUD_API_URL, json={"Remote_Data": {"Creator_Buildings": data}})
    entry = MockConfigEntry(
        domain=DOMAIN, data={"cloud_token": "t", "devices": data}, minor_version=2
    )
    entry.add_to_hass(hass)
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    # What 1.0.6 created for it.
    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, UNSUPPORTED_ID)}
    )
    old = [
        entity_registry.async_get_or_create(
            domain, DOMAIN, unique_id, config_entry=entry, device_id=device.id
        ).entity_id
        for domain, unique_id in (
            ("cover", UNSUPPORTED_ID),
            ("light", UNSUPPORTED_ID),
            ("sensor", f"{UNSUPPORTED_ID}-68"),
        )
    ]
    stale_cover = entity_registry.async_get_or_create(
        "cover", DOMAIN, BASIC_ID, config_entry=entry
    ).entity_id

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    for entity_id in old:
        assert entity_registry.async_get(entity_id) is None, entity_id
    assert device_registry.async_get(device.id) is None
    assert entity_registry.async_get(stale_cover) is None
    assert caplog.text.count("not supported by this integration (models PA300)") == 1
    assert not [r for r in fake_window.requests if "Muro" in str(r)]
    assert hass.states.get("cover.salon_ventana") is not None


async def test_periodic_cloud_refresh_reloads_on_change(
    hass: HomeAssistant, setup_integration: MockConfigEntry, aioclient_mock
) -> None:
    """Every few hours the cloud is asked again; a new IP reloads the entry."""
    calls = aioclient_mock.call_count
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(hours=6, seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert aioclient_mock.call_count == calls + 1
    # Nothing relevant changed: no reload, data untouched.
    assert setup_integration.state is ConfigEntryState.LOADED

    data = cloud_buildings(basic_ip="127.0.0.9")
    aioclient_mock.clear_requests()
    aioclient_mock.get(CLOUD_API_URL, json={"Remote_Data": {"Creator_Buildings": data}})
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(hours=12, seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)
    window = setup_integration.data["devices"][0]["Home"]["Rooms"][1]["Windows"][0]
    assert window["Ip"] == "127.0.0.9"
    assert setup_integration.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.cocina_ventana_ip").state == "127.0.0.9"


async def test_offline_device_triggers_cloud_refresh(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window, aioclient_mock
) -> None:
    """A device silent for a few minutes makes the integration ask the cloud."""
    from unittest.mock import patch

    calls = aioclient_mock.call_count
    with patch("custom_components.mysmartwindow.refresher.CLOUD_REFRESH_MIN_GAP", 0):
        fake_window.mode = "silent"
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=20))
        await hass.async_block_till_done(wait_background_tasks=True)
        assert aioclient_mock.call_count == calls
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=4))
        await hass.async_block_till_done(wait_background_tasks=True)
        assert aioclient_mock.call_count > calls
        fake_window.mode = "ok"


async def test_cloud_refresh_is_rate_limited(
    hass: HomeAssistant, setup_integration: MockConfigEntry, aioclient_mock
) -> None:
    """Requests triggered by offline devices are spaced out."""
    refresher = setup_integration.runtime_data
    calls = aioclient_mock.call_count
    await refresher.async_refresh("test")
    assert aioclient_mock.call_count == calls  # just fetched at setup
    await refresher.async_refresh("test", force=True)
    assert aioclient_mock.call_count == calls + 1


async def test_cloud_refresh_failures_change_nothing(
    hass: HomeAssistant, setup_integration: MockConfigEntry, aioclient_mock
) -> None:
    """Cloud errors or an empty answer during a refresh keep everything as is."""
    refresher = setup_integration.runtime_data
    before = setup_integration.data["devices"]
    for kwargs in (
        {"status": 401},
        {"exc": TimeoutError()},
        {"json": {"Remote_Data": {"Creator_Buildings": []}}},
    ):
        aioclient_mock.clear_requests()
        aioclient_mock.get(CLOUD_API_URL, **kwargs)
        await refresher.async_refresh("test", force=True)
        assert setup_integration.data["devices"] == before
    assert setup_integration.state is ConfigEntryState.LOADED


async def test_cloud_refresh_without_token(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock
) -> None:
    """Entries without a cloud token never ask the cloud."""
    entry = MockConfigEntry(domain=DOMAIN, data={"devices": cloud_buildings()})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    calls = aioclient_mock.call_count
    await entry.runtime_data.async_refresh("test", force=True)
    assert aioclient_mock.call_count == calls


async def test_offline_check_repeats_until_the_cloud_is_asked(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window, aioclient_mock
) -> None:
    """If asking the cloud was too soon, the device keeps checking later."""
    from unittest.mock import patch

    calls = aioclient_mock.call_count
    fake_window.mode = "silent"
    with patch("custom_components.mysmartwindow.refresher.CLOUD_REFRESH_MIN_GAP", 1e9):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=20))
        await hass.async_block_till_done(wait_background_tasks=True)
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=4))
        await hass.async_block_till_done(wait_background_tasks=True)
        assert aioclient_mock.call_count == calls
    with patch("custom_components.mysmartwindow.refresher.CLOUD_REFRESH_MIN_GAP", 0):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=8))
        await hass.async_block_till_done(wait_background_tasks=True)
        assert aioclient_mock.call_count > calls
    fake_window.mode = "ok"


async def test_new_home_token_is_picked_up_without_restart(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window, aioclient_mock
) -> None:
    """Device linked again (new home token): the cloud is asked and it works again."""
    from unittest.mock import patch

    fake_window.bearer = "new-home-bearer"
    data = cloud_buildings()
    data[0]["Home"]["Bearer"] = "new-home-bearer"
    aioclient_mock.clear_requests()
    aioclient_mock.get(CLOUD_API_URL, json={"Remote_Data": {"Creator_Buildings": data}})
    with patch("custom_components.mysmartwindow.refresher.CLOUD_REFRESH_MIN_GAP", 0):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=20))
        await hass.async_block_till_done(wait_background_tasks=True)
        assert hass.states.get("cover.salon_ventana").state == "unavailable"
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=4))
        await hass.async_block_till_done(wait_background_tasks=True)
        async_fire_time_changed(
            hass, dt_util.utcnow() + timedelta(minutes=4, seconds=20)
        )
        await hass.async_block_till_done(wait_background_tasks=True)
    assert setup_integration.data["devices"][0]["Home"]["Bearer"] == "new-home-bearer"
    assert hass.states.get("cover.salon_ventana").state != "unavailable"
