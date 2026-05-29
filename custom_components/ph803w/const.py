"""Constants for the PH-803W integration."""

from __future__ import annotations

DOMAIN = "ph803w"

# Network protocol (Gizwits GAgent WLAN protocol)
DEFAULT_TCP_PORT = 12416
DISCOVERY_UDP_PORT = 12414
PING_INTERVAL = 4  # seconds; device closes the socket if not pinged within ~4s

# Config entry keys
CONF_PORT = "port"

# Reconnect back-off (seconds) indexed by consecutive-failure count
RECONNECT_BACKOFF = [5, 10, 30, 60, 120, 300]

# How long to wait for the first measurement before giving up during setup
FIRST_DATA_TIMEOUT = 30
