"""Async client for the PH-803W pool controller.

Implements the Gizwits GAgent WLAN protocol over TCP as reverse engineered in
https://github.com/Apollon77/node-ph803w (see its PROTOCOL.md) and ported to
Python originally by https://github.com/dala318/python_ph803w .

The device:
  * listens on TCP port 12416
  * requires a passcode handshake + login before it will stream data
  * pushes a measurement frame (cmd 0x91) whenever values change
  * closes the connection if it is not pinged (cmd 0x15) at least every ~4s
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import logging
from statistics import StatisticsError, mean, stdev

from .const import DEFAULT_TCP_PORT, PING_INTERVAL

_LOGGER = logging.getLogger(__name__)

# Static request frames (prefix 00 00 00 03 | len | flag 00 | cmd)
_FRAME_PREFIX = bytes.fromhex("00000003")
_MSG_PASSCODE_REQUEST = bytes.fromhex("0000000303000006")
_MSG_READ_STATUS = bytes.fromhex("000000030400009002")
_MSG_PING = bytes.fromhex("0000000303000015")

# Message command bytes (the two bytes after the flag)
_CMD_PASSCODE_RESPONSE = 0x07
_CMD_LOGIN_RESPONSE = 0x09
_CMD_PONG = 0x16
_CMD_DATA = 0x91
_CMD_DATA_EXTENDED = 0x94

_CONNECT_TIMEOUT = 10
_LOGIN_TIMEOUT = 10


class PH803WError(Exception):
    """Base error for the PH-803W client."""


class PH803WConnectionError(PH803WError):
    """Raised when the connection to the device fails."""


class PH803WAuthError(PH803WError):
    """Raised when the device rejects the login passcode."""


@dataclass
class PH803WMeasurement:
    """A single decoded measurement from the device."""

    ph: float
    orp: int
    in_water: bool
    ph_on: bool
    orp_on: bool


def _decode_varint(buf: bytes, offset: int) -> tuple[int, int]:
    """Decode an unsigned LEB128 varint. Returns (value, bytes_consumed)."""
    result = 0
    shift = 0
    pos = offset
    while True:
        if pos >= len(buf):
            raise IndexError("Incomplete varint")
        byte = buf[pos]
        result |= (byte & 0x7F) << shift
        pos += 1
        if not byte & 0x80:
            break
        shift += 7
    return result, pos - offset


class _OutlierFilter:
    """Reject single-sample spikes from a noisy probe (rolling window)."""

    def __init__(self, init_value: float, history: int = 10) -> None:
        self._values: list[float] = [init_value]
        self._history = history

    def add(self, value: float) -> None:
        self._values.append(value)
        if len(self._values) > self._history:
            self._values.pop(0)

    def get(self) -> float:
        try:
            std = stdev(self._values)
            avg = mean(self._values)
            for val in reversed(self._values):
                if avg - std <= val <= avg + std:
                    return val
        except StatisticsError:
            return self._values[-1]
        return self._values[-1]


class PH803WClient:
    """Maintains a single TCP session with one PH-803W device."""

    def __init__(self, host: str, port: int = DEFAULT_TCP_PORT) -> None:
        self.host = host
        self.port = port
        self.passcode: str | None = None
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._ph_filter: _OutlierFilter | None = None
        self._orp_filter: _OutlierFilter | None = None

    @property
    def unique_name(self) -> str:
        """A stable, human-readable device name."""
        return f"PH-803W {self.passcode}" if self.passcode else "PH-803W"

    async def async_connect(self) -> str:
        """Open the socket and complete the passcode + login handshake.

        Returns the device passcode, which is unique per device and is used
        as the stable identifier in Home Assistant.
        """
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port), _CONNECT_TIMEOUT
            )
        except (OSError, asyncio.TimeoutError) as err:
            raise PH803WConnectionError(
                f"Could not connect to {self.host}:{self.port}: {err}"
            ) from err

        try:
            await self._handshake()
        except (OSError, asyncio.TimeoutError) as err:
            await self.async_disconnect()
            raise PH803WConnectionError(f"Handshake failed: {err}") from err
        except PH803WError:
            await self.async_disconnect()
            raise

        assert self.passcode is not None
        return self.passcode

    async def _handshake(self) -> None:
        """Passcode request/response then login request/response."""
        assert self._writer is not None and self._reader is not None

        # 06 -> 07 : request the device passcode
        self._writer.write(_MSG_PASSCODE_REQUEST)
        await self._writer.drain()
        cmd, data = await asyncio.wait_for(self._read_frame(), _LOGIN_TIMEOUT)
        if cmd != _CMD_PASSCODE_RESPONSE:
            raise PH803WConnectionError(
                f"Unexpected passcode response command 0x{cmd:02x}"
            )
        # data: 00 0a <10 passcode bytes>
        passcode_len = int.from_bytes(data[0:2], "big")
        passcode_raw = data[2 : 2 + passcode_len]
        if not passcode_raw:
            raise PH803WConnectionError(
                "Device returned an empty passcode. Some devices only return it "
                "in binding mode; try restarting the device and retrying."
            )
        self.passcode = passcode_raw.decode("utf-8")
        _LOGGER.debug("Received passcode for %s", self.host)

        # 08 -> 09 : log in with the passcode (registers this connection)
        login = (
            bytes.fromhex("000000030f00000800")
            + len(passcode_raw).to_bytes(1, "little")
            + passcode_raw
        )
        self._writer.write(login)
        await self._writer.drain()
        cmd, data = await asyncio.wait_for(self._read_frame(), _LOGIN_TIMEOUT)
        if cmd != _CMD_LOGIN_RESPONSE:
            raise PH803WConnectionError(
                f"Unexpected login response command 0x{cmd:02x}"
            )
        if not data or data[0] != 0x00:
            raise PH803WAuthError("Login rejected by device (bad passcode)")
        _LOGGER.debug("Logged in to %s", self.host)

    async def async_listen(
        self, on_measurement: Callable[[PH803WMeasurement], Awaitable[None] | None]
    ) -> None:
        """Request streaming data and process frames until disconnected.

        Runs a background ping task (every 4s) and reads frames in a loop,
        invoking ``on_measurement`` for each decoded measurement. Returns when
        the connection closes; raises PH803WConnectionError on socket errors.
        """
        assert self._writer is not None

        # 90 with payload 02 -> ask the device to report status (cmd 0x91 follows)
        self._writer.write(_MSG_READ_STATUS)
        await self._writer.drain()

        ping_task = asyncio.create_task(self._ping_loop())
        try:
            while True:
                cmd, data = await self._read_frame()
                if cmd == _CMD_PONG:
                    _LOGGER.debug("Pong from %s", self.host)
                elif cmd in (_CMD_DATA, _CMD_DATA_EXTENDED):
                    meas = self._decode_measurement(cmd, data)
                    if meas is not None:
                        result = on_measurement(meas)
                        if asyncio.iscoroutine(result):
                            await result
                else:
                    _LOGGER.debug(
                        "Ignoring frame with command 0x%02x from %s", cmd, self.host
                    )
        finally:
            ping_task.cancel()
            with _suppress_cancelled():
                await ping_task

    async def _ping_loop(self) -> None:
        assert self._writer is not None
        try:
            while True:
                self._writer.write(_MSG_PING)
                await self._writer.drain()
                await asyncio.sleep(PING_INTERVAL)
        except (OSError, asyncio.TimeoutError):
            # The read loop will surface the disconnect; just stop pinging.
            return

    async def _read_frame(self) -> tuple[int, bytes]:
        """Read one protocol frame. Returns (command, payload_after_command)."""
        assert self._reader is not None

        header = await self._reader.readexactly(5)
        if header[0:4] != _FRAME_PREFIX:
            raise PH803WConnectionError(
                f"Invalid frame prefix: {header[0:4].hex()}"
            )
        # Length is a varint starting at byte 4. PH-803W frames are short so a
        # single length byte is the norm, but we decode a full varint to be safe.
        length, length_bytes = _decode_varint(header, 4)
        # We already consumed 1 length byte inside `header`; read any extra
        # length bytes plus the `length` payload bytes that follow.
        extra_length_bytes = length_bytes - 1
        remaining = await self._reader.readexactly(extra_length_bytes + length)
        body = header[4 + length_bytes - extra_length_bytes :] + remaining
        # `body` now = [extra length bytes][flag][cmd hi][cmd lo][payload...]
        body = body[extra_length_bytes:]
        if len(body) < 3:
            raise PH803WConnectionError("Frame too short")
        cmd = int.from_bytes(body[1:3], "big")
        return cmd, body[3:]

    def _decode_measurement(
        self, cmd: int, data: bytes
    ) -> PH803WMeasurement | None:
        """Decode a 0x91 (or 0x94) data frame into a measurement.

        Layout of `data` (p0 protocol status reply):
            [0]   p0 action / status byte  -> bit2 = probe in water
            [1]   relay status byte        -> bit0 = pH relay, bit1 = ORP relay
            [2:4] pH * 100   (big endian)
            [4:6] ORP + 2000 (big endian, mV)
        Extended frames (0x94) are prefixed with a 4-byte sequence number.
        """
        if cmd == _CMD_DATA_EXTENDED:
            data = data[4:]  # strip the sequence number
        if len(data) < 6:
            _LOGGER.warning("Data frame too short from %s: %s", self.host, data.hex())
            return None

        in_water = bool(data[0] & 0b0000_0100)
        ph_on = bool(data[1] & 0b0000_0001)
        orp_on = bool(data[1] & 0b0000_0010)
        ph_raw = int.from_bytes(data[2:4], "big") * 0.01
        orp_raw = int.from_bytes(data[4:6], "big") - 2000

        # Smooth probe spikes
        if self._ph_filter is None or self._orp_filter is None:
            self._ph_filter = _OutlierFilter(ph_raw)
            self._orp_filter = _OutlierFilter(orp_raw)
        else:
            self._ph_filter.add(ph_raw)
            self._orp_filter.add(orp_raw)

        return PH803WMeasurement(
            ph=round(self._ph_filter.get(), 2),
            orp=int(self._orp_filter.get()),
            in_water=in_water,
            ph_on=ph_on,
            orp_on=orp_on,
        )

    async def async_disconnect(self) -> None:
        """Close the socket."""
        writer = self._writer
        self._writer = None
        self._reader = None
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except (OSError, asyncio.TimeoutError):
                pass


class _suppress_cancelled:
    """Context manager that swallows CancelledError (and only that)."""

    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type, exc, tb) -> bool:
        return exc_type is asyncio.CancelledError
