"""Config flow."""

from __future__ import annotations

from collections.abc import Generator
from unittest.mock import patch

import aiohttp
import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.mysmartwindow.const import CLOUD_API_URL, DOMAIN

from .simulator import cloud_buildings


@pytest.fixture(autouse=True)
def no_setup() -> Generator[None]:
    """Do not set up the entry (and contact devices) after the flow."""
    with patch("custom_components.mysmartwindow.async_setup_entry", return_value=True):
        yield


async def _start(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return result


async def test_success(hass: HomeAssistant, aioclient_mock) -> None:
    """A valid token creates the entry with the buildings."""
    aioclient_mock.get(
        CLOUD_API_URL,
        json={"Remote_Data": {"Creator_Buildings": cloud_buildings()}},
    )
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"cloud_token": "  my-token  "}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["cloud_token"] == "my-token"
    assert result["data"]["devices"] == cloud_buildings()
    assert aioclient_mock.mock_calls[0][3]["Authorization"] == "Bearer my-token"


async def test_invalid_token_then_recover(hass: HomeAssistant, aioclient_mock) -> None:
    """A rejected token shows an error and the user can retry."""
    aioclient_mock.get(CLOUD_API_URL, status=401)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"cloud_token": "bad"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_token"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(CLOUD_API_URL, json={"Remote_Data": {"Creator_Buildings": []}})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"cloud_token": "good"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_server_error(hass: HomeAssistant, aioclient_mock) -> None:
    """A 5xx answer is a connection problem, not a bad token."""
    aioclient_mock.get(CLOUD_API_URL, status=500)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"cloud_token": "t"}
    )
    await hass.async_block_till_done()
    assert result["errors"] == {"base": "cannot_connect"}


async def test_network_errors(hass: HomeAssistant, aioclient_mock) -> None:
    """Timeouts and client errors are connection problems."""
    for exc in (TimeoutError(), aiohttp.ClientError()):
        aioclient_mock.clear_requests()
        aioclient_mock.get(CLOUD_API_URL, exc=exc)
        result = await _start(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"cloud_token": "t"}
        )
        await hass.async_block_till_done()
        assert result["errors"] == {"base": "cannot_connect"}


async def test_unexpected_payload(hass: HomeAssistant, aioclient_mock) -> None:
    """Non-JSON or non-object answers are reported, not crashing."""
    aioclient_mock.get(CLOUD_API_URL, text="<html>maintenance</html>")
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"cloud_token": "t"}
    )
    await hass.async_block_till_done()
    assert result["errors"] == {"base": "cannot_connect"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(CLOUD_API_URL, json=[1, 2])
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"cloud_token": "t"}
    )
    await hass.async_block_till_done()
    assert result["errors"] == {"base": "cannot_connect"}


async def test_missing_buildings_creates_empty_entry(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """An account without buildings still sets up (no entities)."""
    aioclient_mock.get(CLOUD_API_URL, json={"Remote_Data": None})
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"cloud_token": "t"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["devices"] == []


async def test_unexpected_error(hass: HomeAssistant) -> None:
    """Any other failure shows a generic error instead of crashing the flow."""
    with patch(
        "custom_components.mysmartwindow.config_flow.async_fetch_buildings",
        side_effect=RuntimeError("boom"),
    ):
        result = await _start(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"cloud_token": "t"}
        )
        await hass.async_block_till_done()
    assert result["errors"] == {"base": "unknown"}
