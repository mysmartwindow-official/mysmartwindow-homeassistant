"""Startup refresh from the cloud: the cause of "stopped working" reports.

Up to 1.0.5 device IPs and the home token were frozen at setup, so a DHCP
change or a new home token silently broke the integration (issues #1, #2).
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.mysmartwindow.const import CLOUD_API_URL, DOMAIN

from .simulator import FULL_ID, FakeWindow, cloud_buildings

TEMP = "sensor.salon_ventana_temperatura"


def _entry(devices) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN, data={"cloud_token": "cloud-token", "devices": devices}
    )


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_new_ip_is_picked_up(
    hass: HomeAssistant, fake_window: FakeWindow
) -> None:
    """A window whose IP changed works again after a restart, same entity ids."""
    entry = _entry(cloud_buildings(ip="192.0.2.50"))  # IP saved at setup (stale)
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "sensor",
        DOMAIN,
        "192.0.2.50-4",
        config_entry=entry,
        suggested_object_id="salon_ventana_temperatura",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # The cloud (fixture) reports 127.0.0.1: the device is reached there.
    assert hass.states.get(TEMP).state == "22.5"
    assert registry.async_get(old.entity_id).unique_id == f"{FULL_ID}-4"
    window = entry.data["devices"][0]["Home"]["Rooms"][0]["Windows"][0]
    assert window["Ip"] == "127.0.0.1"
    assert len(hass.states.async_entity_ids("sensor")) == 12


async def test_new_home_token_is_picked_up(
    hass: HomeAssistant, fake_window: FakeWindow
) -> None:
    """A rotated home bearer is fetched from the cloud at startup."""
    stale = cloud_buildings()
    stale[0]["Home"]["Bearer"] = "old-bearer"
    await _setup(hass, _entry(stale))
    assert hass.states.get(TEMP).state == "22.5"
    assert all(r["bearer"] == fake_window.bearer for r in fake_window.requests)


async def test_expired_access_token_falls_back(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock, caplog
) -> None:
    """With a rejected access token the saved data is used and the user warned."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(CLOUD_API_URL, status=401)
    entry = _entry(cloud_buildings())
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(TEMP).state == "22.5"
    assert "access token is no longer valid" in caplog.text


async def test_cloud_down_falls_back(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock
) -> None:
    """Without internet the integration still starts with the saved data."""
    for exc in (TimeoutError(), None):
        aioclient_mock.clear_requests()
        if exc:
            aioclient_mock.get(CLOUD_API_URL, exc=exc)
        else:
            aioclient_mock.get(CLOUD_API_URL, status=503)
        entry = _entry(cloud_buildings())
        await _setup(hass, entry)
        assert entry.state is ConfigEntryState.LOADED
        assert hass.states.get(TEMP).state == "22.5"
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.config_entries.async_remove(entry.entry_id)


async def test_empty_cloud_answer_keeps_saved_data(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock
) -> None:
    """A cloud glitch returning no windows does not wipe the devices."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(CLOUD_API_URL, json={"Remote_Data": {"Creator_Buildings": []}})
    entry = _entry(cloud_buildings())
    await _setup(hass, entry)
    assert len(hass.states.async_entity_ids()) == 16
    assert entry.data["devices"] == cloud_buildings()


async def test_entry_without_token_uses_saved_data(
    hass: HomeAssistant, fake_window: FakeWindow
) -> None:
    """Entries without a token are set up from the saved data."""
    entry = MockConfigEntry(domain=DOMAIN, data={"devices": cloud_buildings()})
    await _setup(hass, entry)
    assert len(hass.states.async_entity_ids()) == 16


async def test_rejected_then_recovers(
    hass: HomeAssistant, fake_window: FakeWindow, caplog
) -> None:
    """ack=false makes entities unavailable with a clear hint, then recovers."""
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    await _setup(hass, _entry(cloud_buildings()))
    fake_window.mode = "reject"
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=20))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(TEMP).state == STATE_UNAVAILABLE
    assert "the home token may have changed" in caplog.text
    fake_window.mode = "ok"
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=40))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(TEMP).state == "22.5"


async def test_offline_check_stops_when_the_refresh_removes_the_entity(
    hass: HomeAssistant,
) -> None:
    """A cloud refresh that reloads the entry must not leave a timer behind.

    The refresh after a rejected token reloads the entry, which removes the
    entity while its offline check is still waiting for the refresh.
    """
    from types import SimpleNamespace

    from custom_components.mysmartwindow.entity import MySmartWindowEntity

    window = cloud_buildings()[0]["Home"]["Rooms"][0]["Windows"][0]
    entity = MySmartWindowEntity(window, {"Bearer": "b"}, "Salon")
    entity.hass = hass
    entity._attr_name = "Salon - Ventana"
    entity._problem = "rejected"

    async def _refresh_that_reloads(_reason: str) -> None:
        await entity.async_will_remove_from_hass()

    entity.platform = SimpleNamespace(
        config_entry=SimpleNamespace(
            runtime_data=SimpleNamespace(async_refresh=_refresh_that_reloads)
        )
    )
    await entity._async_offline_check(None)
    assert entity._offline_unsub is None

    entity._schedule_offline_check()
    assert entity._offline_unsub is None
