"""Reading the building tree returned by the cloud."""

from __future__ import annotations

from custom_components.mysmartwindow.helpers import iter_windows, window_title

from .simulator import BASIC_ID, FULL_ID, cloud_buildings


def test_flat_and_nested_formats_match() -> None:
    """Both API shapes produce the same windows."""
    flat = [(r, w["Id_Window"]) for _, r, w in iter_windows(cloud_buildings())]
    nested = [
        (r, w["Id_Window"]) for _, r, w in iter_windows(cloud_buildings(nested=True))
    ]
    assert flat == nested == [("Salon", FULL_ID), ("Cocina", BASIC_ID)]


def test_malformed_data_is_ignored() -> None:
    """Unexpected shapes never raise."""
    assert list(iter_windows(None)) == []
    assert list(iter_windows({"Home": {}})) == []
    assert list(iter_windows(["x", {"Home": None}, {"Home": {"Rooms": None}}])) == []
    data = [{"Home": {"Rooms": [None, {"Windows": [None, {"Name": "sin id"}]}]}}]
    assert list(iter_windows(data)) == []


def test_defaults() -> None:
    """Missing names fall back to defaults."""
    data = [{"Home": {"Rooms": [{"Windows": [{"Id_Window": FULL_ID}]}]}}]
    (_, room, window) = next(iter_windows(data))
    assert window_title(room, window) == "Sala Desconocida - Ventana Desconocida"


def test_services_from_configuration() -> None:
    """e_services (a JSON string) wins over Services; Services is the fallback."""
    from custom_components.mysmartwindow.helpers import window_services

    window = {
        "Services": ["S1", "S9"],
        "Configuration": {"e_services": '["S3","S13"]'},
    }
    assert window_services(window) == ["S3", "S13"]
    window["Configuration"]["e_services"] = ["S3"]
    assert window_services(window) == ["S3"]
    window["Configuration"]["e_services"] = None
    assert window_services(window) == ["S1", "S9"]
    window["Configuration"]["e_services"] = "not json"
    assert window_services(window) == ["S1", "S9"]
    assert window_services({"Services": '["S3"]'}) == ["S3"]
    assert window_services({}) == []


def test_supported_models() -> None:
    """The model is the first 5 characters of the id."""
    from custom_components.mysmartwindow.helpers import (
        is_supported,
        model_code,
        model_name,
    )

    from .simulator import UNSUPPORTED_ID

    assert model_code({"Id_Window": FULL_ID}) == "AC110"
    assert model_name({"Id_Window": FULL_ID}) == "Connect-2 Plus"
    assert is_supported({"Id_Window": BASIC_ID})
    assert not is_supported({"Id_Window": UNSUPPORTED_ID})
    assert not is_supported({"Id_Window": "SA10012000000E4B3238BABACECT"})
    assert model_name({"Id_Window": UNSUPPORTED_ID}) == "Smart Window"
    data = cloud_buildings()
    data[0]["Home"]["Rooms"][0]["Windows"][0]["Id_Window"] = UNSUPPORTED_ID
    assert [w["Id_Window"] for _, _, w in iter_windows(data)] == [BASIC_ID]
    assert len(list(iter_windows(data, supported_only=False))) == 2


def test_relevant_data_ignores_volatile_fields() -> None:
    """Sensor values, last connection and wifi signal are not relevant changes."""
    from custom_components.mysmartwindow.helpers import relevant_data

    before = cloud_buildings()
    after = cloud_buildings()
    window = after[0]["Home"]["Rooms"][0]["Windows"][0]
    window["Sensors"][0]["Value"] = 30.0
    window["Last_Connection"] = "01-12-2026 12:00:00"
    window["Wifi"] = {"Rssi": -70}
    assert relevant_data(before) == relevant_data(after)
    window["Firmware"] = "0.2.1.13"
    assert relevant_data(before) != relevant_data(after)
