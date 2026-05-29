"""The PH-803W integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import CONF_PORT, DEFAULT_TCP_PORT
from .coordinator import PH803WCoordinator
from .ph803w_client import PH803WError

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]

type PH803WConfigEntry = ConfigEntry[PH803WCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: PH803WConfigEntry) -> bool:
    """Set up PH-803W from a config entry."""
    coordinator = PH803WCoordinator(
        hass,
        host=entry.data[CONF_HOST],
        port=entry.data.get(CONF_PORT, DEFAULT_TCP_PORT),
    )
    coordinator.config_entry = entry

    try:
        await coordinator.async_start()
    except PH803WError as err:
        raise ConfigEntryNotReady(str(err)) from err

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PH803WConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.async_stop()
    return unload_ok
