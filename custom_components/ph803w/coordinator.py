"""Coordinator that maintains the persistent PH-803W connection."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import DOMAIN, FIRST_DATA_TIMEOUT, RECONNECT_BACKOFF
from .ph803w_client import (
    PH803WAuthError,
    PH803WClient,
    PH803WError,
    PH803WMeasurement,
)

_LOGGER = logging.getLogger(__name__)


class PH803WCoordinator(DataUpdateCoordinator[PH803WMeasurement]):
    """Push-based coordinator.

    The device streams data on its own schedule (and requires a 4s ping), so
    rather than polling we keep a long-lived connection in a background task
    and feed each measurement to the entities via ``async_set_updated_data``.
    """

    def __init__(self, hass: HomeAssistant, host: str, port: int) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN)
        self.host = host
        self.port = port
        self.passcode: str | None = None
        self._client = PH803WClient(host, port)
        self._runner: asyncio.Task | None = None
        self._first_data = asyncio.Event()

    async def async_start(self) -> None:
        """Start the background connection task and wait for the first reading."""
        self._runner = self.config_entry.async_create_background_task(
            self.hass, self._run(), name=f"{DOMAIN}_{self.host}"
        )
        try:
            await asyncio.wait_for(self._first_data.wait(), FIRST_DATA_TIMEOUT)
        except asyncio.TimeoutError as err:
            await self.async_stop()
            raise PH803WError(
                f"No data received from {self.host} within {FIRST_DATA_TIMEOUT}s"
            ) from err

    async def async_stop(self) -> None:
        """Cancel the background task and close the socket."""
        if self._runner is not None:
            self._runner.cancel()
            try:
                await self._runner
            except asyncio.CancelledError:
                pass
            self._runner = None
        await self._client.async_disconnect()

    async def _run(self) -> None:
        """Connect/listen forever, reconnecting with back-off on failure."""
        failures = 0
        while True:
            try:
                self.passcode = await self._client.async_connect()
                failures = 0
                _LOGGER.info("Connected to PH-803W at %s", self.host)
                await self._client.async_listen(self._handle_measurement)
                # async_listen returning means a clean disconnect.
                raise PH803WError("Connection closed by device")
            except asyncio.CancelledError:
                raise
            except PH803WAuthError as err:
                # A bad passcode will not fix itself by retrying quickly.
                _LOGGER.error("Authentication failed for %s: %s", self.host, err)
                self._set_unavailable(err)
            except (PH803WError, OSError) as err:
                _LOGGER.warning("PH-803W %s connection lost: %s", self.host, err)
                self._set_unavailable(err)

            await self._client.async_disconnect()
            delay = RECONNECT_BACKOFF[min(failures, len(RECONNECT_BACKOFF) - 1)]
            failures += 1
            _LOGGER.debug("Reconnecting to %s in %ss", self.host, delay)
            await asyncio.sleep(delay)

    @callback
    def _handle_measurement(self, measurement: PH803WMeasurement) -> None:
        """Push a new measurement to the entities."""
        if not self._first_data.is_set():
            self._first_data.set()
        self.async_set_updated_data(measurement)

    @callback
    def _set_unavailable(self, err: Exception) -> None:
        """Mark entities unavailable without dropping the last known values."""
        self.last_update_success = False
        self.last_exception = err
        self.async_update_listeners()

    async def async_validate(self) -> str:
        """Used by the config flow: connect once and return the passcode."""
        try:
            passcode = await self._client.async_connect()
        finally:
            await self._client.async_disconnect()
        return passcode
