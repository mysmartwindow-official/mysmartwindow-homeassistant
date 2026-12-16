"""Local protocol for MySmartWindow devices.

Each request opens a TCP connection to the device, sends one JSON message
``{"bearer": ..., "type": "plain", "op": N[, "args": X]}`` and reads one JSON
reply such as ``{"op": 4, "value": 25.4, "ack": true}``.

Devices only cope with one connection at a time, so requests to the same IP
are serialised. After a failure, polling of that IP pauses for a while so that
an offline device does not build up a queue; commands are still sent.

The bearer is a credential for the whole home: it must never be logged.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from typing import Any

from .const import (
    COMMAND_READ_TIMEOUT,
    CONNECT_TIMEOUT,
    OFFLINE_BACKOFF,
    READ_LIMIT,
    READ_TIMEOUT,
    REQUEST_GAP,
    SOCKET_PORT,
)

_LOGGER = logging.getLogger(__name__)

_DECODER = json.JSONDecoder()

# Per-IP state shared by every entity of the same device.
_locks: dict[str, asyncio.Lock] = {}
_offline_until: dict[str, float] = {}


class Superseded(Exception):
    """A newer command for the same entity was issued while this one waited."""


def reset_state() -> None:
    """Forget per-IP locks and back-off (used on unload and in tests)."""
    _locks.clear()
    _offline_until.clear()


def _in_backoff(host: str) -> bool:
    return time.monotonic() < _offline_until.get(host, 0.0)


def parse_response(raw: bytes) -> dict[str, Any] | None:
    """Return the first JSON object found in a device reply, or None."""
    text = raw.replace(b"\x00", b"").decode("utf-8", errors="replace").strip()
    start = text.find("{")
    if start == -1:
        return None
    try:
        obj, _ = _DECODER.raw_decode(text, start)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


async def async_send(
    host: str,
    bearer: str,
    op: int,
    args: Any = None,
    *,
    newline: bool = False,
    port: int | None = None,
    poll: bool = False,
    superseded: Callable[[], bool] | None = None,
) -> dict[str, Any] | None:
    """Send one operation to a device and return its parsed reply.

    Returns None when the device cannot be reached or does not answer in
    time, and an empty dict when it answers something that is not a JSON
    object (real devices reply ``b"\\x00"`` to some reads). With
    ``poll=True`` the request is skipped (None) while the device is in
    back-off after a failure. Commands (``poll=False``) wait longer for the
    reply. ``superseded`` is checked once the device is free: if it returns
    True the command is not sent and Superseded is raised.
    """
    if poll and _in_backoff(host):
        return None
    lock = _locks.setdefault(host, asyncio.Lock())
    async with lock:
        # The device may have failed while this request was waiting.
        if poll and _in_backoff(host):
            return None
        if superseded is not None and superseded():
            raise Superseded
        read_timeout = READ_TIMEOUT if poll else COMMAND_READ_TIMEOUT
        response, reached = await _async_exchange(
            host, bearer, op, args, newline, port, read_timeout
        )
        if reached:
            _offline_until.pop(host, None)
        else:
            _offline_until[host] = time.monotonic() + OFFLINE_BACKOFF
        await asyncio.sleep(REQUEST_GAP)
    return response


async def _async_exchange(
    host: str,
    bearer: str,
    op: int,
    args: Any,
    newline: bool,
    port: int | None,
    read_timeout: float,
) -> tuple[dict[str, Any] | None, bool]:
    """Open a connection, send one message and read one reply.

    Returns the parsed reply ({} if it is not JSON, None if there was no
    reply) and whether the device answered at all.
    """
    message: dict[str, Any] = {"bearer": bearer, "type": "plain", "op": op}
    if args is not None:
        message["args"] = args
    payload = json.dumps(message) + ("\n" if newline else "")

    writer: asyncio.StreamWriter | None = None
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port or SOCKET_PORT), CONNECT_TIMEOUT
        )
        writer.write(payload.encode())
        await writer.drain()
        raw = await asyncio.wait_for(reader.read(READ_LIMIT), read_timeout)
    except (TimeoutError, OSError) as err:
        _LOGGER.debug("op %s to %s failed: %r", op, host, err)
        return None, False
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    response = parse_response(raw)
    if response is None:
        _LOGGER.debug("op %s to %s: unexpected reply %r", op, host, raw[:200])
        return {}, True
    _LOGGER.debug("op %s to %s: %s", op, host, response)
    return response, True
