"""LED lights of MySmartWindow windows."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.components.light import ATTR_RGB_COLOR, ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import COMMANDS, POLLING_INTERVAL, SERVICE_LED
from .entity import MySmartWindowEntity
from .helpers import DEFAULT_WINDOW_NAME, iter_windows, window_services

SCAN_INTERVAL = timedelta(seconds=POLLING_INTERVAL)

_LOGGER = logging.getLogger(__name__)

# Colours supported by the device (number sent with LED COLOR SELECTION).
COLOR_MAP: dict[int, tuple[int, int, int]] = {
    1: (255, 0, 0),  # red
    2: (255, 255, 0),  # yellow
    3: (0, 128, 0),  # green
    4: (255, 165, 0),  # orange
    5: (255, 255, 255),  # white
    6: (0, 0, 255),  # blue
    7: (128, 0, 128),  # violet
    8: (255, 192, 203),  # pink
}


def closest_color(rgb: tuple[int, int, int]) -> int:
    """Return the device colour number closest to an RGB colour."""
    return min(
        COLOR_MAP,
        key=lambda number: sum(abs(COLOR_MAP[number][i] - rgb[i]) for i in range(3)),
    )


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up one light per window with the LED service."""
    entities = [
        MySmartLight(window, home, room_name)
        for home, room_name, window in iter_windows(entry.data.get("devices", []))
        if SERVICE_LED in window_services(window)
    ]
    if entities:
        async_add_entities(entities, update_before_add=True)


class MySmartLight(MySmartWindowEntity, LightEntity):
    """RGB LED of a MySmartWindow window."""

    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_color_mode = ColorMode.RGB

    def __init__(
        self, window: dict[str, Any], home: dict[str, Any], room_name: str
    ) -> None:
        """Initialise the light."""
        super().__init__(window, home, room_name)
        self._attr_name = f"{room_name} - {window.get('Name') or DEFAULT_WINDOW_NAME}"
        self._attr_unique_id = self._window_id
        self._color_number = 5
        self._attr_rgb_color = COLOR_MAP[self._color_number]
        self._attr_is_on = None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the LED on, optionally with a colour."""
        was_on = self._attr_is_on
        await self._async_request(COMMANDS["LED ON"]["op"])
        self._attr_is_on = True
        requested = kwargs.get(ATTR_RGB_COLOR)
        if requested:
            number = closest_color(tuple(requested))
            if not was_on:
                await asyncio.sleep(0.5)  # give the LED time to switch on
            await self._async_request(COMMANDS["LED COLOR SELECTION"]["op"], number)
            self._color_number = number
            self._attr_rgb_color = COLOR_MAP[number]
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the LED off."""
        await self._async_request(COMMANDS["LED OFF"]["op"])
        self._attr_is_on = False
        self.async_write_ha_state()

    async def async_update(self) -> None:
        """Read the LED state and colour."""
        response = await self._async_request(COMMANDS["LED STATE"]["op"], poll=True)
        if response is None or "value" not in response:
            return
        self._attr_is_on = bool(response["value"])
        if not self._attr_is_on:
            return
        # Some devices answer the colour read with an empty reply even while
        # the LED is on: keep the last known colour and stay available.
        color = await self._async_request(
            COMMANDS["LED COLOR STATE"]["op"], poll=True, track=False
        )
        if color is None:
            return
        try:
            number = int(color.get("value"))
        except (TypeError, ValueError):
            return
        if number in COLOR_MAP:
            self._color_number = number
            self._attr_rgb_color = COLOR_MAP[number]
