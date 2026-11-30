"""Helpers to read the building tree returned by the cloud API."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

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
    buildings: Any,
) -> Iterator[tuple[dict[str, Any], str, dict[str, Any]]]:
    """Yield ``(home, room_name, window)`` for every window with an id."""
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
                yield home, room_name, window


def window_title(room_name: str, window: dict[str, Any]) -> str:
    """Return the display name used for a window device."""
    return f"{room_name} - {window.get('Name') or DEFAULT_WINDOW_NAME}"


def window_services(window: dict[str, Any]) -> list[str]:
    """Return the service codes of a window as a list."""
    services = window.get("Services")
    return services if isinstance(services, list) else []
