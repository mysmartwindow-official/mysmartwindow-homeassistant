"""Local protocol for MySmartWindow devices.

Each request opens a TCP connection to the device, sends one JSON message
``{"bearer": ..., "type": "plain", "op": N[, "args": X]}`` and reads one JSON
reply such as ``{"op": 4, "value": 25.4, "ack": true}``.

The bearer is a credential for the whole home: it must never be logged.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from .const import CONNECT_TIMEOUT, READ_LIMIT, READ_TIMEOUT, SOCKET_PORT

_LOGGER = logging.getLogger(__name__)

_DECODER = json.JSONDecoder()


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
) -> dict[str, Any] | None:
    """Send one operation to a device and return its parsed reply.

    Returns None when the device cannot be reached, does not answer in time
    or answers something that is not a JSON object.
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
        raw = await asyncio.wait_for(reader.read(READ_LIMIT), READ_TIMEOUT)
    except (TimeoutError, OSError) as err:
        _LOGGER.debug("op %s to %s failed: %r", op, host, err)
        return None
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
    else:
        _LOGGER.debug("op %s to %s: %s", op, host, response)
    return response
