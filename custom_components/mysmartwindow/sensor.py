"""Environmental sensors of MySmartWindow windows."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfPressure,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    COMMANDS,
    POLLING_INTERVAL,
    SENSOR_OPS,
    SENSORS_CACHE,
    SERVICE_SENSOR_OPS,
)
from .entity import MySmartWindowEntity
from .helpers import (
    DEFAULT_WINDOW_NAME,
    iter_windows,
    sensor_op,
    window_sensor_ops,
    window_services,
    window_title,
)
from .protocol import async_send

SCAN_INTERVAL = timedelta(seconds=POLLING_INTERVAL)

_LOGGER = logging.getLogger(__name__)

# Same value as CONCENTRATION_PARTS_PER_MILLION (deprecated, removed in HA
# 2027.8) and UnitOfRatio.PARTS_PER_MILLION (not available in older releases).
PARTS_PER_MILLION = "ppm"

OP_SENSORS = COMMANDS["OP_SENSORS"]["op"]
OP_TEMPERATURE = COMMANDS["TEMPERATURE"]["op"]
OP_HUMIDITY = COMMANDS["HUMEDITY"]["op"]
OP_PRESSURE = COMMANDS["BAROMETRO"]["op"]

# op -> (label, device class, unit). Units are only set where the
# documentation is unambiguous; the rest stay unitless until confirmed.
SENSOR_TYPES: dict[int, tuple[str, SensorDeviceClass | None, str | None]] = {
    2: ("Apertura", None, None),
    4: ("Temperatura", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS),
    5: ("Humedad", SensorDeviceClass.HUMIDITY, PERCENTAGE),
    58: ("CO2", SensorDeviceClass.CO2, PARTS_PER_MILLION),
    59: ("VOC", None, None),
    71: ("IAQ", None, None),
    72: ("Presion", SensorDeviceClass.PRESSURE, UnitOfPressure.HPA),
    # Disabled by default: already shown by the cover, switch and light.
    6: ("Posicion persiana", None, None),
    55: ("Estado ventana", None, None),
    66: ("Estado LED", None, None),
    68: ("Color LED", None, None),
    # Disabled by default: not in the documentation.
    74: ("Micro apertura", None, None),
}

# Numeric readings kept as statistics.
MEASUREMENT_OPS = (4, 5, 58, 59, 71, 72)

# Decimals shown, as in the MySmartWindow app.
DISPLAY_PRECISION = {4: 1, 5: 0, 58: 0, 59: 1, 71: 0, 72: 0}

ICONS = {59: "mdi:molecule", 71: "mdi:air-filter"}

# Air quality levels shown by the MySmartWindow app (same thresholds, texts and
# colours on iOS and Android): op -> (label, icon, [(upper limit, text, colour)]).
LEVELS: dict[int, tuple[str, str, list[tuple[float, str, str]]]] = {
    71: (
        "Calidad del aire",
        "mdi:air-filter",
        [
            (50, "Excelente", "#BAEBA6"),
            (100, "Buena", "#9ED18C"),
            (150, "Ligeramente contaminado", "#DEC24F"),
            (200, "Contaminación moderada", "#FF993B"),
            (250, "Fuerte contaminación", "#F72E26"),
            (350, "Contaminación severa", "#C98ADB"),
            (float("inf"), "Contaminación extrema", "#BA804A"),
        ],
    ),
    58: (
        "Nivel CO2",
        "mdi:molecule-co2",
        [
            (600, "Aire fresco", "#9ED18C"),
            (1000, "Nivel normal", "#87B873"),
            (1500, "Aceptable", "#DEC24F"),
            (2000, "Negativo para la salud", "#FF993B"),
            (float("inf"), "Reducir exposición", "#F72E26"),
        ],
    ),
    59: (
        "Nivel VOC",
        "mdi:molecule",
        [
            (0.22, "Ideal", "#9ED18C"),
            (0.66, "Buena", "#87B873"),
            (2.2, "Moderada", "#DEC24F"),
            (5.5, "Elevada", "#FF993B"),
            (float("inf"), "Alta", "#F72E26"),
        ],
    ),
}

# What each IAQ level means and what to do (texts of the app).
IAQ_ADVICE: dict[str, tuple[str, str]] = {
    "Excelente": ("Aire puro; lo mejor para el bienestar", "No se necesitan medidas"),
    "Buena": (
        "Sin irritación ni impacto en el bienestar",
        "No se necesitan medidas",
    ),
    "Ligeramente contaminado": (
        "Posible reducción de bienestar",
        "Se recomienda ventilar",
    ),
    "Contaminación moderada": (
        "Es posible una irritación más significativa",
        "Aumente la ventilación con aire puro",
    ),
    "Fuerte contaminación": (
        "Puede provocar dolor de cabeza según los VOC presentes",
        "Optimice la ventilación",
    ),
    "Contaminación severa": (
        "Posible problema de salud si hay VOC nocivos presentes",
        "Identifique el foco de contaminación; maximice la ventilación",
    ),
    "Contaminación extrema": (
        "Dolores de cabeza, posibles efectos neurotóxicos",
        "Evite la exposición y maximice la ventilación",
    ),
}

# The app shows "sin datos" for these readings (sensor not ready).
NO_DATA = {58: (777,), 59: (777, 0), 71: (777,)}


def air_level(op: int, value: Any) -> tuple[str, str] | None:
    """Return (text, colour) of the app level for a reading, or None."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number in NO_DATA.get(op, ()) or number < 0:
        return None
    for limit, text, colour in LEVELS[op][2]:
        if number <= limit:
            return text, colour
    return None  # pragma: no cover - the last limit is infinite


