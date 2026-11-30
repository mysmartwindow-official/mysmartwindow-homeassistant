"""Base entity for MySmartWindow."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .helpers import window_title
from .protocol import async_send

_LOGGER = logging.getLogger(__name__)


class MySmartWindowEntity(Entity):
    """Common behaviour: one device per window, availability tracking."""

    def __init__(
        self, window: dict[str, Any], home: dict[str, Any], room_name: str
    ) -> None:
        """Initialise from the cloud data of a window."""
        self._window = window
        self._room_name = room_name
        self._window_id: str = window["Id_Window"]
        self._host: str = window.get("Ip") or "0.0.0.0"
        self._bearer: str = home.get("Bearer", "")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._window_id)},
            name=window_title(room_name, window),
            manufacturer="MySmartWindow",
            model="Smart Window",
        )

    _problem: str | None = None

    async def _async_request(
        self, op: int, args: Any = None, *, newline: bool = False
    ) -> dict[str, Any] | None:
        """Send an operation and keep ``available`` in sync with the reply.

        Returns None when the device does not answer or rejects the request
        (``"ack": false``, e.g. the home token changed).
        """
        response = await async_send(self._host, self._bearer, op, args, newline=newline)
        if response is None:
            problem: str | None = "offline"
        elif response.get("ack") is False:
            problem = "rejected"
            response = None
        else:
            problem = None

        if problem != self._problem:
            if problem == "offline":
                _LOGGER.warning(
                    "%s (%s) is not responding", self._attr_name, self._host
                )
            elif problem == "rejected":
                _LOGGER.warning(
                    "%s (%s) rejected the request; the home token may have "
                    "changed. Reload the MySmartWindow integration",
                    self._attr_name,
                    self._host,
                )
            else:
                _LOGGER.info("%s (%s) is responding again", self._attr_name, self._host)
            self._problem = problem
        self._attr_available = problem is None
        return response
