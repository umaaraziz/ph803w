"""Base entity for PH-803W entities."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import PH803WCoordinator


class PH803WEntity(CoordinatorEntity[PH803WCoordinator]):
    """Common base providing device info and a unique id."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: PH803WCoordinator, key: str) -> None:
        super().__init__(coordinator)
        passcode = coordinator.passcode or coordinator.host
        self._attr_unique_id = f"{passcode}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, passcode)},
            name=coordinator.config_entry.title,
            manufacturer="Gizwits / PH-803W",
            model="PH-803W",
            configuration_url=f"http://{coordinator.host}",
        )