# Opening sensor (S1, op 2): window sash closed or open.
OP_OPENING = 2
OPENING_STATES = {0: "Cerrada", 1: "Abierta"}


def pressure_hpa(value: Any) -> float | None:
    """Devices report pressure in Pa (e.g. 101784); some firmwares in hPa."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number > 2000:
        number /= 100
    return round(number, 1)


class SensorReader:
    """Read all the sensors of one window with a single OP_SENSORS request.

    The reply ``{"data": [{"op": 4, "value": 22.1, "ack": true}, ...]}`` is
    shared by every sensor of the window for SENSORS_CACHE seconds, so a
    poll cycle costs one request instead of one per sensor.
    """

    def __init__(self, host: str, bearer: str) -> None:
        """Initialise for one device."""
        self._host = host
        self._bearer = bearer
        self._lock = asyncio.Lock()
        self._time = 0.0
        self._response: dict[str, Any] | None = None
        self._values: dict[int, Any] = {}

    async def async_read(self) -> tuple[dict[str, Any] | None, dict[int, Any]]:
        """Return the raw reply (None = offline) and the values by op."""
        async with self._lock:
            if time.monotonic() - self._time >= SENSORS_CACHE:
                self._response = await async_send(
                    self._host, self._bearer, OP_SENSORS, newline=True, poll=True
                )
                self._values = self._parse(self._response)
                self._time = time.monotonic()
            return self._response, self._values

    @staticmethod
    def _parse(response: dict[str, Any] | None) -> dict[int, Any]:
        values: dict[int, Any] = {}
        data = response.get("data") if isinstance(response, dict) else None
        if not isinstance(data, list):
            return values
        for item in data:
            if not isinstance(item, dict) or item.get("ack") is False:
                continue
            op = sensor_op({"Op": item.get("op")})
            if op is not None and "value" in item:
                values[op] = item["value"]
        # Some devices answer temperature and humidity 0.0 together now and
        # then: a reading that cannot be real, so it is skipped.
        if values.get(OP_TEMPERATURE) == 0 and values.get(OP_HUMIDITY) == 0:
            values.pop(OP_TEMPERATURE)
            values.pop(OP_HUMIDITY)
            values[-1] = True  # marker: the device answered
        return values


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up the sensors of each window.

    Readings of the enabled services (S1 opening, S2 temperature/humidity,
    S7 air quality) are created enabled. Other operations listed by the cloud
    are created disabled so that they are not polled unless the user enables
    them. Each window also gets a diagnostic sensor with its IP.
    """
    enabled: list[SensorEntity] = []
    disabled: list[SensorEntity] = []
    for home, room_name, window in iter_windows(entry.data.get("devices", [])):
        service_ops = [
            op
            for service in window_services(window)
            for op in SERVICE_SENSOR_OPS.get(service, ())
        ]
        ops = list(dict.fromkeys(service_ops + window_sensor_ops(window)))
        reader = SensorReader(window.get("Ip") or "0.0.0.0", home.get("Bearer", ""))
        initial = {
            sensor_op(s): s.get("Value")
            for s in window.get("Sensors") or []
            if isinstance(s, dict)
        }
        for op in ops:
            sensor = MySmartWindowSensor(
                window, op, home, room_name, reader, initial.get(op)
            )
            sensor._attr_entity_registry_enabled_default = (
                op in SENSOR_OPS and op in service_ops
            )
            (enabled if sensor.entity_registry_enabled_default else disabled).append(
                sensor
            )
            if op in LEVELS and sensor.entity_registry_enabled_default:
                enabled.append(
                    MySmartWindowLevelSensor(
                        window, op, home, room_name, reader, initial.get(op)
                    )
                )
        enabled.append(MySmartWindowIpSensor(window, home, room_name))
    if enabled:
        async_add_entities(enabled, update_before_add=True)
    if disabled:
        # No initial read: Home Assistant would query them once at every start
        # even while disabled. If the user enables one, it is polled normally.
        async_add_entities(disabled)


