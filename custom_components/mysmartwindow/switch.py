"""Tilt-and-turn window motor of MySmartWindow windows."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import COMMANDS, POLLING_INTERVAL, SERVICE_OSCILO
from .entity import MySmartWindowEntity
from .helpers import iter_windows, window_services, window_title

SCAN_INTERVAL = timedelta(seconds=POLLING_INTERVAL)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up one switch per window with the tilt-and-turn motor."""
    entities = [
        MySmartWindowSwitch(window, home, room_name)
        for home, room_name, window in iter_windows(entry.data.get("devices", []))
        if SERVICE_OSCILO in window_services(window)
    ]
    if entities:
        async_add_entities(entities)


class MySmartWindowSwitch(MySmartWindowEntity, SwitchEntity):
    """Open (on) / close (off) a tilt-and-turn window."""

    def __init__(
        self, window: dict[str, Any], home: dict[str, Any], room_name: str
    ) -> None:
        """Initialise the switch."""
        super().__init__(window, home, room_name)
        self._attr_name = window_title(room_name, window)
        self._attr_unique_id = self._window_id
        self._attr_is_on = None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Open the window."""
        if not await self._async_command(COMMANDS["WINDOW OPEN"]["op"]):
            return
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Close the window."""
        if not await self._async_command(COMMANDS["WINDOW CLOSE"]["op"]):
            return
        self._attr_is_on = False
        self.async_write_ha_state()

    async def async_update(self) -> None:
        """Read whether the window is open."""
        response = await self._async_request(COMMANDS["WINDOW STATE"]["op"], poll=True)
        if response is None or "value" not in response:
            return
        self._attr_is_on = bool(response["value"])
