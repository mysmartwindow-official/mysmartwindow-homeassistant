"""Cover, light, switch and sensor behaviour against the simulated device."""

from __future__ import annotations

from datetime import timedelta

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.mysmartwindow.cover import device_to_ha, ha_to_device
from custom_components.mysmartwindow.light import closest_color

from .simulator import FakeWindow


def last(window: FakeWindow, op: int) -> dict:
    """Return the last request with a given op (HA re-reads state after commands)."""
    return next(r for r in reversed(window.requests) if r["op"] == op)


COVER = "cover.salon_ventana"
LIGHT = "light.salon_ventana"
SWITCH = "switch.salon_ventana"
TEMP = "sensor.salon_ventana_temperatura"


async def _poll(hass: HomeAssistant, seconds: int = 20) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


# --- Cover -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("device", "ha"), [(0, 100), (120, 0), (60, 50), (30, 75), (90, 25)]
)
def test_position_conversion(device: int, ha: int) -> None:
    """0 open … 120 closed on the device maps to 100 open … 0 closed in HA."""
    assert device_to_ha(device) == ha
    assert ha_to_device(ha) == device


def test_invalid_positions() -> None:
    """Out-of-range or non-numeric device values are ignored."""
    assert device_to_ha(-1) is None
    assert device_to_ha(121) is None
    assert device_to_ha("abc") is None
    assert device_to_ha(None) is None


