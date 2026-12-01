"""Local protocol: message format, parsing, timeouts and failures."""

from __future__ import annotations

import asyncio
import json
import logging
from unittest.mock import patch

from custom_components.mysmartwindow import protocol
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
    """A reply that is not JSON is an empty answer, not a missing device."""
    fake_window.mode = "garbage"
    assert await async_send("127.0.0.1", BEARER, 4) == {}
    fake_window.mode = "ok"
    fake_window.empty_ops = {68}
    with patch.object(protocol, "OFFLINE_BACKOFF", 60):
        assert await async_send("127.0.0.1", BEARER, 68, poll=True) == {}
        # The device answered: no back-off.
        assert await async_send("127.0.0.1", BEARER, 4, poll=True) is not None


async def test_unreachable_device(socket_enabled, caplog) -> None:
    """Connection refused returns None and never logs the bearer."""
    caplog.set_level(logging.DEBUG)
    assert await async_send("127.0.0.1", BEARER, 4, port=1) is None
    assert BEARER not in caplog.text


async def test_one_connection_at_a_time_per_device(fake_window: FakeWindow) -> None:
    """Requests to the same IP never overlap: devices only take one connection."""
    fake_window.delay = 0.05
    replies = await asyncio.gather(
        *(async_send("127.0.0.1", BEARER, op, poll=True) for op in (4, 5, 58, 6, 66))
    )
    assert all(reply is not None for reply in replies)
    assert fake_window.peak_connections == 1
    assert sorted(fake_window.ops()) == [4, 5, 6, 58, 66]


async def test_different_devices_are_not_serialised(fake_window: FakeWindow) -> None:
    """Two devices (two IPs) are queried in parallel."""
    fake_window.delay = 0.1
    await asyncio.gather(
        async_send("127.0.0.1", BEARER, 4), async_send("127.0.0.2", BEARER, 4)
    )
    assert fake_window.peak_connections == 2


async def test_polling_backs_off_after_failure(fake_window: FakeWindow) -> None:
    """After a failure, polls are skipped for a while; commands are still sent."""
    fake_window.mode = "silent"
    with patch.object(protocol, "OFFLINE_BACKOFF", 60):
        assert await async_send("127.0.0.1", BEARER, 4, poll=True) is None
        fake_window.mode = "ok"
        sent = len(fake_window.raw)

        # Poll skipped without opening a connection.
        assert await async_send("127.0.0.1", BEARER, 4, poll=True) is None
        assert len(fake_window.raw) == sent
        # Another device is not affected.
        assert await async_send("127.0.0.2", BEARER, 4, poll=True) is not None

        # A command goes through and, once answered, polling resumes.
        assert await async_send("127.0.0.1", BEARER, 7) == {"ack": True}
        assert await async_send("127.0.0.1", BEARER, 4, poll=True) is not None


async def test_queued_polls_skip_when_device_fails(fake_window: FakeWindow) -> None:
    """Polls waiting behind a failed request do not each wait for a timeout."""
    fake_window.mode = "silent"
    with patch.object(protocol, "OFFLINE_BACKOFF", 60):
        replies = await asyncio.gather(
            *(async_send("127.0.0.1", BEARER, op, poll=True) for op in (4, 5, 58))
        )
    assert replies == [None, None, None]
    # Only the first one reached the device.
    assert len(fake_window.raw) == 1


async def test_error_reply_is_returned(fake_window: FakeWindow) -> None:
    """An error reply is returned as is and does not trigger the back-off."""
    fake_window.error_ops = {605}
    with patch.object(protocol, "OFFLINE_BACKOFF", 60):
        assert await async_send("127.0.0.1", BEARER, 605, poll=True) == {
            "error": "Error Code ",
            "ack": False,
        }
        assert await async_send("127.0.0.1", BEARER, 4, poll=True) is not None


async def test_commands_wait_longer_than_polls(fake_window: FakeWindow) -> None:
    """Some devices confirm a command only when it is done (C-Wall LED ~4 s)."""
    fake_window.delay = 0.4
    with (
        patch.object(protocol, "READ_TIMEOUT", 0.2),
        patch.object(protocol, "COMMAND_READ_TIMEOUT", 1),
    ):
        assert await async_send("127.0.0.1", BEARER, 6, poll=True) is None
        assert await async_send("127.0.0.1", BEARER, 60) == {"ack": True}


async def test_superseded_command_is_not_sent(fake_window: FakeWindow) -> None:
    """A command replaced while waiting for the device is dropped."""
    import pytest

    with pytest.raises(protocol.Superseded):
        await async_send("127.0.0.1", BEARER, 7, superseded=lambda: True)
    assert fake_window.requests == []
    assert await async_send("127.0.0.1", BEARER, 8, superseded=lambda: False) == {
        "ack": True
    }
