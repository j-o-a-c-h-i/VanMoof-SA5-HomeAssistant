"""Read-only values exposed as one sensor per bike topic.

Topic ids and names come from the S5 firmware 1.5.0 topic registry
(github.com/Knight1/vanmoof-s5-decomp). Only topics that an owner certificate
may read are listed as readings. The integration only subscribes to them.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

MAX_STATE_LENGTH = 255


def number(value: object) -> float | int | None:
    """Return a finite number, else None."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return value if -1e12 < value < 1e12 else None


def temperature(value: object) -> float | None:
    """Return degrees Celsius, or None if missing or implausible."""
    result = number(value)
    if result is None or not -40 <= result <= 85:
        return None
    return round(float(result), 1)


def percentage(value: object) -> float | int | None:
    result = number(value)
    return result if result is not None and 0 <= result <= 100 else None


def field(key: str) -> Callable[[object], float | int | None]:
    """Pick one number out of a map value."""
    return lambda value: number(value.get(key)) if isinstance(value, dict) else None


def plain(value: object) -> str | float | int | None:
    """Show a value of unknown format as it arrived."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, int | float):
        return value
    if isinstance(value, bytes):
        value = value.hex()
    if not isinstance(value, str):
        value = json.dumps(value, sort_keys=True, default=str)
    return value[:MAX_STATE_LENGTH]


def switch(value: object) -> str | None:
    """Return on or off for a boolean flag."""
    if isinstance(value, bool) or value in (0, 1):
        return "on" if value else "off"
    return None


def names(mapping: dict[int, str]) -> Callable[[object], str | float | int | None]:
    """Translate known codes, keep unknown ones visible."""
    def decode(value: object) -> str | float | int | None:
        if isinstance(value, int) and not isinstance(value, bool) and value in mapping:
            return mapping[value]
        return plain(value)

    return decode


@dataclass(frozen=True, slots=True)
class Reading:
    """One sensor backed by one topic."""

    key: str
    topic: int
    name: str
    decode: Callable[[object], Any] = plain
    enabled: bool = True
    measurement: bool = False
    diagnostic: bool = False


def _module(key: str, topic: int, module: str, enabled: bool = False) -> Reading:
    return Reading(
        key, topic, f"device/{module}/status", enabled=enabled, diagnostic=True
    )


def _ride(key: str, topic: int, name: str, decode=number) -> Reading:
    # Not seen from a parked bike, so disabled until the topic scan shows data.
    return Reading(key, topic, name, decode, enabled=False, measurement=True)


READINGS: tuple[Reading, ...] = (
    # Environment sensors in the bike (sent irregularly).
    Reading("temperature", 0x0083, "ux/sensor/temperature", temperature, measurement=True),
    Reading("humidity", 0x0082, "ux/sensor/humidity", percentage, measurement=True),
    Reading("light_level", 0x0081, "ux/sensor/light", number, measurement=True),
    Reading("voc", 0x0084, "ux/sensor/air", field("voc"), measurement=True),
    Reading("nox", 0x0084, "ux/sensor/air", field("nox"), measurement=True),
    # State and settings.
    Reading("lock_state", 0x00A1, "ux/lock/info/state",
            names({1: "locked", 3: "unlocked", 5: "unlocked"})),
    Reading("gear", 0x00A8, "eshifter/gear"),
    Reading("region", 0x0061, "settings/region",
            names({0: "EU", 1: "US", 2: "JP", 3: "offroad"})),
    Reading("alarm_setting", 0x006E, "settings/alarm"),
    Reading("bell_sound", 0x0072, "settings/bell_sound",
            names({0: "ding_dong", 1: "party_horn", 2: "ping", 3: "vanmoof", 4: "ship_horn"})),
    Reading("brake_lights", 0x007B, "settings/brake_lights"),
    Reading("turning_lights", 0x007D, "settings/turning_lights"),
    Reading("shift_levels", 0x0068, "settings/shift_levels", enabled=False),
    # Module status.
    _module("battery_status", 0x0031, "battery_primary", enabled=True),
    _module("charger_status", 0x0033, "charger", enabled=True),
    _module("motor_status", 0x0039, "motor_control", enabled=True),
    _module("ble_status", 0x0030, "ble"),
    _module("secondary_battery_status", 0x0032, "battery_secondary"),
    _module("elock_status", 0x0034, "elock"),
    _module("eshifter_status", 0x0035, "eshifter"),
    _module("frontlight_status", 0x0036, "frontlight"),
    _module("bridge_status", 0x0037, "imx8_bridge"),
    _module("modem_status", 0x0038, "modem"),
    _module("motor_sensor_status", 0x003A, "motor_sensor"),
    _module("power_control_status", 0x003B, "power_control"),
    _module("power_pedal_status", 0x003C, "power_pedal"),
    _module("rearlight_status", 0x003D, "rearlight"),
    _module("user_ecu_status", 0x003E, "user_ecu"),
    # Ride data, mostly sent while riding. Units are not verified.
    _ride("speed", 0x0050, "ride/info/speed"),
    _ride("trip_distance", 0x0051, "ride/info/distance"),
    _ride("pedal_rpm", 0x0052, "ride/info/pedal_rpm"),
    _ride("motor_temperature", 0x0053, "ride/info/motor_temperature"),
    _ride("torque", 0x0054, "ride/info/torque"),
    _ride("motor_speed", 0x0055, "ride/info/motor_speed"),
    _ride("motor_current", 0x0056, "ride/info/motor_current"),
    _ride("brake_level", 0x0057, "ride/brake_level"),
    Reading("boost", 0x0060, "ride/boost", switch, enabled=False),
    _ride("calories", 0x0049, "ride/info/calories"),
)

# Subscribed first, in their own message: they are only forwarded now and then.
ENVIRONMENT_TOPICS: tuple[int, ...] = tuple(
    dict.fromkeys(
        item.topic for item in READINGS if item.name.startswith("ux/sensor/")
    )
)

SENSOR_TOPICS: tuple[int, ...] = tuple(dict.fromkeys(item.topic for item in READINGS))

# Exactly what 2.3.0b1 asked for, in its order, when it received environment
# values. The environment test requests only these besides the base topics.
ENVIRONMENT_TEST_TOPICS: tuple[int, ...] = (
    0x0019, 0x0027, 0x0053, 0x0081, 0x0082, 0x0083, 0x0084, 0x0031, 0x0033, 0x0039,
)

# The topic scan also reports battery temperatures, which an owner certificate
# is not expected to be allowed to read.
PROBE_TOPICS: dict[int, str] = {
    0x0019: "power/battery/primary/info/temperature",
    0x0027: "power/battery/lipo/info/temp",
    **{item.topic: item.name for item in READINGS},
}
