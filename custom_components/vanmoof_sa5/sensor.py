"""Sensor entities for VanMoof SA5."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfLength,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_TOPIC_SCAN, DOMAIN
from .coordinator import VanMoofDataUpdateCoordinator
from .entity import VanMoofEntity
from .protocol import certificate_role
from .readings import READINGS, Reading

_UNITS = {
    "temperature": (UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE),
    "humidity": (PERCENTAGE, SensorDeviceClass.HUMIDITY),
}


@dataclass(frozen=True, kw_only=True)
class VanMoofSensorDescription(SensorEntityDescription):
    value_fn: Callable[[Any], Any]
    always_available: bool = False


SENSORS: tuple[VanMoofSensorDescription, ...] = (
    VanMoofSensorDescription(
        key="battery",
        translation_key="battery",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda state: state.battery_level,
    ),
    VanMoofSensorDescription(
        key="module_battery",
        translation_key="module_battery",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda state: state.module_battery,
    ),
    VanMoofSensorDescription(
        key="distance",
        translation_key="distance",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda state: state.distance_km,
    ),
    VanMoofSensorDescription(
        key="power_level",
        translation_key="power_level",
        value_fn=lambda state: state.power_level,
    ),
    VanMoofSensorDescription(
        key="connection_state",
        translation_key="connection_state",
        always_available=True,
        value_fn=lambda state: state.connection_state,
    ),
    VanMoofSensorDescription(
        key="last_seen",
        translation_key="last_seen",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        always_available=True,
        value_fn=lambda state: state.last_seen,
    ),
    VanMoofSensorDescription(
        key="light_mode",
        translation_key="light_mode",
        value_fn=lambda state: state.light_mode,
    ),
    VanMoofSensorDescription(
        key="firmware_info",
        translation_key="firmware_info",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda state: state.firmware_info,
    ),
    VanMoofSensorDescription(
        key="errors",
        translation_key="errors",
        entity_category=EntityCategory.DIAGNOSTIC,
        always_available=True,
        value_fn=lambda state: state.errors,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: VanMoofDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[VanMoofSensor] = []
    for bike_id in coordinator.data.bikes:
        entities.extend(VanMoofSensor(coordinator, bike_id, description) for description in SENSORS)
    for bike_id in coordinator.data.bikes:
        async_add_entities(
            VanMoofReadingSensor(coordinator, bike_id, reading) for reading in READINGS
        )
    if entry.options.get(CONF_TOPIC_SCAN, False):
        entities.extend(
            VanMoofTopicScanSensor(coordinator, bike_id)
            for bike_id in coordinator.data.bikes
        )
    async_add_entities(entities)


class VanMoofSensor(VanMoofEntity, SensorEntity):
    """VanMoof sensor entity."""

    entity_description: VanMoofSensorDescription

    def __init__(
        self,
        coordinator: VanMoofDataUpdateCoordinator,
        bike_id: str,
        description: VanMoofSensorDescription,
    ) -> None:
        super().__init__(coordinator, bike_id)
        self.entity_description = description
        self._attr_unique_id = f"{bike_id}_{description.key}"

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.bike_state)

    @property
    def available(self) -> bool:
        return self.entity_description.always_available or self.bike_state.available


class VanMoofReadingSensor(VanMoofEntity, SensorEntity):
    """Sensor showing the latest value of one bike topic."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: VanMoofDataUpdateCoordinator,
        bike_id: str,
        reading: Reading,
    ) -> None:
        super().__init__(coordinator, bike_id)
        self._key = reading.key
        self._attr_unique_id = f"{bike_id}_{reading.key}"
        self._attr_translation_key = reading.key
        self._attr_entity_registry_enabled_default = reading.enabled
        if reading.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if reading.measurement:
            self._attr_state_class = SensorStateClass.MEASUREMENT
        if reading.key in _UNITS:
            unit, device_class = _UNITS[reading.key]
            self._attr_native_unit_of_measurement = unit
            self._attr_device_class = device_class

    @property
    def native_value(self) -> Any:
        item = self.bike_state.readings.get(self._key)
        return item[0] if item else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        item = self.bike_state.readings.get(self._key)
        return {"last_received": item[1].isoformat()} if item else {}

    @property
    def available(self) -> bool:
        return self.bike_state.available


class VanMoofTopicScanSensor(VanMoofEntity, SensorEntity):
    """Diagnostic sensor listing which probe topics the bike has answered."""

    _attr_has_entity_name = True
    _attr_translation_key = "topic_scan"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: VanMoofDataUpdateCoordinator, bike_id: str) -> None:
        super().__init__(coordinator, bike_id)
        self._attr_unique_id = f"{bike_id}_topic_scan"

    @property
    def native_value(self) -> int:
        return len(self.bike_state.probe)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        bike = self.coordinator.data.bikes[self._bike_id]
        return {
            "certificate_role": certificate_role(bike.certificate or ""),
            "power_state": self.bike_state.raw_topics.get(1),
            "topics": self.bike_state.probe,
        }

    @property
    def available(self) -> bool:
        return True
