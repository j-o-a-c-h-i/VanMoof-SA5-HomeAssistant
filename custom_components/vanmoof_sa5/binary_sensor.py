"""Binary sensors for VanMoof SA5."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import VanMoofDataUpdateCoordinator
from .entity import VanMoofEntity


@dataclass(frozen=True, kw_only=True)
class VanMoofBinarySensorDescription(BinarySensorEntityDescription):
    value_fn: Callable[[Any], Any]


BINARY_SENSORS: tuple[VanMoofBinarySensorDescription, ...] = (
    VanMoofBinarySensorDescription(
        key="locked",
        translation_key="locked",
        device_class=BinarySensorDeviceClass.LOCK,
        # For the lock device class "on" means unlocked.
        value_fn=lambda state: None if state.locked is None else not state.locked,
    ),
    VanMoofBinarySensorDescription(
        key="charging",
        translation_key="charging",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
        # Power state (topic 0x0001): 2 standby, 3 operational, 4 charging.
        value_fn=lambda state: _is_charging(state.raw_topics.get(1)),
    ),
    VanMoofBinarySensorDescription(
        key="in_range",
        translation_key="in_range",
        device_class=BinarySensorDeviceClass.PRESENCE,
        value_fn=lambda state: state.in_range,
    ),
)


def _is_charging(power_state: Any) -> bool | None:
    """Return True while the bike reports the charging power state."""
    if isinstance(power_state, bool) or not isinstance(power_state, int):
        return None
    return power_state == 4


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: VanMoofDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[VanMoofBinarySensor] = []
    for bike_id in coordinator.data.bikes:
        entities.extend(
            VanMoofBinarySensor(coordinator, bike_id, description)
            for description in BINARY_SENSORS
        )
    async_add_entities(entities)


class VanMoofBinarySensor(VanMoofEntity, BinarySensorEntity):
    """VanMoof binary sensor."""

    entity_description: VanMoofBinarySensorDescription

    def __init__(
        self,
        coordinator: VanMoofDataUpdateCoordinator,
        bike_id: str,
        description: VanMoofBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator, bike_id)
        self.entity_description = description
        self._attr_unique_id = f"{bike_id}_{description.key}"

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.bike_state)

    @property
    def available(self) -> bool:
        return self.bike_state.available or self.entity_description.key == "in_range"
