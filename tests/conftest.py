"""Fixtures for MySmartWindow tests."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from unittest.mock import patch

import pytest
import pytest_socket
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.mysmartwindow import protocol
from custom_components.mysmartwindow.const import CLOUD_API_URL, DOMAIN

from .simulator import FakeWindow, cloud_buildings

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom integrations in every test."""
    return


@pytest.fixture(autouse=True)
def reset_protocol_state():
    """Each test starts without per-IP locks or back-off."""
    protocol.reset_state()
    yield
    protocol.reset_state()


@pytest.fixture
async def fake_window(socket_enabled, aioclient_mock) -> AsyncGenerator[FakeWindow]:
    """Start a simulated device and point the integration at it.

    The cloud answers with the same buildings stored in the config entry, so
    the refresh at startup changes nothing unless a test says otherwise.
    """
    aioclient_mock.get(
        CLOUD_API_URL, json={"Remote_Data": {"Creator_Buildings": cloud_buildings()}}
    )
    # Each simulated window has its own loopback IP, like real devices.
    pytest_socket.socket_allow_hosts(["127.0.0.1", "127.0.0.2"], allow_unix_socket=True)
    window = FakeWindow()
    await window.start()
    with (
        patch("custom_components.mysmartwindow.protocol.SOCKET_PORT", window.port),
        patch("custom_components.mysmartwindow.protocol.CONNECT_TIMEOUT", 1),
        patch("custom_components.mysmartwindow.protocol.READ_TIMEOUT", 1),
        patch("custom_components.mysmartwindow.protocol.COMMAND_READ_TIMEOUT", 1),
        # Simulated polls do not advance the monotonic clock.
        patch("custom_components.mysmartwindow.sensor.SENSORS_CACHE", 0),
        patch("custom_components.mysmartwindow.cover.TRACK_INTERVAL", 0),
        patch("custom_components.mysmartwindow.cover.TRACK_IDLE", 0.3),
        patch("custom_components.mysmartwindow.protocol.REQUEST_GAP", 0),
        # Tests of the back-off set it explicitly.
        patch("custom_components.mysmartwindow.protocol.OFFLINE_BACKOFF", 0),
    ):
        yield window
    await window.stop()


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a config entry as created by the config flow."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="MySmartWindow",
        data={"cloud_token": "cloud-token", "devices": cloud_buildings()},
    )


@pytest.fixture
async def setup_integration(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_window: FakeWindow
) -> MockConfigEntry:
    """Set up the integration against the simulated device."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
