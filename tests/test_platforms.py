"""Cover, light, switch and sensor behaviour against the simulated device."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.mysmartwindow.const import CLOUD_API_URL, DOMAIN
from custom_components.mysmartwindow.cover import device_to_ha, ha_to_device
from custom_components.mysmartwindow.sensor import pressure_hpa

from .simulator import FakeWindow, cloud_buildings


def last(window: FakeWindow, op: int) -> dict:
    """Return the last request with a given op (HA re-reads state after commands)."""
    return next(r for r in reversed(window.requests) if r["op"] == op)


COVER = "cover.salon_ventana"
BASIC_COVER = "cover.cocina_ventana"
LIGHT = "light.salon_ventana"
SWITCH = "switch.salon_ventana"
TEMP = "sensor.salon_ventana_temperatura"
HUMIDITY = "sensor.salon_ventana_humedad"


async def _poll(hass: HomeAssistant, seconds: int = 20) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


async def _call(hass: HomeAssistant, domain: str, service: str, **data: Any) -> None:
    await hass.services.async_call(domain, service, data, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)


async def _setup(hass: HomeAssistant, aioclient_mock, data: list) -> MockConfigEntry:
    """Set up the integration with custom cloud data."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(CLOUD_API_URL, json={"Remote_Data": {"Creator_Buildings": data}})
    entry = MockConfigEntry(
        domain=DOMAIN, data={"cloud_token": "t", "devices": data}, minor_version=2
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _full(data: list) -> dict:
    return data[0]["Home"]["Rooms"][0]["Windows"][0]


def _basic(data: list) -> dict:
    return data[0]["Home"]["Rooms"][1]["Windows"][0]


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
    """Setting 75 % sends 30 and the blind is followed until it stops there."""
    await _call(hass, "cover", "set_cover_position", entity_id=COVER, position=75)
    assert last(fake_window, 63)["args"] == 30
    state = hass.states.get(COVER)
    assert state.attributes["current_position"] == 75
    assert state.state == "open"  # no longer opening/closing
    await _poll(hass)
    assert hass.states.get(COVER).attributes["current_position"] == 75


async def test_cover_open_close_stop(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Open/close/stop send the documented operations and refresh the state."""
    await _call(hass, "cover", "close_cover", entity_id=COVER)
    assert 8 in fake_window.ops()
    assert hass.states.get(COVER).state == "closed"
    await _call(hass, "cover", "open_cover", entity_id=COVER)
    assert 7 in fake_window.ops()
    assert hass.states.get(COVER).state == "open"
    assert hass.states.get(COVER).attributes["current_position"] == 100
    await _call(hass, "cover", "stop_cover", entity_id=COVER)
    assert 9 in fake_window.ops()


async def test_cover_movement_is_shown_live(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """After a command the position is read every second while it changes."""
    seen: list[tuple[str, int | None]] = []

    def _record(event: Event) -> None:
        new = event.data["new_state"]
        if event.data["entity_id"] == COVER and new is not None:
            seen.append((new.state, new.attributes.get("current_position")))

    hass.bus.async_listen("state_changed", _record)
    fake_window.position_steps = [60, 90, 110, 120, 120, 120, 120]
    await _call(hass, "cover", "close_cover", entity_id=COVER)

    closing = [p for state, p in seen if state == "closing" and p is not None]
    assert closing == sorted(closing, reverse=True)  # going down
    assert {25, 8} & set(closing)  # intermediate positions shown
    assert set(state for state, _ in seen[:-1]) == {"closing"}
    assert seen[-1] == ("closed", 0)
    assert fake_window.ops().count(6) >= 4


async def test_cover_keeps_moving_state_until_the_device_reports(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Real devices report the old position until the blind stops."""
    seen: list[tuple[str, int | None]] = []

    def _record(event: Event) -> None:
        new = event.data["new_state"]
        if event.data["entity_id"] == COVER and new is not None:
            seen.append((new.state, new.attributes.get("current_position")))

    await _poll(hass)
    hass.bus.async_listen("state_changed", _record)
    # 50 % open (60); five reads still say 60, then the final 0 (open).
    fake_window.position_steps = [60, 60, 60, 60, 60, 0, 0, 0, 0]
    await _call(hass, "cover", "open_cover", entity_id=COVER)

    # Shown opening the whole time, never stopped half-way, then open.
    states = [state for state, _ in seen]
    assert set(states[:-1]) == {"opening"}
    assert seen[-1] == ("open", 100)
    assert fake_window.ops().count(6) >= 8


async def test_cover_reversed_while_moving(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Interrupting a movement reports where it stopped, not the end: keep going."""
    seen: list[tuple[str, int | None]] = []

    def _record(event: Event) -> None:
        new = event.data["new_state"]
        if event.data["entity_id"] == COVER and new is not None:
            seen.append((new.state, new.attributes.get("current_position")))

    await _poll(hass)
    hass.bus.async_listen("state_changed", _record)
    # Was closing; open is pressed: first the stop point (25 %), then 100 %.
    fake_window.position_steps = [90, 90, 90, 0]
    await _call(hass, "cover", "open_cover", entity_id=COVER)
    states = [state for state, _ in seen]
    assert set(states[:-1]) == {"opening"}
    assert ("opening", 25) in seen
    assert seen[-1] == ("open", 100)


async def test_cover_stopped_half_way_from_the_wall(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """If the blind stops short of the target, following ends after a while."""
    await _poll(hass)
    fake_window.position_steps = [90] * 2000
    await _call(hass, "cover", "open_cover", entity_id=COVER)
    state = hass.states.get(COVER)
    assert state.state == "open"
    assert state.attributes["current_position"] == 25
    fake_window.position_steps = []


async def test_cover_already_at_target(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Opening a blind that is already open stops following it quickly."""
    fake_window.state[6] = 0
    await _poll(hass)
    sent = len(fake_window.requests)
    await _call(hass, "cover", "open_cover", entity_id=COVER)
    assert fake_window.ops()[sent:].count(6) <= 4
    assert hass.states.get(COVER).state == "open"


async def test_cover_busy_is_reported_to_the_user(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    fake_window: FakeWindow,
    caplog,
) -> None:
    """{"ack": false} to a command means busy: an error, not a token problem."""
    fake_window.busy_ops = {63}
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, "cover", "set_cover_position", entity_id=COVER, position=10)
    assert err.value.translation_key == "busy"
    assert "home token may have changed" not in caplog.text
    assert hass.states.get(COVER).state != STATE_UNAVAILABLE


async def test_command_error_reply(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """An error reply to a command means the operation is not supported."""
    fake_window.error_ops = {9}
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, "cover", "stop_cover", entity_id=COVER)
    assert err.value.translation_key == "not_supported"


async def test_command_to_offline_device(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    fake_window: FakeWindow,
) -> None:
    """A command that gets no answer raises and marks the entity unavailable."""
    fake_window.mode = "silent"
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, "cover", "close_cover", entity_id=COVER)
    assert err.value.translation_key == "not_responding"
    assert hass.states.get(COVER).state == STATE_UNAVAILABLE
    # Back online: the next poll makes it available again.
    fake_window.mode = "ok"
    await _poll(hass, 40)
    await _call(hass, "cover", "close_cover", entity_id=COVER)
    assert hass.states.get(COVER).state == "closed"


async def test_rejected_token_is_detected_by_polling(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    fake_window: FakeWindow,
    caplog,
) -> None:
    """A changed token rejects every read: logged and unavailable."""
    fake_window.mode = "reject"
    await _poll(hass)
    assert "rejected the request; the home token may have changed" in caplog.text
    assert hass.states.get(COVER).state == STATE_UNAVAILABLE


async def test_only_the_latest_queued_command_is_sent(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Commands sent while the device is busy: only the newest one goes out."""
    fake_window.delay = 0.2
    sent = len(fake_window.requests)
    await asyncio.gather(
        hass.services.async_call(
            "cover", "close_cover", {"entity_id": COVER}, blocking=True
        ),
        hass.services.async_call(
            "cover", "open_cover", {"entity_id": COVER}, blocking=True
        ),
        hass.services.async_call(
            "cover", "stop_cover", {"entity_id": COVER}, blocking=True
        ),
    )
    commands = [op for op in fake_window.ops()[sent:] if op in (7, 8, 9)]
    assert commands == [8, 9]
    fake_window.delay = 0
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_cover_without_position_service(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock
) -> None:
    """Without S13 the blind only opens, closes and stops, and is not polled."""
    data = cloud_buildings()
    _basic(data)["Services"] = ["S3"]
    await _setup(hass, aioclient_mock, data)
    state = hass.states.get(BASIC_COVER)
    assert state.attributes["supported_features"] == 1 | 2 | 8
    assert state.attributes.get("assumed_state") is True
    await _call(hass, "cover", "close_cover", entity_id=BASIC_COVER)
    assert last(fake_window, 8)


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
    await _call(hass, "switch", "turn_on", entity_id=SWITCH)
    assert 54 in fake_window.ops()
    assert hass.states.get(SWITCH).state == "on"
    await _call(hass, "switch", "turn_off", entity_id=SWITCH)
    assert 53 in fake_window.ops()
    assert hass.states.get(SWITCH).state == "off"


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


async def test_light_state_and_color(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """On/off plus the app's 8 colours as effects; no colour wheel."""
    state = hass.states.get(LIGHT)
    assert state.state == "on"
    assert state.attributes["supported_color_modes"] == ["onoff"]
    assert state.attributes["effect_list"] == [
        "Rojo",
        "Amarillo",
        "Verde",
        "Naranja",
        "Blanco",
        "Azul",
        "Violeta",
        "Rosa",
    ]
    assert state.attributes["effect"] == "Azul"


async def test_light_turn_on_with_color_and_off(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """From off: ON, then the colour number; off sends OFF."""
    await _call(hass, "light", "turn_off", entity_id=LIGHT)
    assert 61 in fake_window.ops()
    assert hass.states.get(LIGHT).state == "off"

    await _call(hass, "light", "turn_on", entity_id=LIGHT, effect="Verde")
    ops = fake_window.ops()
    assert ops.index(60, ops.index(61)) < ops.index(65)
    assert last(fake_window, 65)["args"] == 3
    state = hass.states.get(LIGHT)
    assert state.state == "on"
    assert state.attributes["effect"] == "Verde"
    await _poll(hass)
    assert hass.states.get(LIGHT).attributes["effect"] == "Verde"


async def test_light_color_change_when_on_does_not_resend_on(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Changing colour on a lit LED only sends the colour."""
    count = fake_window.ops().count(60)
    await _call(hass, "light", "turn_on", entity_id=LIGHT, effect="Rosa")
    assert fake_window.ops().count(60) == count
    assert last(fake_window, 65)["args"] == 8


async def test_light_turn_on_always_sends_on(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Turn on (without colour) is sent even if HA believes the LED is on."""
    count = fake_window.ops().count(60)
    await _call(hass, "light", "turn_on", entity_id=LIGHT)
    assert fake_window.ops().count(60) == count + 1


async def test_light_unknown_color(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """A colour that is not one of the 8 is refused without sending anything."""
    sent = len(fake_window.requests)
    with pytest.raises(HomeAssistantError):
        await _call(hass, "light", "turn_on", entity_id=LIGHT, effect="Morado")
    assert 65 not in fake_window.ops()[sent:]


async def test_light_without_colors(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock
) -> None:
    """Devices that do not report the colour (op 68) are on/off only."""
    data = cloud_buildings()
    _full(data)["Sensors"] = [s for s in _full(data)["Sensors"] if s["Op"] != 68]
    await _setup(hass, aioclient_mock, data)
    state = hass.states.get(LIGHT)
    assert state.state == "on"
    assert "effect_list" not in state.attributes
    await _poll(hass)
    assert 68 not in fake_window.ops()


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
        assert light.attributes["effect"] == "Azul"  # last known colour
    assert "is not responding" not in caplog.text
    assert "without data" not in caplog.text


async def test_light_bad_color_reply(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Unknown or invalid colour numbers keep the previous colour."""
    fake_window.state[68] = 42
    await _poll(hass)
    assert hass.states.get(LIGHT).attributes["effect"] == "Azul"
    fake_window.state[68] = "x"
    await _poll(hass, 40)
    assert hass.states.get(LIGHT).attributes["effect"] == "Azul"
    fake_window.state[66] = 0
    await _poll(hass, 60)
    assert hass.states.get(LIGHT).state == "off"


async def test_light_command_busy(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """A refused LED command is reported and the state does not change."""
    fake_window.busy_ops = {61}
    with pytest.raises(HomeAssistantError):
        await _call(hass, "light", "turn_off", entity_id=LIGHT)
    assert hass.states.get(LIGHT).state == "on"


# --- Sensors -----------------------------------------------------------------


def test_pressure_conversion() -> None:
    """Pa (real devices) become hPa; values already in hPa are kept."""
    assert pressure_hpa(101784) == 1017.8
    assert pressure_hpa(1013.2) == 1013.2
    assert pressure_hpa("x") is None


async def test_sensor_values_and_units(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """Sensors expose value, unit and device class."""
    temp = hass.states.get(TEMP)
    assert temp.state == "22.5"
    assert temp.attributes["unit_of_measurement"] == "°C"
    assert temp.attributes["device_class"] == "temperature"
    assert temp.attributes["state_class"] == "measurement"
    hum = hass.states.get(HUMIDITY)
    assert hum.state == "48.0"
    assert hum.attributes["unit_of_measurement"] == "%"
    co2 = hass.states.get("sensor.salon_ventana_co2")
    assert co2.state == "650"
    assert co2.attributes["unit_of_measurement"] == "ppm"
    pressure = hass.states.get("sensor.salon_ventana_presion")
    assert pressure.state == "1017.8"
    assert pressure.attributes["unit_of_measurement"] == "hPa"
    assert pressure.attributes["device_class"] == "pressure"


async def test_opening_sensor_and_display(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Opening shows Cerrada/Abierta; decimals and icons as in the app."""
    opening = "sensor.salon_ventana_apertura"
    await _poll(hass)
    state = hass.states.get(opening)
    assert state.state == "Cerrada"
    assert state.attributes["options"] == ["Cerrada", "Abierta"]
    assert state.attributes["icon"] == "mdi:window-closed-variant"
    fake_window.state[2] = 1
    await _poll(hass, 40)
    state = hass.states.get(opening)
    assert state.state == "Abierta"
    assert state.attributes["icon"] == "mdi:window-open-variant"
    registry = er.async_get(hass)
    humidity = registry.async_get(HUMIDITY)
    assert humidity.options["sensor"]["suggested_display_precision"] == 0
    assert hass.states.get("sensor.salon_ventana_iaq").attributes["icon"] == (
        "mdi:air-filter"
    )


@pytest.mark.parametrize(
    ("op", "value", "text"),
    [
        (71, 50, "Excelente"),
        (71, 51, "Buena"),
        (71, 351, "Contaminación extrema"),
        (58, 600, "Aire fresco"),
        (58, 2001, "Reducir exposición"),
        (59, 0.22, "Ideal"),
        (59, 0.5, "Buena"),
        (59, 6, "Alta"),
        (59, 0, None),
        (58, 777, None),
        (71, "x", None),
    ],
)
def test_air_levels(op: int, value, text) -> None:
    """Thresholds and texts of the MySmartWindow app."""
    from custom_components.mysmartwindow.sensor import air_level

    level = air_level(op, value)
    assert (level[0] if level else None) == text


async def test_air_quality_level_sensors(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """IAQ, CO2 and VOC levels with the texts and colours of the app."""
    fake_window.state.update({71: 180, 58: 650, 59: 0.5})
    await _poll(hass)
    iaq = hass.states.get("sensor.salon_ventana_calidad_del_aire")
    assert iaq.state == "Contaminación moderada"
    assert iaq.attributes["color"] == "#FF993B"
    assert iaq.attributes["valor"] == 180
    assert iaq.attributes["recomendacion"] == "Aumente la ventilación con aire puro"
    assert "Excelente" in iaq.attributes["options"]
    assert hass.states.get("sensor.salon_ventana_nivel_co2").state == "Nivel normal"
    assert hass.states.get("sensor.salon_ventana_nivel_voc").state == "Buena"
    # "Sin datos" in the app: unknown in Home Assistant.
    fake_window.state[59] = 0
    await _poll(hass, 40)
    assert hass.states.get("sensor.salon_ventana_nivel_voc").state == "unknown"
    assert hass.states.get("sensor.salon_ventana_voc").state == "unknown"


async def test_sensors_are_read_with_one_request(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """All readings come from OP_SENSORS (62), not one request per sensor."""
    sent = len(fake_window.requests)
    fake_window.state[4] = 19.0
    await _poll(hass)
    ops = fake_window.ops()[sent:]
    assert 62 in ops
    assert not set(ops) & {2, 4, 5, 58, 59, 71, 72}
    assert hass.states.get(TEMP).state == "19.0"


async def test_sensors_fall_back_to_single_reads(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Devices without OP_SENSORS are read one by one."""
    fake_window.error_ops = {62}
    fake_window.state[4] = 18.0
    await _poll(hass)
    assert 4 in fake_window.ops()
    assert hass.states.get(TEMP).state == "18.0"


async def test_zero_temperature_and_humidity_are_shown_as_reported(
    hass: HomeAssistant, setup_integration: MockConfigEntry, fake_window: FakeWindow
) -> None:
    """Readings are shown as the device reports them, also 0.0 with 0.0."""
    fake_window.state[4] = 0.0
    fake_window.state[5] = 0.0
    await _poll(hass)
    assert hass.states.get(TEMP).state == "0.0"
    assert hass.states.get(HUMIDITY).state == "0.0"
    # Also when read one by one.
    fake_window.state[4] = 21.0
    fake_window.state[5] = 45.0
    await _poll(hass, 40)
    assert hass.states.get(TEMP).state == "21.0"
    fake_window.error_ops = {62}
    fake_window.state[4] = 0.0
    fake_window.state[5] = 0.0
    await _poll(hass, 60)
    assert hass.states.get(TEMP).state == "0.0"
    assert hass.states.get(HUMIDITY).state == "0.0"


async def test_error_reply_is_not_reported_as_token_problem(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    fake_window: FakeWindow,
    caplog,
) -> None:
    """{"error": ..., "ack": false} is an operation error, not a rejected token."""
    fake_window.error_ops = {62, 4}
    await _poll(hass)
    assert hass.states.get(TEMP).state == STATE_UNAVAILABLE
    assert "answered operation 4 with an error" in caplog.text
    assert "home token may have changed" not in caplog.text
    # Other entities of the same device keep working.
    assert hass.states.get(COVER).state == "open"


async def test_sensor_without_data_is_unavailable_and_logged_once(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    fake_window: FakeWindow,
    caplog,
) -> None:
    """A device that has no such reading answers empty: logged once."""
    fake_window.error_ops = {62}
    fake_window.empty_ops = {4}
    await _poll(hass)
    await _poll(hass, 40)
    assert hass.states.get(TEMP).state == STATE_UNAVAILABLE
    assert caplog.text.count("answered operation 4 without data") == 1
    assert "Temperatura (127.0.0.1) is not responding" not in caplog.text
    assert hass.states.get(COVER).state == "open"


async def test_ip_sensor(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """Each device shows its IP as a diagnostic sensor."""
    assert hass.states.get("sensor.salon_ventana_ip").state == "127.0.0.1"
    assert hass.states.get("sensor.cocina_ventana_ip").state == "127.0.0.2"
    entry = er.async_get(hass).async_get("sensor.salon_ventana_ip")
    assert entry.entity_category is er.EntityCategory.DIAGNOSTIC


async def test_extra_readings_are_created_disabled(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock
) -> None:
    """Ops shown by other entities or undocumented exist but are not polled."""
    data = cloud_buildings()
    _full(data)["Sensors"] = [
        {"Op": op, "Value": 0} for op in (2, "4", 6, 55, 66, 68, 74, 503, 605, 613)
    ]
    entry = await _setup(hass, aioclient_mock, data)

    registry = er.async_get(hass)
    sensors = {
        e.entity_id: e.disabled_by
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        if e.domain == "sensor" and not e.entity_id.endswith("_ip")
    }
    disabled = er.RegistryEntryDisabler.INTEGRATION
    assert sensors == {
        # From the enabled services S1, S2 and S7.
        "sensor.salon_ventana_apertura": None,
        "sensor.salon_ventana_temperatura": None,
        "sensor.salon_ventana_humedad": None,
        "sensor.salon_ventana_co2": None,
        "sensor.salon_ventana_voc": None,
        "sensor.salon_ventana_iaq": None,
        "sensor.salon_ventana_presion": None,
        # Levels as in the app, for IAQ, CO2 and VOC.
        "sensor.salon_ventana_calidad_del_aire": None,
        "sensor.salon_ventana_nivel_co2": None,
        "sensor.salon_ventana_nivel_voc": None,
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


async def test_readings_of_disabled_services_are_not_enabled(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock
) -> None:
    """A reading listed by the cloud whose service is disabled stays disabled."""
    data = cloud_buildings()
    _full(data)["Configuration"]["e_services"] = '["S3","S13"]'
    entry = await _setup(hass, aioclient_mock, data)
    registry = er.async_get(hass)
    enabled = sorted(
        e.entity_id
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        if e.domain == "sensor" and e.disabled_by is None
    )
    assert enabled == ["sensor.cocina_ventana_ip", "sensor.salon_ventana_ip"]
    # No light and no tilt-and-turn switch without S9 and S5.
    assert hass.states.get(LIGHT) is None
    assert hass.states.get(SWITCH) is None


async def test_sensor_without_op_is_skipped(
    hass: HomeAssistant, fake_window: FakeWindow, aioclient_mock
) -> None:
    """Malformed sensor entries from the cloud are ignored."""
    data = cloud_buildings()
    _full(data)["Sensors"] = [{"Value": 1}, "x", {"Op": True}]
    _basic(data)["Sensors"] = None
    await _setup(hass, aioclient_mock, data)
    names = hass.states.async_entity_ids("sensor")
    assert "sensor.salon_ventana_temperatura" in names
    assert not [n for n in names if "sensor_" in n.removeprefix("sensor.")]
