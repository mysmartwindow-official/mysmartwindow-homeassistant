"""Local protocol: message format, parsing, timeouts and failures."""

from __future__ import annotations

import json
import logging

from custom_components.mysmartwindow.protocol import async_send, parse_response

from .simulator import BEARER, FakeWindow


def test_parse_response_variants() -> None:
    """Replies with padding, NUL bytes or trailing data are understood."""
    assert parse_response(b'{"ack": true}') == {"ack": True}
    assert parse_response(b'\x00 {"op": 4, "value": 25.4, "ack": true}\x00\x00') == {
        "op": 4,
        "value": 25.4,
        "ack": True,
    }
    assert parse_response(b'garbage{"value": 1}{"value": 2}') == {"value": 1}
    assert parse_response(b"") is None
    assert parse_response(b"not json") is None
    assert parse_response(b"{broken") is None
    assert parse_response(b"[1, 2]") is None


async def test_message_format(fake_window: FakeWindow) -> None:
    """Requests follow the documented format; args only when given."""
    assert await async_send("127.0.0.1", BEARER, 7) == {"ack": True}
    await async_send("127.0.0.1", BEARER, 63, 0)
    await async_send("127.0.0.1", BEARER, 4, newline=True)
    assert fake_window.requests[0] == {"bearer": BEARER, "type": "plain", "op": 7}
    assert fake_window.requests[1]["args"] == 0
    assert fake_window.raw[2].endswith(b"\n")
    assert json.loads(fake_window.raw[0]) == fake_window.requests[0]


async def test_reading(fake_window: FakeWindow) -> None:
    """Sensor reads return the value."""
    reply = await async_send("127.0.0.1", BEARER, 4)
    assert reply == {"op": 4, "value": 22.5, "ack": True}


async def test_silent_device_times_out(fake_window: FakeWindow) -> None:
    """A device that never answers does not block forever."""
    fake_window.mode = "silent"
    assert await async_send("127.0.0.1", BEARER, 4) is None


async def test_garbage_reply(fake_window: FakeWindow) -> None:
    """A reply that is not JSON is reported as no reply."""
    fake_window.mode = "garbage"
    assert await async_send("127.0.0.1", BEARER, 4) is None


async def test_unreachable_device(socket_enabled, caplog) -> None:
    """Connection refused returns None and never logs the bearer."""
    caplog.set_level(logging.DEBUG)
    assert await async_send("127.0.0.1", BEARER, 4, port=1) is None
    assert BEARER not in caplog.text
