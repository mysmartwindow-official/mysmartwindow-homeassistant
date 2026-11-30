"""Blinds of MySmartWindow windows."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.components.cover import (
    ATTR_POSITION,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import BLIND_DEVICE_MAX, COMMANDS, POLLING_INTERVAL
from .entity import MySmartWindowEntity
from .helpers import iter_windows, window_title

SCAN_INTERVAL = timedelta(seconds=POLLING_INTERVAL)

_LOGGER = logging.getLogger(__name__)


def device_to_ha(value: Any) -> int | None:
    """Convert a device position (0 open … 120 closed) to HA (0 closed … 100 open)."""
    try:
        device_value = float(value)
    except (TypeError, ValueError):
        return None
    if not 0 <= device_value <= BLIND_DEVICE_MAX:
        return None
    return int(100 - (device_value / BLIND_DEVICE_MAX * 100))


def ha_to_device(position: int) -> int:
    """Convert an HA position (0 closed … 100 open) to the device scale."""
    return int((100 - position) * BLIND_DEVICE_MAX / 100)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up one blind per window."""
    entities = [
        MySmartWindowCover(window, home, room_name)
        for home, room_name, window in iter_windows(entry.data.get("devices", []))
    ]
    if entities:
        async_add_entities(entities)


class MySmartWindowCover(MySmartWindowEntity, CoverEntity):
    """Blind of a MySmartWindow window."""

    _attr_supported_features = (
        CoverEntityFeature.OPEN
        | CoverEntityFeature.CLOSE
        | CoverEntityFeature.STOP
        | CoverEntityFeature.SET_POSITION
    )

    def __init__(
        self, window: dict[str, Any], home: dict[str, Any], room_name: str
    ) -> None:
        """Initialise the blind."""
        super().__init__(window, home, room_name)
        self._attr_name = window_title(room_name, window)
        self._attr_unique_id = self._window_id
        self._attr_current_cover_position = None

    @property
    def is_closed(self) -> bool | None:
        """Return True when fully closed, None while unknown."""
        if self._attr_current_cover_position is None:
            return None
        return self._attr_current_cover_position == 0

    async def _async_command(self, command: str, args: Any = None) -> None:
        response = await self._async_request(COMMANDS[command]["op"], args)
        if response is not None and response.get("ack") is False:
            _LOGGER.warning("%s rejected %s", self._attr_name, command)

    async def async_open_cover(self, **kwargs: Any) -> None:
        """Raise the blind."""
        await self._async_command("BLIND UP")
        await self.async_update()
        self.async_write_ha_state()

    async def async_close_cover(self, **kwargs: Any) -> None:
        """Lower the blind."""
        await self._async_command("BLIND DOWN")
        await self.async_update()
        self.async_write_ha_state()

    async def async_stop_cover(self, **kwargs: Any) -> None:
        """Stop the blind."""
        await self._async_command("BLIND STOP")
        await self.async_update()
        self.async_write_ha_state()

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Move the blind to a position (0 closed … 100 open)."""
        position = int(kwargs[ATTR_POSITION])
        await self._async_command("BLIND POSITION UNIT", ha_to_device(position))
        self._attr_current_cover_position = position
        self.async_write_ha_state()

    async def async_update(self) -> None:
        """Read the blind position."""
        response = await self._async_request(COMMANDS["BLIND STATE"]["op"])
        if response is None:
            return
        position = device_to_ha(response.get("value"))
        if position is None:
            _LOGGER.debug("%s: no valid position in %s", self._attr_name, response)
            return
        self._attr_current_cover_position = position
