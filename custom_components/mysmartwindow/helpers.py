"""Helpers to read the building tree returned by the cloud API."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from .const import SUPPORTED_MODELS

DEFAULT_ROOM_NAME = "Sala Desconocida"
DEFAULT_WINDOW_NAME = "Ventana Desconocida"


def _unwrap(item: Any, key: str) -> dict[str, Any] | None:
    """Accept both ``{"Room": {...}}`` (documented) and flat ``{...}`` items."""
    if not isinstance(item, dict):
        return None
    inner = item.get(key)
    if isinstance(inner, dict):
        return inner
    return item


def iter_windows(
    buildings: Any, *, supported_only: bool = True
) -> Iterator[tuple[dict[str, Any], str, dict[str, Any]]]:
    """Yield ``(home, room_name, window)`` for every window with an id.

    By default only windows of supported models are returned.
    """
    if not isinstance(buildings, list):
        return
    for building in buildings:
        if not isinstance(building, dict):
            continue
        home = building.get("Home")
        if not isinstance(home, dict):
            continue
        for raw_room in home.get("Rooms") or []:
            room = _unwrap(raw_room, "Room")
            if room is None:
                continue
            room_name = room.get("Name") or DEFAULT_ROOM_NAME
            for raw_window in room.get("Windows") or []:
                window = _unwrap(raw_window, "Window")
                if window is None or not window.get("Id_Window"):
                    continue
                if supported_only and not is_supported(window):
                    continue
                yield home, room_name, window


def window_title(room_name: str, window: dict[str, Any]) -> str:
    """Return the display name used for a window device."""
    return f"{room_name} - {window.get('Name') or DEFAULT_WINDOW_NAME}"


def model_code(window: dict[str, Any]) -> str:
    """Return family + model (e.g. ``AC110``): the first 5 characters of the id."""
    return str(window.get("Id_Window", ""))[:5].upper()


def is_supported(window: dict[str, Any]) -> bool:
    """Return True for windows of a model supported by this integration."""
    return model_code(window) in SUPPORTED_MODELS


def model_name(window: dict[str, Any]) -> str:
    """Return a readable model name, e.g. ``Connect-2 Plus``."""
    return SUPPORTED_MODELS.get(model_code(window), "Smart Window")


def _service_list(value: Any) -> list[str] | None:
    """Accept a list or a JSON-encoded list (the cloud sends ``"[\"S1\"]"``)."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    return None


def window_services(window: dict[str, Any]) -> list[str]:
    """Return the services enabled on a window.

    ``Configuration.e_services`` holds the enabled ones; ``Services`` mixes
    enabled and disabled services and is only used when the configuration is
    empty (seen on some devices).
    """
    configuration = window.get("Configuration")
    if isinstance(configuration, dict):
        enabled = _service_list(configuration.get("e_services"))
        if enabled is not None:
            return enabled
    services = _service_list(window.get("Services"))
    return services or []


def sensor_op(sensor: Any) -> int | None:
    """Return the operation of a cloud sensor entry as an int, if any."""
    if not isinstance(sensor, dict):
        return None
    op = sensor.get("Op")
    if isinstance(op, str) and op.isdigit():
        return int(op)
    return op if isinstance(op, int) and not isinstance(op, bool) else None


def window_sensor_ops(window: dict[str, Any]) -> list[int]:
    """Return the operations listed in the cloud ``Sensors`` of a window."""
    sensors = window.get("Sensors")
    if not isinstance(sensors, list):
        return []
    return [op for op in (sensor_op(s) for s in sensors) if op is not None]


def relevant_data(buildings: Any) -> list[str]:
    """Return what matters to the integration, to detect real changes.

    Sensor values, last connection time and wifi signal change all the time
    and are ignored; IPs, home tokens, names, services, firmware and the
    list of readings are compared.
    """
    items = []
    for home, room_name, window in iter_windows(buildings, supported_only=False):
        items.append(
            json.dumps(
                [
                    home.get("Id_Home"),
                    home.get("Bearer"),
                    room_name,
                    window.get("Id_Window"),
                    window.get("Ip"),
                    window.get("Name"),
                    window.get("Services"),
                    window.get("Configuration"),
                    window.get("Firmware"),
                    window.get("Mac"),
                    window_sensor_ops(window),
                ],
                sort_keys=True,
                default=str,
            )
        )
    return sorted(items)
