"""Environmental sensors of MySmartWindow windows."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import POLLING_INTERVAL, SENSOR_OPS
from .entity import MySmartWindowEntity
from .helpers import DEFAULT_WINDOW_NAME, iter_windows

SCAN_INTERVAL = timedelta(seconds=POLLING_INTERVAL)

_LOGGER = logging.getLogger(__name__)

# Same value as CONCENTRATION_PARTS_PER_MILLION (deprecated, removed in HA
# 2027.8) and UnitOfRatio.PARTS_PER_MILLION (not available in older releases).
PARTS_PER_MILLION = "ppm"

# op -> (label, device class, unit, state class). Units are only set where the
# documentation is unambiguous; the rest stay unitless until confirmed.
SENSOR_TYPES: dict[int, tuple[str, SensorDeviceClass | None, str | None]] = {
    2: ("Apertura", None, None),
    4: ("Temperatura", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS),
    5: ("Humedad", SensorDeviceClass.HUMIDITY, PERCENTAGE),
    58: ("CO2", SensorDeviceClass.CO2, PARTS_PER_MILLION),
    59: ("VOC", None, None),
    71: ("IAQ", None, None),
    72: ("Presion", None, None),
}


def sensor_op(sensor: dict[str, Any]) -> int | None:
    """Return the operation of a cloud sensor entry as an int, if any."""
    op = sensor.get("Op")
    if isinstance(op, str) and op.isdigit():
        return int(op)
    return op if isinstance(op, int) else None


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up one sensor per supported reading reported by the cloud."""
    entities = []
    for home, room_name, window in iter_windows(entry.data.get("devices", [])):
        sensors = window.get("Sensors")
        if not isinstance(sensors, list):
            continue
        for sensor in sensors:
            if not isinstance(sensor, dict):
                continue
            if sensor_op(sensor) in SENSOR_OPS:
                entities.append(MySmartWindowSensor(window, sensor, home, room_name))
    if entities:
        async_add_entities(entities, update_before_add=True)


class MySmartWindowSensor(MySmartWindowEntity, SensorEntity):
    """One environmental reading of a window."""

    def __init__(
        self,
        window: dict[str, Any],
        sensor: dict[str, Any],
        home: dict[str, Any],
        room_name: str,
    ) -> None:
        """Initialise the sensor."""
        super().__init__(window, home, room_name)
        self._op = sensor_op(sensor)
        label, device_class, unit = SENSOR_TYPES[self._op]
        window_name = window.get("Name") or DEFAULT_WINDOW_NAME
        self._attr_name = f"{room_name} - {window_name} - {label}"
        # Stable across IP changes (migrated from "<ip>-<op>" in 1.0.6).
        self._attr_unique_id = f"{self._window_id}-{self._op}"
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit
        if isinstance(sensor.get("Value"), (int, float)):
            self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_native_value = sensor.get("Value")

    async def async_update(self) -> None:
        """Read the current value."""
        response = await self._async_request(self._op, newline=True, poll=True)
        if response is None or "value" not in response:
            return
        self._attr_native_value = response["value"]
