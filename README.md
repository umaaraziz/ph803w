# PH-803W — Home Assistant integration (no Docker, no MQTT)

A native Home Assistant integration for the **PH-803W** Wi-Fi pH/ORP pool
controller. It talks to the device directly over your LAN using the Gizwits
GAgent protocol — **no Docker container and no MQTT broker required**.

This is a complete rewrite/migration of
[`dala318/python_ph803w`](https://github.com/dala318/python_ph803w), itself a
port of [`Apollon77/node-ph803w`](https://github.com/Apollon77/node-ph803w).

## What changed vs. the original

| Area | Before | Now |
| --- | --- | --- |
| Setup | YAML only (`configuration.yaml`) | **UI config flow** (Settings → Devices & Services → Add) |
| Connection | Blocking socket in a raw `threading.Thread` | Fully **`asyncio`** client + background task |
| Updates | Thread + dispatcher | **`DataUpdateCoordinator`** push model |
| Reliability | Crashed when `passcode` was `None`; leftover `wf_` IDs from WaterFurnace | Stable unique IDs from the device passcode, proper device registry, back-off reconnect |
| Identity | Fragile | One device, grouped entities, `local_push` |
| i18n | None | English + German translations |

## Entities

- **pH** (sensor, unit `pH`)
- **ORP / Redox** (sensor, mV, voltage device class)
- **Probe in water** (binary sensor)
- **pH dosing** (binary sensor — pH relay/outlet state)
- **ORP dosing** (binary sensor — ORP relay/outlet state)

pH and ORP are passed through a rolling outlier filter to suppress probe spikes.

## Installation

### HACS (custom repository)
1. HACS → three dots → **Custom repositories**
2. Add the repo URL, category **Integration**, then install **PH-803W**
3. Restart Home Assistant

### Manual
1. Copy `custom_components/ph803w/` into `<config>/custom_components/ph803w/`
2. Restart Home Assistant

## Configuration

1. **Settings → Devices & Services → Add Integration → PH-803W**
2. Enter the device's **IP address** (give it a static/reserved IP in your router)
3. Done — entities appear automatically.

> The device must already be set up in its phone app and joined to your Wi-Fi.
> If login is rejected, restart the controller (this refreshes its passcode) and retry.

## How it works

The integration keeps one long-lived TCP connection to port `12416`:
passcode handshake → login → request status → then the device pushes a data
frame on every change. A ping is sent every 4 seconds (the device drops the
socket otherwise). Drops are recovered automatically with exponential back-off.

## Limitations / notes

- Read-only. The device protocol exposes a control command (`0x93/0x94`) but the
  payload to toggle the dosing outlets isn't reliably reverse-engineered, so no
  switch entities are provided.
- The "probe in water" bit and relay bits are best-effort decodes inherited from
  the original projects; raw flag semantics were reverse-engineered, not
  documented by the vendor.

## Credits

- Protocol reverse engineering: [Apollon77/node-ph803w](https://github.com/Apollon77/node-ph803w)
- Original Python/HA port: [dala318/python_ph803w](https://github.com/dala318/python_ph803w)
