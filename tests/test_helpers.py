"""Reading the building tree returned by the cloud."""

from __future__ import annotations

from custom_components.mysmartwindow.helpers import iter_windows, window_title

from .simulator import cloud_buildings


def test_flat_and_nested_formats_match() -> None:
    """Both API shapes produce the same windows."""
    flat = [(r, w["Id_Window"]) for _, r, w in iter_windows(cloud_buildings())]
    nested = [
        (r, w["Id_Window"]) for _, r, w in iter_windows(cloud_buildings(nested=True))
    ]
    assert flat == nested == [("Salon", "WIN-EVO-1"), ("Cocina", "WIN-BASIC-1")]


def test_malformed_data_is_ignored() -> None:
    """Unexpected shapes never raise."""
    assert list(iter_windows(None)) == []
    assert list(iter_windows({"Home": {}})) == []
    assert list(iter_windows(["x", {"Home": None}, {"Home": {"Rooms": None}}])) == []
    data = [{"Home": {"Rooms": [None, {"Windows": [None, {"Name": "sin id"}]}]}}]
    assert list(iter_windows(data)) == []


def test_defaults() -> None:
    """Missing names fall back to defaults."""
    data = [{"Home": {"Rooms": [{"Windows": [{"Id_Window": "A"}]}]}}]
    (_, room, window) = next(iter_windows(data))
    assert window_title(room, window) == "Sala Desconocida - Ventana Desconocida"