async def test_cover_initial_state_comes_from_device(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """After the first poll the blind shows the device position."""
    await _poll(hass)
    state = hass.states.get(COVER)
    assert state.state == "open"
    assert state.attributes["current_position"] == 50


async def test_cover_set_position(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Setting 75 % sends 30 and immediately shows 75 % (bug in 1.0.5)."""
    await hass.services.async_call(
        "cover",
        "set_cover_position",
        {"entity_id": COVER, "position": 75},
        blocking=True,
    )
    assert last(fake_window, 63)["args"] == 30
    assert hass.states.get(COVER).attributes["current_position"] == 75
    await _poll(hass)
    assert hass.states.get(COVER).attributes["current_position"] == 75


async def test_cover_open_close_stop(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Open/close/stop send the documented operations and refresh the state."""
    await hass.services.async_call(
        "cover", "close_cover", {"entity_id": COVER}, blocking=True
    )
    assert 8 in fake_window.ops()
    assert hass.states.get(COVER).state == "closed"
    await hass.services.async_call(
        "cover", "open_cover", {"entity_id": COVER}, blocking=True
    )
    assert 7 in fake_window.ops()
    assert hass.states.get(COVER).state == "open"
    assert hass.states.get(COVER).attributes["current_position"] == 100
    await hass.services.async_call(
        "cover", "stop_cover", {"entity_id": COVER}, blocking=True
    )
    assert 9 in fake_window.ops()


async def test_rejected_command_is_logged(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    fake_window: FakeWindow,
    caplog,
) -> None:
    """A reply with ack=false is reported in the log."""
    fake_window.mode = "reject"
    await hass.services.async_call(
        "cover", "close_cover", {"entity_id": COVER}, blocking=True
    )
    assert "rejected the request; the home token may have changed" in caplog.text
    assert hass.states.get(COVER).state == STATE_UNAVAILABLE


async def test_error_reply_is_not_reported_as_token_problem(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    fake_window: FakeWindow,
    caplog,
) -> None:
    """{"error": ..., "ack": false} is an operation error, not a rejected token."""
    fake_window.error_ops = {4}
    await _poll(hass)
    assert hass.states.get(TEMP).state == STATE_UNAVAILABLE
    assert "answered operation 4 with an error" in caplog.text
    assert "home token may have changed" not in caplog.text
    # Other entities of the same device keep working.
    assert hass.states.get(COVER).state == "open"


async def test_light_stays_available_when_color_read_is_empty(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    fake_window: FakeWindow,
    caplog,
) -> None:
    """Real devices answer the colour read with b"\\x00" while the LED is on."""
    fake_window.empty_ops = {68}
    for seconds in (20, 40, 60):
        await _poll(hass, seconds)
        light = hass.states.get(LIGHT)
        assert light.state == "on"
        assert light.attributes["rgb_color"] == (0, 0, 255)  # last known colour
    assert "is not responding" not in caplog.text
    assert "without data" not in caplog.text


async def test_sensor_without_data_is_unavailable_and_logged_once(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    fake_window: FakeWindow,
    caplog,
) -> None:
    """A device that has no such reading answers empty: logged once."""
    fake_window.empty_ops = {4}
    await _poll(hass)
    await _poll(hass, 40)
    assert hass.states.get(TEMP).state == STATE_UNAVAILABLE
    assert caplog.text.count("answered operation 4 without data") == 1
    assert "Temperatura (127.0.0.1) is not responding" not in caplog.text
    assert hass.states.get(COVER).state == "open"


# --- Availability ------------------------------------------------------------


async def test_unavailable_and_recovery(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    fake_window: FakeWindow,
    caplog,
) -> None:
    """Entities go unavailable when the device stops answering and come back."""
    await _poll(hass)
    assert hass.states.get(TEMP).state == "22.5"

    fake_window.mode = "silent"
    await _poll(hass, 40)
    for entity_id in (COVER, LIGHT, SWITCH, TEMP):
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE, entity_id
    assert caplog.text.count("is not responding") >= 4

    # Logged once per entity, not on every poll.
    before = caplog.text.count("is not responding")
    await _poll(hass, 60)
    assert caplog.text.count("is not responding") == before

    fake_window.mode = "ok"
    await _poll(hass, 80)
    assert hass.states.get(TEMP).state == "22.5"
    assert hass.states.get(COVER).state == "open"
    assert "is responding again" in caplog.text


async def test_garbage_does_not_crash(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Unexpected replies make entities unavailable instead of raising."""
    fake_window.mode = "garbage"
    await _poll(hass)
    assert hass.states.get(SWITCH).state == STATE_UNAVAILABLE


# --- Light -------------------------------------------------------------------


def test_closest_color() -> None:
    """Arbitrary RGB values map to the nearest supported colour."""
    assert closest_color((250, 10, 10)) == 1
    assert closest_color((10, 10, 240)) == 6
    assert closest_color((255, 255, 250)) == 5


async def test_light_state_and_color(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """The light reports on/off and the device colour."""
    state = hass.states.get(LIGHT)
    assert state.state == "on"
    assert state.attributes["rgb_color"] == (0, 0, 255)


async def test_light_turn_on_with_color_and_off(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Turning on with a colour sends ON and the colour number; off sends OFF."""
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": LIGHT}, blocking=True
    )
    assert 61 in fake_window.ops()
    assert hass.states.get(LIGHT).state == "off"

    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": LIGHT, "rgb_color": [0, 130, 0]},
        blocking=True,
    )
    ops = fake_window.ops()
    assert ops.index(60, ops.index(61)) < ops.index(65)
    assert last(fake_window, 65)["args"] == 3
    state = hass.states.get(LIGHT)
    assert state.state == "on"
    assert state.attributes["rgb_color"] == (0, 128, 0)
    await _poll(hass)
    assert hass.states.get(LIGHT).attributes["rgb_color"] == (0, 128, 0)


async def test_light_turn_on_always_sends_on(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Turn on is sent even if HA believes the LED is already on."""
    count = fake_window.ops().count(60)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": LIGHT}, blocking=True
    )
    assert fake_window.ops().count(60) == count + 1


# --- Switch (tilt-and-turn window) -------------------------------------------


async def test_switch_reads_real_state(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """The window state is read from the device (broken in 1.0.5)."""
    await _poll(hass)
    assert hass.states.get(SWITCH).state == "off"
    fake_window.state[55] = 1  # opened from the app
    await _poll(hass, 40)
    assert hass.states.get(SWITCH).state == "on"


async def test_switch_open_close(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """On opens (54), off closes (53)."""
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": SWITCH}, blocking=True
    )
    assert 54 in fake_window.ops()
    assert hass.states.get(SWITCH).state == "on"
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": SWITCH}, blocking=True
    )
    assert 53 in fake_window.ops()
    assert hass.states.get(SWITCH).state == "off"


# --- Sensors -----------------------------------------------------------------


async def test_sensor_values_and_units(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """Sensors expose value, unit and device class."""
    temp = hass.states.get(TEMP)
    assert temp.state == "22.5"
    assert temp.attributes["unit_of_measurement"] == "°C"
    assert temp.attributes["device_class"] == "temperature"
    assert temp.attributes["state_class"] == "measurement"
    hum = hass.states.get("sensor.salon_ventana_humedad")
    assert hum.state == "48.0"
    assert hum.attributes["unit_of_measurement"] == "%"
    co2 = hass.states.get("sensor.salon_ventana_co2")
    assert co2.state == "650"
    assert co2.attributes["unit_of_measurement"] == "ppm"


async def test_sensor_follows_device(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """New readings appear on the next poll."""
    fake_window.state[4] = 19.0
    await _poll(hass)
    assert hass.states.get(TEMP).state == "19.0"


async def test_light_bad_color_reply(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Unknown or invalid colour numbers keep the previous colour."""
    fake_window.state[68] = 42
    await _poll(hass)
    assert hass.states.get(LIGHT).attributes["rgb_color"] == (0, 0, 255)
    fake_window.state[68] = "x"
    await _poll(hass, 40)
    assert hass.states.get(LIGHT).attributes["rgb_color"] == (0, 0, 255)
    fake_window.state[66] = 0
    await _poll(hass, 60)
    assert hass.states.get(LIGHT).state == "off"


async def test_extra_readings_are_created_disabled(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock
) -> None:
    """Ops shown by other entities or undocumented exist but are not polled."""
    from homeassistant.helpers import entity_registry as er

    from .simulator import cloud_buildings

    data = cloud_buildings()
    data[0]["Home"]["Rooms"][0]["Windows"][0]["Sensors"] = [
        {"Op": op, "Value": 0} for op in (2, "4", 6, 55, 66, 68, 74, 503, 605, 613)
    ]
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        "https://www.mysmartwindow.com:33332/hope/v3/users/buildings",
        json={"Remote_Data": {"Creator_Buildings": data}},
    )
    entry = MockConfigEntry(
        domain="mysmartwindow",
        data={"cloud_token": "t", "devices": data},
        minor_version=2,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert sorted(hass.states.async_entity_ids("sensor")) == [
        "sensor.salon_ventana_apertura",
        "sensor.salon_ventana_temperatura",
    ]
    registry = er.async_get(hass)
    sensors = {
        e.entity_id: e.disabled_by
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        if e.domain == "sensor"
    }
    disabled = er.RegistryEntryDisabler.INTEGRATION
    assert sensors == {
        "sensor.salon_ventana_apertura": None,
        "sensor.salon_ventana_temperatura": None,
        "sensor.salon_ventana_posicion_persiana": disabled,
        "sensor.salon_ventana_estado_ventana": disabled,
        "sensor.salon_ventana_estado_led": disabled,
        "sensor.salon_ventana_color_led": disabled,
        "sensor.salon_ventana_micro_apertura": disabled,
        "sensor.salon_ventana_sensor_503": disabled,
        "sensor.salon_ventana_sensor_605": disabled,
        "sensor.salon_ventana_sensor_613": disabled,
    }
    await _poll(hass)
    assert not set(fake_window.ops()) & {74, 503, 605, 613}


async def test_sensor_without_op_is_skipped(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock
) -> None:
    """Malformed sensor entries from the cloud are ignored."""
    from .simulator import cloud_buildings

    data = cloud_buildings()
    data[0]["Home"]["Rooms"][0]["Windows"][0]["Sensors"] = [{"Value": 1}, "x"]
    data[0]["Home"]["Rooms"][1]["Windows"][0]["Sensors"] = None
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        "https://www.mysmartwindow.com:33332/hope/v3/users/buildings",
        json={"Remote_Data": {"Creator_Buildings": data}},
    )
    entry = MockConfigEntry(
        domain="mysmartwindow", data={"cloud_token": "t", "devices": data}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.async_entity_ids("sensor") == []
