"""Sensor platform for PH-803W (pH and ORP/Redox)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfElectricPotential
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import PH803WConfigEntry
from .entity import PH803WEntity
from .ph803w_client import PH803WMeasurement


@dataclass(frozen=True, kw_only=True)
class PH803WSensorDescription(SensorEntityDescription):
    """Describes a PH-803W sensor."""

    value_fn: Callable[[PH803WMeasurement], float | int | None]


SENSORS: tuple[PH803WSensorDescription, ...] = (
    PH803WSensorDescription(
        key="ph",
        translation_key="ph",
        icon="mdi:ph",
        native_unit_of_measurement="pH",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda m: m.ph,
    ),
    PH803WSensorDescription(
        key="orp",
        translation_key="orp",
        icon="mdi:water-opacity",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.MILLIVOLT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda m: m.orp,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PH803WConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the PH-803W sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        PH803WSensor(coordinator, description) for description in SENSORS
    )


class PH803WSensor(PH803WEntity, SensorEntity):
    """A PH-803W measurement sensor."""

    entity_description: PH803WSensorDescription

    def __init__(self, coordinator, description: PH803WSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | int | None:
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator.data)
