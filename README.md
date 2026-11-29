# VanMoof SA5 Home Assistant Integration

Home Assistant integration for the VanMoof S/A5 e-bike series. This custom integration exposes sensors, binary sensors and buttons for VanMoof S/A5 bikes so you can monitor bike state and interact with supported features from Home Assistant.

> **STATUS: BETA** — use at your own risk.

## Fixes in this fork

- **BLE reconnect** — uses `bleak_retry_connector` for reliable reconnection after signal loss
- **API token refresh** — automatically re-authenticates when tokens expire, no manual re-login needed
- **Reload entry crash** — fixes `ConfigEntryError` that occurred when the integration reloaded

## Features

- Battery sensor
- Lock state, power level, light mode & speed limit
- Total distance
- Bike environment sensors: temperature (not the battery cells), humidity, light and air
- Lock state, settings and module status; ride data sensors are disabled by default
- Environment values are sent irregularly: the last value is kept for up to 60 minutes, also across restarts, and dropped when the bike misses two polls
- The bike only reports the environment sensors while it is awake (charging, riding). Parked in standby it sends none. Seen: values arrive ~10 min after charging starts
- Charging binary sensor, from the bike's own power state (4 = charging)
- "Wake and read environment" button: unlocks the bike (which wakes it if it was locked) and listens up to 2 minutes. Normal polls never unlock
- BLE-based communication with automatic reconnection

## Install via HACS

1. In Home Assistant, open **HACS**
2. Go to **Integrations** → three-dot menu → **Custom repositories**
3. Add: `https://github.com/j-o-a-c-h-i/VanMoof-SA5-HomeAssistant`
4. Category: **Integration**
5. Install and restart Home Assistant
6. Go to **Settings → Devices & Services → Add Integration** → search "VanMoof SA5"

## Requirements

- Home Assistant with Bluetooth support
- VanMoof S5 or A5 bike
- Recommended: ESP32-S3 as Bluetooth proxy near the bike for stable signal

## Special thanks

- [TimTheBeastNL](https://github.com/TimTheBeastNL/VanMoof-SA5-HomeAssistant) — original integration
- [Victor Lagerfors](https://github.com/victorlagerfors/vanmoof-s5-homey
