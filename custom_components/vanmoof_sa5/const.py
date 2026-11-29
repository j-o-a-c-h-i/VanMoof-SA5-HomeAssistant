"""Constants for the VanMoof SA5 integration."""

from __future__ import annotations

DOMAIN = "vanmoof_sa5"

PLATFORMS = ["sensor", "binary_sensor", "button"]

DEFAULT_POLL_INTERVAL = 300
CERT_RENEWAL_WINDOW_SECONDS = 24 * 60 * 60
UPDATE_TIMEOUT_SECONDS = 60

CONF_AUTH_TOKEN = "auth_token"
CONF_APP_TOKEN = "app_token"
CONF_REFRESH_TOKEN = "refresh_token"
CONF_BIKES = "bikes"
CONF_POLL_INTERVAL = "poll_interval"
CONF_TOPIC_SCAN = "topic_scan"
CONF_ENVIRONMENT_TEST = "environment_test"

# Extra listening time while scanning; telemetry is only pushed on change.
TOPIC_SCAN_SECONDS = 20.0

# Pause between dropping and renewing the extra subscriptions.
RESUBSCRIBE_PAUSE_SECONDS = 0.3

STORAGE_VERSION = 1

# Wake-and-read: unlock wakes the bike; the environment sensors only report
# while it is awake, and only now and then, so listen longer.
WAKE_LISTEN_SECONDS = 120.0
# Keep listening this long after the temperature arrives, for the others.
WAKE_GRACE_SECONDS = 5.0
WAKE_TIMEOUT_SECONDS = 180

# How long an irregularly sent value is kept while the bike stays in range.
READING_MAX_AGE_SECONDS = 60 * 60

API_KEY = "fcb38d47-f14b-30cf-843b-26283f6a5819"
API_BASE_URL = "https://api.vanmoof-api.com/v8"
BIKE_API_BASE_URL = "https://bikeapi.production.vanmoof.cloud"
VEHICLE_REGISTRY_BASE_URL = "https://vehicleregistry.production.vanmoof.cloud"

SUPPORTED_BLE_PROFILES = {
    "ELECTRIFIED_2022": "SA5",
    "ELECTRIFIED_2023_TRACK_1": "SA5",
    "ELECTRIFIED_2025": "S6",
}

SERVICE_UUID = "e3d80000-3416-4a54-b011-68d41fdcbfcf"
APP_CHAR_UUID = "e3d80001-3416-4a54-b011-68d41fdcbfcf"
WRITE_CHAR_UUID = "e3d80002-3416-4a54-b011-68d41fdcbfcf"
SERVICE_UUID_NODASH = SERVICE_UUID.replace("-", "")
APP_CHAR_UUID_NODASH = APP_CHAR_UUID.replace("-", "")
WRITE_CHAR_UUID_NODASH = WRITE_CHAR_UUID.replace("-", "")
