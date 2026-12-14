"""Base entity for MySmartWindow."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import CALLBACK_TYPE, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.event import async_call_later

from .const import DOMAIN, OFFLINE_REFRESH_DELAY
from .helpers import model_code, model_name, window_title
from .protocol import Superseded, async_send

_LOGGER = logging.getLogger(__name__)

# Problems the cloud may fix: a new IP (offline) or a new home token
# (rejected), e.g. after the device was linked again or moved to a new router.
_CLOUD_PROBLEMS = ("offline", "rejected")


def window_device_info(window: dict[str, Any], room_name: str) -> DeviceInfo:
    """Return the device registry data of a window."""
    info = DeviceInfo(
        identifiers={(DOMAIN, window["Id_Window"])},
        name=window_title(room_name, window),
        manufacturer="MySmartWindow",
        model=model_name(window),
        model_id=model_code(window),
    )
    firmware = window.get("Firmware")
    if isinstance(firmware, str) and firmware:
        info["sw_version"] = firmware
    mac = window.get("Mac")
    if isinstance(mac, str) and mac:
        info["connections"] = {(dr.CONNECTION_NETWORK_MAC, dr.format_mac(mac))}
    return info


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
        self._attr_device_info = window_device_info(window, room_name)
        self._command_seq = 0
        self._offline_unsub: CALLBACK_TYPE | None = None
        self._removed = False

    _problem: str | None = None

    async def async_will_remove_from_hass(self) -> None:
        """Cancel the pending cloud refresh check."""
        self._removed = True
        self._cancel_offline_check()

    async def _async_request(
        self,
        op: int,
        args: Any = None,
        *,
        newline: bool = False,
        poll: bool = False,
        track: bool = True,
    ) -> dict[str, Any] | None:
        """Send a read and keep ``available`` in sync with the reply.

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
        return self._handle_response(op, response)

    def _handle_response(
        self, op: int, response: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        """Update availability from a reply; return it only if it has data."""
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
        self._set_problem(problem, op)
        return response

    def _set_problem(self, problem: str | None, op: int) -> None:
        """Log once per change and update availability."""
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
            if problem in _CLOUD_PROBLEMS:
                self._schedule_offline_check()
            else:
                self._cancel_offline_check()
        self._attr_available = problem is None

    async def _async_command(self, op: int, args: Any = None) -> bool:
        """Send a command; return False if a newer command replaced it.

        Commands wait for the device to be free (one request at a time). If
        the user sends another command to this entity meanwhile, only the
        latest one is sent. Raises HomeAssistantError when the device does
        not answer, is busy (``{"ack": false}``, e.g. a new position while
        the blind is moving) or does not support the operation.
        """
        self._command_seq += 1
        seq = self._command_seq
        try:
            response = await async_send(
                self._host,
                self._bearer,
                op,
                args,
                superseded=lambda: seq != self._command_seq,
            )
        except Superseded:
            _LOGGER.debug("%s: op %s replaced by a newer command", self._attr_name, op)
            return False
        if response is None:
            self._set_problem("offline", op)
            self.async_write_ha_state()
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="not_responding",
                translation_placeholders={"name": str(self._attr_name)},
            )
        if response.get("ack") is False:
            # Not a token problem: the token is checked by the periodic reads.
            key = "not_supported" if "error" in response else "busy"
            _LOGGER.debug("%s: op %s refused: %s", self._attr_name, op, response)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key=key,
                translation_placeholders={"name": str(self._attr_name)},
            )
        if self._problem == "offline":
            self._set_problem(None, op)
        return True

    @callback
    def _schedule_offline_check(self) -> None:
        """Ask the cloud for new data if the device stays offline a while.

        A device that got a new IP from the router stops answering; the cloud
        knows the new one.
        """
        if self._offline_unsub is not None or self.hass is None or self._removed:
            return
        self._offline_unsub = async_call_later(
            self.hass, OFFLINE_REFRESH_DELAY, self._async_offline_check
        )

    @callback
    def _cancel_offline_check(self) -> None:
        if self._offline_unsub is not None:
            self._offline_unsub()
            self._offline_unsub = None

    async def _async_offline_check(self, _now: Any) -> None:
        self._offline_unsub = None
        if self._problem not in _CLOUD_PROBLEMS or self.platform is None:
            return
        refresher = getattr(self.platform.config_entry, "runtime_data", None)
        if refresher is not None:
            await refresher.async_refresh(f"{self._attr_name} is {self._problem}")
        # Still failing (the cloud had nothing new, or asking again was too
        # soon): check again later. The refresher spaces out cloud requests.
        # Not if the refresh reloaded the entry and removed this entity.
        if self._problem in _CLOUD_PROBLEMS and self.hass is not None:
            self._schedule_offline_check()
