"""LED lights of MySmartWindow windows."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.components.light import (
    ATTR_EFFECT,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import COMMANDS, DOMAIN, POLLING_INTERVAL, SERVICE_LED
from .entity import MySmartWindowEntity
from .helpers import iter_windows, window_sensor_ops, window_services, window_title

SCAN_INTERVAL = timedelta(seconds=POLLING_INTERVAL)

_LOGGER = logging.getLogger(__name__)

OP_COLOR_STATE = COMMANDS["LED COLOR STATE"]["op"]

# Colours supported by the device (number sent with LED COLOR SELECTION), with
# the names used by the MySmartWindow app. Offered as light effects.
COLORS: dict[int, str] = {
    1: "Rojo",
    2: "Amarillo",
    3: "Verde",
    4: "Naranja",
    5: "Blanco",
    6: "Azul",
    7: "Violeta",
    8: "Rosa",
}
COLOR_NUMBERS = {name: number for number, name in COLORS.items()}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up one light per window with the LED service (S9)."""
    entities = [
        MySmartLight(window, home, room_name)
        for home, room_name, window in iter_windows(entry.data.get("devices", []))
        if SERVICE_LED in window_services(window)
    ]
    if entities:
        async_add_entities(entities, update_before_add=True)


class MySmartLight(MySmartWindowEntity, LightEntity):
    """LED of a MySmartWindow window: on/off, and a list of colours if it has them."""

    _attr_supported_color_modes = {ColorMode.ONOFF}
    _attr_color_mode = ColorMode.ONOFF

    def __init__(
        self, window: dict[str, Any], home: dict[str, Any], room_name: str
    ) -> None:
        """Initialise the light."""
        super().__init__(window, home, room_name)
        self._attr_name = window_title(room_name, window)
        self._attr_unique_id = self._window_id
        self._attr_is_on = None
        # Only devices that report the colour reading (op 68) have colours.
        self._has_color = OP_COLOR_STATE in window_sensor_ops(window)
        if self._has_color:
            self._attr_supported_features = LightEntityFeature.EFFECT
            self._attr_effect_list = list(COLORS.values())
            self._attr_effect = None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the LED on, optionally with a colour (effect)."""
        effect = kwargs.get(ATTR_EFFECT)
        number = None
        if effect is not None:
            number = COLOR_NUMBERS.get(effect)
            if number is None or not self._has_color:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="unknown_color",
                    translation_placeholders={"color": str(effect)},
                )
        if number is None or not self._attr_is_on:
            # Without a colour the command is always sent, even if Home
            # Assistant thinks the LED is already on.
            if not await self._async_command(COMMANDS["LED ON"]["op"]):
                return
            if number is not None:
                await asyncio.sleep(0.5)  # give the LED time to switch on
        self._attr_is_on = True
        if number is not None:
            if not await self._async_command(
                COMMANDS["LED COLOR SELECTION"]["op"], number
            ):
                return
            self._attr_effect = COLORS[number]
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the LED off."""
        if not await self._async_command(COMMANDS["LED OFF"]["op"]):
            return
        self._attr_is_on = False
        self.async_write_ha_state()

    async def async_update(self) -> None:
        """Read the LED state and, if it has colours, the colour."""
        response = await self._async_request(COMMANDS["LED STATE"]["op"], poll=True)
        if response is None or "value" not in response:
            return
        self._attr_is_on = bool(response["value"])
        if not self._attr_is_on or not self._has_color:
            return
        # Some devices answer the colour read with an empty reply even while
        # the LED is on: keep the last known colour and stay available.
        color = await self._async_request(OP_COLOR_STATE, poll=True, track=False)
        if color is None:
            return
        try:
            number = int(color.get("value"))
        except (TypeError, ValueError):
            return
        if number in COLORS:
            self._attr_effect = COLORS[number]
