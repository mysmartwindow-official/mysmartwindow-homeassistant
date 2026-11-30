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
        self,
        op: int,
        args: Any = None,
        *,
        newline: bool = False,
        poll: bool = False,
        track: bool = True,
    ) -> dict[str, Any] | None:
        """Send an operation and keep ``available`` in sync with the reply.

        Returns None when the device does not answer, rejects the request
        (``{"ack": false}``, e.g. the home token changed) or answers with an
        error (``{"error": ..., "ack": false}``, e.g. unsupported operation).
        ``poll=True`` marks periodic reads, which are skipped while the device
        is offline. ``track=False`` is for secondary reads (e.g. the LED
        colour) whose failure must not change availability or log anything.
        """
        response = await async_send(
            self._host, self._bearer, op, args, newline=newline, poll=poll
        )
        if not track:
            if not response or response.get("ack") is False:
                return None
            return response
        if response is None:
            problem: str | None = "offline"
        elif not response:
            problem = "empty"
        elif response.get("ack") is False:
            problem = "error" if "error" in response else "rejected"
            response = None
        else:
            problem = None
        if problem == "empty":
            response = None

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
            elif problem == "empty":
                _LOGGER.warning(
                    "%s (%s) answered operation %s without data",
                    self._attr_name,
                    self._host,
                    op,
                )
            elif problem == "error":
                _LOGGER.warning(
                    "%s (%s) answered operation %s with an error",
                    self._attr_name,
                    self._host,
                    op,
                )
            else:
                _LOGGER.info("%s (%s) is responding again", self._attr_name, self._host)
            self._problem = problem
        self._attr_available = problem is None
        return response
