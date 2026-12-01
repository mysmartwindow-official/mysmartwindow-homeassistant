"""Simulated MySmartWindow device implementing the documented local API.

Requests:  {"bearer": ..., "type": "plain", "op": N[, "args": X]}
Replies:   actuation -> {"ack": true}; reading -> {"op": N, "value": V, "ack": true}
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

BEARER = "test-home-bearer-0001"

# Real id format: family + model (AC110) + connectivity + factory + other +
# MAC + client.
FULL_ID = "AC11012000000AABBCCDDEEFFECT"
BASIC_ID = "EB11012000000112233445566ECT"
UNSUPPORTED_ID = "PA30012000000E4B3239459CCECT"

READ_OPS = {2, 4, 5, 6, 55, 58, 59, 66, 68, 71, 72}
SENSOR_READ_OPS = (2, 6, 4, 5, 58, 71, 59, 72)


@dataclass
class FakeWindow:
    """A fake device listening on 127.0.0.1."""

    bearer: str = BEARER
    state: dict[int, Any] = field(
        default_factory=lambda: {
            6: 60,  # blind half-way (0 open … 120 closed)
            55: 0,  # tilt-and-turn closed
            66: 1,  # LED on
            68: 6,  # blue
            4: 22.5,
            5: 48.0,
            58: 650,
            72: 101784,  # Pa
        }
    )
    mode: str = "ok"  # ok | silent | garbage | reject
    # Operations the device answers with an error, like real devices do for
    # undocumented ops: {"error": "Error Code ", "ack": false}.
    error_ops: set[int] = field(default_factory=set)
    # Operations answered with a bare NUL byte, as some real devices do for
    # readings they do not have (e.g. LED colour, missing sensors).
    empty_ops: set[int] = field(default_factory=set)
    # Operations answered {"ack": false} with a valid bearer, as a moving
    # blind does with a new position.
    busy_ops: set[int] = field(default_factory=set)
    # Positions reported by successive op 6 reads, to simulate a moving blind.
    position_steps: list[int] = field(default_factory=list)
    delay: float = 0.0  # seconds before replying
    connections: int = 0  # open connections right now
    peak_connections: int = 0
    requests: list[dict[str, Any]] = field(default_factory=list)
    raw: list[bytes] = field(default_factory=list)
    server: asyncio.Server | None = None

    @property
    def port(self) -> int:
        assert self.server is not None
        return self.server.sockets[0].getsockname()[1]

    async def start(self) -> None:
        self.server = await asyncio.start_server(self._handle, "0.0.0.0", 0)

    async def stop(self) -> None:
        if self.server is not None:
            self.server.close()
            await self.server.wait_closed()

    def ops(self) -> list[int]:
        return [r["op"] for r in self.requests]

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self.connections += 1
        self.peak_connections = max(self.peak_connections, self.connections)
        try:
            data = await reader.read(1024)
            self.raw.append(data)
            if not data:  # the client gave up before sending (e.g. on unload)
                return
            if self.mode == "silent":
                await asyncio.sleep(30)
                return
            if self.mode == "garbage":
                writer.write(b"\x00\x00not json")
                await writer.drain()
                return
            msg = json.loads(data.decode().strip())
            self.requests.append(msg)
            if self.delay:
                await asyncio.sleep(self.delay)
            if msg.get("op") in self.empty_ops:
                writer.write(b"\x00")
                await writer.drain()
                return
            writer.write(json.dumps(self._reply(msg)).encode() + b"\x00")
            await writer.drain()
        except (asyncio.CancelledError, ConnectionError):
            pass
        finally:
            self.connections -= 1
            writer.close()

    def _reply(self, msg: dict[str, Any]) -> dict[str, Any]:
        if msg.get("bearer") != self.bearer or self.mode == "reject":
            return {"ack": False}
        op = msg["op"]
        args = msg.get("args")
        if op in self.error_ops:
            return {"error": "Error Code ", "ack": False}
        if op in self.busy_ops:
            return {"ack": False}
        if op == 7:
            self.state[6] = 0
        elif op == 8:
            self.state[6] = 120
        elif op == 63:
            self.state[6] = args
        elif op == 54:
            self.state[55] = 1
        elif op == 53:
            self.state[55] = 0
        elif op == 60:
            self.state[66] = 1
        elif op == 61:
            self.state[66] = 0
        elif op == 65:
            self.state[68] = args
        if op == 6 and self.position_steps:
            self.state[6] = self.position_steps.pop(0)
        if op == 62:
            return {
                "data": [
                    {"op": o, "value": self.state.get(o, 0), "ack": True}
                    for o in SENSOR_READ_OPS
                ]
            }
        if op in READ_OPS:
            return {"op": op, "value": self.state.get(op, 0), "ack": True}
        return {"ack": True}


def cloud_buildings(
    nested: bool = False, ip: str = "127.0.0.1", basic_ip: str = "127.0.0.2"
) -> list[dict]:
    """Return a Get_Buildings payload with one full and one basic window."""
    full = {
        "Id_Window": FULL_ID,
        "Ip": ip,
        "Name": "Ventana",
        "Active": 1,
        # Services mixes enabled and disabled ones; e_services is what counts.
        "Services": ["S1", "S12", "S13", "S2", "S3", "S5", "S7", "S9"],
        "Configuration": {
            "type": "Sentry",
            "model": "110",
            "e_services": '["S1","S2","S3","S5","S7","S9","S13"]',
            "d_services": '["S12"]',
            "b_reverse": False,
        },
        "Firmware": "0.2.1.12.1",
        "Mac": "AA:BB:CC:DD:EE:FF",
        "Sensors": [
            {"Op": 4, "Value": 20.0, "Date": "30-11-2026 10:00:00"},
            {"Op": 5, "Value": 40.0, "Date": "30-11-2026 10:00:00"},
            {"Op": 58, "Value": 500, "Date": "30-11-2026 10:00:00"},
            {"Op": 68, "Value": 6, "Date": "30-11-2026 10:00:00"},
        ],
    }
    basic = {
        "Id_Window": BASIC_ID,
        "Ip": basic_ip,
        "Name": "Ventana",
        "Active": 1,
        # Some devices come with an empty configuration: Services is used.
        "Services": ["S3", "S13"],
        "Configuration": {
            "type": None,
            "model": None,
            "e_services": None,
            "d_services": None,
            "b_reverse": False,
        },
        "Sensors": [],
    }
    if nested:
        rooms = [
            {"Room": {"Id_Room": 1, "Name": "Salon", "Windows": [{"Window": full}]}},
            {"Room": {"Id_Room": 2, "Name": "Cocina", "Windows": [{"Window": basic}]}},
            {"Room": {"Id_Room": 3, "Name": "Vacia", "Windows": None}},
        ]
    else:
        rooms = [
            {"Id_Room": 1, "Name": "Salon", "Windows": [full]},
            {"Id_Room": 2, "Name": "Cocina", "Windows": [basic]},
            {"Id_Room": 3, "Name": "Vacia", "Windows": None},
        ]
    return [
        {
            "Home": {
                "Id_Home": "HOME-1",
                "Bearer": BEARER,
                "Name": "Casa",
                "Rooms": rooms,
            }
        }
    ]