class MySmartWindowSensor(MySmartWindowEntity, SensorEntity):
    """One environmental reading of a window."""

    def __init__(
        self,
        window: dict[str, Any],
        op: int,
        home: dict[str, Any],
        room_name: str,
        reader: SensorReader,
        initial: Any = None,
    ) -> None:
        """Initialise the sensor."""
        super().__init__(window, home, room_name)
        self._op = op
        self._reader = reader
        label, device_class, unit = SENSOR_TYPES.get(op, (f"Sensor {op}", None, None))
        window_name = window.get("Name") or DEFAULT_WINDOW_NAME
        self._attr_name = f"{room_name} - {window_name} - {label}"
        # Stable across IP changes (migrated from "<ip>-<op>" in 1.0.6).
        self._attr_unique_id = f"{self._window_id}-{op}"
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit
        if op == OP_OPENING:
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = list(OPENING_STATES.values())
        elif op in MEASUREMENT_OPS or isinstance(initial, (int, float)):
            self._attr_state_class = SensorStateClass.MEASUREMENT
        if op in DISPLAY_PRECISION:
            self._attr_suggested_display_precision = DISPLAY_PRECISION[op]
        if op in ICONS:
            self._attr_icon = ICONS[op]
        self._attr_native_value = self._convert(initial)

    @property
    def icon(self) -> str | None:
        """Open or closed window icon for the opening sensor."""
        if self._op == OP_OPENING:
            if self._attr_native_value == OPENING_STATES[1]:
                return "mdi:window-open-variant"
            return "mdi:window-closed-variant"
        return super().icon

    def _convert(self, value: Any) -> Any:
        if value is None:
            return None
        if self._op == OP_PRESSURE:
            return pressure_hpa(value)
        if self._op == OP_OPENING:
            try:
                return OPENING_STATES.get(int(value))
            except (TypeError, ValueError):
                return None
        if value in NO_DATA.get(self._op, ()):
            return None
        return value

    async def async_update(self) -> None:
        """Read the current value (all sensors at once, one by one as fallback)."""
        response, values = await self._reader.async_read()
        if response is None:
            self._handle_response(self._op, None)
            return
        if self._op in values:
            self._set_problem(None, self._op)
            self._attr_native_value = self._convert(values[self._op])
            return
        if values.get(-1) and self._op in (OP_TEMPERATURE, OP_HUMIDITY):
            # Discarded 0.0 reading: keep the last value.
            self._set_problem(None, self._op)
            return
        # The device does not support OP_SENSORS or left this reading out.
        single = await self._async_request(self._op, newline=True, poll=True)
        if single is None or "value" not in single:
            return
        value = single["value"]
        if self._op in (OP_TEMPERATURE, OP_HUMIDITY) and value == 0:
            return
        self._attr_native_value = self._convert(value)


class MySmartWindowLevelSensor(MySmartWindowSensor):
    """Air quality level of a reading, with the texts and colours of the app."""

    def __init__(
        self,
        window: dict[str, Any],
        op: int,
        home: dict[str, Any],
        room_name: str,
        reader: SensorReader,
        initial: Any = None,
    ) -> None:
        """Initialise from the reading it describes."""
        self._level: tuple[str, str] | None = None
        self._reading: Any = None
        super().__init__(window, op, home, room_name, reader, initial)
        label, icon, levels = LEVELS[op]
        window_name = window.get("Name") or DEFAULT_WINDOW_NAME
        self._attr_name = f"{room_name} - {window_name} - {label}"
        self._attr_unique_id = f"{self._window_id}-{op}-nivel"
        self._attr_device_class = SensorDeviceClass.ENUM
        self._attr_options = [text for _limit, text, _colour in levels]
        self._attr_native_unit_of_measurement = None
        self._attr_state_class = None
        self._attr_suggested_display_precision = None
        self._attr_icon = icon
        self._attr_entity_registry_enabled_default = True

    def _convert(self, value: Any) -> Any:
        self._reading = value
        self._level = air_level(self._op, value)
        return self._level[0] if self._level else None

    @property
    def icon(self) -> str | None:
        """Fixed icon per level sensor."""
        return self._attr_icon

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Colour of the level in the app, the reading and, for IAQ, advice."""
        if self._level is None:
            return None
        text, colour = self._level
        attributes: dict[str, Any] = {"color": colour, "valor": self._reading}
        if text in IAQ_ADVICE:
            attributes["descripcion"], attributes["recomendacion"] = IAQ_ADVICE[text]
        return attributes


class MySmartWindowIpSensor(MySmartWindowEntity, SensorEntity):
    """IP address of the device (diagnostic, from the cloud)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_should_poll = False
    _attr_icon = "mdi:ip-network"

    def __init__(
        self, window: dict[str, Any], home: dict[str, Any], room_name: str
    ) -> None:
        """Initialise the sensor."""
        super().__init__(window, home, room_name)
        self._attr_name = f"{window_title(room_name, window)} - IP"
        self._attr_unique_id = f"{self._window_id}-ip"
        self._attr_native_value = window.get("Ip")
