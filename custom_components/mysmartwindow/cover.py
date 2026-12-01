"""Blinds of MySmartWindow windows."""

from __future__ import annotations

import asyncio
import logging
import time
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

from .const import (
    BLIND_DEVICE_MAX,
    COMMANDS,
    POLLING_INTERVAL,
    SERVICE_BLIND,
    SERVICE_BLIND_POSITION,
    TRACK_IDLE,
    TRACK_INTERVAL,
    TRACK_MAX,
    TRACK_STABLE_READS,
)
from .entity import MySmartWindowEntity
from .helpers import iter_windows, window_services, window_title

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
    """Set up one blind per window with the blind service (S3)."""
    entities = [
        MySmartWindowCover(window, home, room_name)
        for home, room_name, window in iter_windows(entry.data.get("devices", []))
        if SERVICE_BLIND in window_services(window)
    ]
    if entities:
        async_add_entities(entities)


class MySmartWindowCover(MySmartWindowEntity, CoverEntity):
    """Blind of a MySmartWindow window."""

    def __init__(
        self, window: dict[str, Any], home: dict[str, Any], room_name: str
    ) -> None:
        """Initialise the blind."""
        super().__init__(window, home, room_name)
        self._attr_name = window_title(room_name, window)
        self._attr_unique_id = self._window_id
        self._attr_current_cover_position = None
        self._attr_is_opening = False
        self._attr_is_closing = False
        # Position (read and set) comes with the blind telemetry service.
        self._has_position = SERVICE_BLIND_POSITION in window_services(window)
        features = (
            CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
        )
        if self._has_position:
            features |= CoverEntityFeature.SET_POSITION
        else:
            # Without telemetry the state is only what was last commanded.
            self._attr_assumed_state = True
        self._attr_supported_features = features
        self._track_task: asyncio.Task | None = None

    @property
    def is_closed(self) -> bool | None:
        """Return True when fully closed, None while unknown."""
        if self._attr_current_cover_position is None:
            return None
        return self._attr_current_cover_position == 0

    async def async_will_remove_from_hass(self) -> None:
        """Stop following a movement."""
        await super().async_will_remove_from_hass()
        self._stop_tracking()

    async def _async_move(
        self, op: int, args: Any = None, target: int | None = None
    ) -> None:
        """Send a movement command, show the direction and follow the blind."""
        if not await self._async_command(op, args):
            return  # replaced by a newer command
        self._set_direction(target)
        self.async_write_ha_state()
        self._start_tracking(target)

    def _set_direction(self, target: int | None) -> None:
        """Opening/closing from the target and the last known position."""
        current = self._attr_current_cover_position
        if target is None:
            opening = closing = False
        elif current is None:
            opening, closing = target == 100, target == 0
        else:
            opening, closing = target > current, target < current
        self._attr_is_opening, self._attr_is_closing = opening, closing

    async def async_open_cover(self, **kwargs: Any) -> None:
        """Raise the blind."""
        await self._async_move(COMMANDS["BLIND UP"]["op"], target=100)

    async def async_close_cover(self, **kwargs: Any) -> None:
        """Lower the blind."""
        await self._async_move(COMMANDS["BLIND DOWN"]["op"], target=0)

    async def async_stop_cover(self, **kwargs: Any) -> None:
        """Stop the blind."""
        await self._async_move(COMMANDS["BLIND STOP"]["op"])

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Move the blind to a position (0 closed … 100 open)."""
        position = int(kwargs[ATTR_POSITION])
        await self._async_move(
            COMMANDS["BLIND POSITION UNIT"]["op"],
            ha_to_device(position),
            target=position,
        )

    def _start_tracking(self, target: int | None = None) -> None:
        self._stop_tracking()
        if not self._has_position or self.hass is None:
            self._attr_is_opening = self._attr_is_closing = False
            return
        self._track_task = self.hass.async_create_background_task(
            self._async_track(target), f"mysmartwindow track {self._window_id}"
        )

    def _stop_tracking(self) -> None:
        if self._track_task is not None and not self._track_task.done():
            self._track_task.cancel()
        self._track_task = None

    async def _async_track(self, target: int | None) -> None:
        """Read the position about every second until the blind stops.

        Real devices keep reporting the old position while the blind moves
        and report a new one when a movement ends or is interrupted. With a
        target (open, close, set position) the blind is shown moving towards
        it until it gets there or its position stays the same for TRACK_IDLE
        seconds; after stop, until the position is stable.
        """
        start = time.monotonic()
        last_change = start
        last = self._attr_current_cover_position
        stable = 0
        try:
            while (now := time.monotonic()) < start + TRACK_MAX:
                if target is not None and (
                    (last is not None and abs(last - target) <= 1)
                    or now - last_change >= TRACK_IDLE
                ):
                    break
                if target is None and stable >= TRACK_STABLE_READS:
                    break
                await asyncio.sleep(TRACK_INTERVAL)
                position = await self._async_read_position()
                if position is None:
                    stable += 1
                    continue
                if position != last:
                    last_change = time.monotonic()
                    stable = 0
                else:
                    stable += 1
                last = position
                self._attr_current_cover_position = position
                self._set_direction(target)
                self.async_write_ha_state()
        except asyncio.CancelledError:
            self._attr_is_opening = self._attr_is_closing = False
            raise
        self._attr_is_opening = self._attr_is_closing = False
        self.async_write_ha_state()

    async def _async_read_position(self) -> int | None:
        response = await self._async_request(COMMANDS["BLIND STATE"]["op"], poll=True)
        if response is None:
            return None
        position = device_to_ha(response.get("value"))
        if position is None:
            _LOGGER.debug("%s: no valid position in %s", self._attr_name, response)
        return position

    async def async_update(self) -> None:
        """Read the blind position."""
        if not self._has_position:
            return
        if self._track_task is not None and not self._track_task.done():
            return  # the tracking loop is already reading
        position = await self._async_read_position()
        if position is not None:
            self._attr_current_cover_position = position
