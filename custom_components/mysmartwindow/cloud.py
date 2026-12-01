"""MySmartWindow cloud API (Get_Buildings)."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import CLOUD_API_URL, CLOUD_TIMEOUT

_LOGGER = logging.getLogger(__name__)


class InvalidToken(Exception):
    """The cloud rejected the access token."""


class CannotConnect(Exception):
    """The cloud could not be reached or answered something unexpected."""


async def async_fetch_buildings(
    hass: HomeAssistant, cloud_token: str, timeout: float = CLOUD_TIMEOUT
) -> list[Any]:
    """Return the buildings (homes, rooms, windows) of the account."""
    session = async_get_clientsession(hass)
    headers = {"Authorization": f"Bearer {cloud_token}"}
    try:
        async with session.get(
            CLOUD_API_URL,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as response:
            if response.status in (401, 403):
                raise InvalidToken
            response.raise_for_status()
            data = await response.json(content_type=None)
    except (TimeoutError, aiohttp.ClientError, ValueError) as err:
        _LOGGER.debug("Could not fetch buildings from the cloud: %r", err)
        raise CannotConnect from err

    if not isinstance(data, dict):
        raise CannotConnect
    remote = data.get("Remote_Data") or {}
    buildings = remote.get("Creator_Buildings") if isinstance(remote, dict) else None
    return buildings if isinstance(buildings, list) else []
