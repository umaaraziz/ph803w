"""Binary sensor platform for PH-803W (probe in water, relay states)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import PH803WConfigEntry
from .entity import PH803WEntity
from .ph803w_client import PH803WMeasurement


@dataclass(frozen=True, kw_only=True)
class PH803WBinaryDescription(BinarySensorEntityDescription):
    """Describes a PH-803W binary sensor."""

    value_fn: Callable[[PH803WMeasurement], bool]


BINARY_SENSORS: tuple[PH803WBinaryDescription, ...] = (
    PH803WBinaryDescription(
        key="in_water",
        translation_key="in_water",
        icon="mdi:water-check",
        device_class=BinarySensorDeviceClass.MOISTURE,
        value_fn=lambda m: m.in_water,
    ),
    PH803WBinaryDescription(
        key="ph_on",
        translation_key="ph_on",
        icon="mdi:water-plus",
        device_class=BinarySensorDeviceClass.RUNNING,
        value_fn=lambda m: m.ph_on,
    ),
    PH803WBinaryDescription(
        key="orp_on",
        translation_key="orp_on",
        icon="mdi:water-plus",
        device_class=BinarySensorDeviceClass.RUNNING,
        value_fn=lambda m: m.orp_on,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PH803WConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the PH-803W binary sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        PH803WBinarySensor(coordinator, description)
        for description in BINARY_SENSORS
    )


class PH803WBinarySensor(PH803WEntity, BinarySensorEntity):
    """A PH-803W boolean status."""

    entity_description: PH803WBinaryDescription

    def __init__(self, coordinator, description: PH803WBinaryDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator.data)
