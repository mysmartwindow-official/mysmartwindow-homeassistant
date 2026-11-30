"""Fixtures for MySmartWindow tests."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.mysmartwindow.const import DOMAIN

from .simulator import FakeWindow, cloud_buildings

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom integrations in every test."""
    return


@pytest.fixture
async def fake_window(socket_enabled) -> AsyncGenerator[FakeWindow]:
    """Start a simulated device and point the integration at it."""
    window = FakeWindow()
    await window.start()
    with (
        patch("custom_components.mysmartwindow.protocol.SOCKET_PORT", window.port),
        patch("custom_components.mysmartwindow.protocol.CONNECT_TIMEOUT", 1),
        patch("custom_components.mysmartwindow.protocol.READ_TIMEOUT", 1),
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
