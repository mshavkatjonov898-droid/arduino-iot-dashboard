"""Central configuration for the Arduino IoT monitoring dashboard.

Every value can be overridden with an environment variable so the same code
runs locally, inside Docker and inside the Jenkins deployment.
"""

import os
import uuid


def _env_int(name, default):
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


# MQTT broker connection parameters

MQTT_HOST = os.getenv("MQTT_HOST", "192.168.232.253")
MQTT_PORT = _env_int("MQTT_PORT", 1883)
MQTT_KEEPALIVE = _env_int("MQTT_KEEPALIVE", 60)
MQTT_USERNAME = os.getenv("MQTT_USERNAME") or None
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD") or None

# A unique client id prevents several dashboards (e.g. several students on
# the same broker) from disconnecting each other.
MQTT_CLIENT_ID = os.getenv(
    "MQTT_CLIENT_ID", "iot-dashboard-" + uuid.uuid4().hex[:8]
)

MQTT_RECONNECT_MIN_DELAY = _env_int("MQTT_RECONNECT_MIN_DELAY", 1)
MQTT_RECONNECT_MAX_DELAY = _env_int("MQTT_RECONNECT_MAX_DELAY", 30)

# Supported MQTT topics -> internal sensor name

TOPICS = {
    "arduino/thermo": "thermo",
    "arduino/distance": "distance",
    "arduino/knob": "knob",
    "arduino/movement": "movement",
    "arduino/buttons": "buttons",
}

# Display metadata for every sensor. "default_unit" is used when the
# payload is a single value without a field name.

SENSOR_META = {
    "thermo": {"title": "Temperature", "default_unit": "\u00b0C"},
    "distance": {"title": "Distance", "default_unit": "cm"},
    "knob": {"title": "Knob (Potentiometer)", "default_unit": ""},
    "movement": {"title": "Movement", "default_unit": ""},
    "buttons": {"title": "Buttons", "default_unit": ""},
}

# Measurement units recognised from field names (substring match, lower case).
# Update this table after running mqtt_investigate.py if the Arduino uses
# different field names.

FIELD_UNITS = {
    "temperature": "\u00b0C",
    "temp": "\u00b0C",
    "celsius": "\u00b0C",
    "fahrenheit": "\u00b0F",
    "humidity": "%",
    "distance": "cm",
    "cm": "cm",
    "mm": "mm",
    "percent": "%",
    "voltage": "V",
}

# Data storage

HISTORY_SIZE = _env_int("HISTORY_SIZE", 120)
ERROR_LOG_SIZE = _env_int("ERROR_LOG_SIZE", 20)
STALE_AFTER_SECONDS = _env_int("STALE_AFTER_SECONDS", 30)

# Web server

FLASK_HOST = os.getenv("FLASK_HOST", "0.0.0.0")
FLASK_PORT = _env_int("FLASK_PORT", 5000)
DASHBOARD_REFRESH_MS = _env_int("DASHBOARD_REFRESH_MS", 1000)
