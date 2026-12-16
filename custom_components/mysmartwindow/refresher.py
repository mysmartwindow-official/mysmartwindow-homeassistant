"""Keep the device list (IPs, home token, services) in sync with the cloud."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .cloud import CannotConnect, InvalidToken, async_fetch_buildings
from .const import CLOUD_REFRESH_MIN_GAP, STARTUP_CLOUD_TIMEOUT
from .helpers import iter_windows, relevant_data

_LOGGER = logging.getLogger(__name__)


class CloudRefresher:
    """Fetch the buildings again and reload the entry when something changed.

    Runs every few hours and when a device stops answering for a few minutes
    (a new IP from the router is the usual cause). Requests are spaced at
    least CLOUD_REFRESH_MIN_GAP apart.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialise; setup has just fetched the data."""
        self._hass = hass
        self._entry = entry
        self._lock = asyncio.Lock()
        self._last = time.monotonic()

    async def async_periodic(self, _now: Any = None) -> None:
        """Scheduled refresh."""
        await self.async_refresh("scheduled update", force=True)

    async def async_refresh(self, reason: str, *, force: bool = False) -> None:
        """Fetch the cloud data and reload if relevant data changed."""
        token = self._entry.data.get("cloud_token")
        if not token:
            return
        async with self._lock:
            if not force and time.monotonic() - self._last < CLOUD_REFRESH_MIN_GAP:
                return
            self._last = time.monotonic()
            _LOGGER.debug("Fetching device data from the cloud (%s)", reason)
            try:
                fresh = await async_fetch_buildings(
                    self._hass, token, STARTUP_CLOUD_TIMEOUT
                )
            except (InvalidToken, CannotConnect) as err:
                _LOGGER.debug("Cloud refresh failed: %r", err)
                return
        stored = self._entry.data.get("devices", [])
        if not any(True for _ in iter_windows(fresh, supported_only=False)):
            return
        if relevant_data(fresh) == relevant_data(stored):
            return
        _LOGGER.info("Device data updated from the MySmartWindow cloud; reloading")
        self._hass.config_entries.async_update_entry(
            self._entry, data={**self._entry.data, "devices": fresh}
        )
        self._hass.config_entries.async_schedule_reload(self._entry.entry_id)
