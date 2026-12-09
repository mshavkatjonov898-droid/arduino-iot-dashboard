"""MQTT payload processing.

Converts a raw MQTT payload (bytes) into a flat dictionary of sensor fields.

Supported payload formats (the Arduino sketch may use any of them):

* JSON object        {"temperature": 24.5, "humidity": 41}
* nested JSON        {"dht": {"t": 24.5}}          -> {"dht.t": 24.5}
* JSON scalar        24.5 / true / "ON"            -> {"value": ...}
* JSON array         [1, 0]                        -> {"value_0": 1, "value_1": 0}
* plain number       24.5                          -> {"value": 24.5}
* key/value text     temp=24.5,hum=41  or  t:24.5;h:41
* plain word         ON / pressed                  -> {"value": "ON"}

Malformed payloads raise PayloadError:
empty, not UTF-8, broken JSON, empty objects, NaN/Infinity, too large.
"""

import json
import math
import re

import config

MAX_PAYLOAD_BYTES = 4096
MAX_FIELDS = 32

_PAIR_SPLIT = re.compile(r"[,;&\s]+")
_PAIR = re.compile(r"^([A-Za-z_][\w.\-]*)\s*[=:]\s*(.+)$")
_WORD = re.compile(r"^[\w.\-]{1,32}$")


class PayloadError(ValueError):
    """Raised when an MQTT payload cannot be processed."""


def decode(raw):
    """Decode bytes/str into stripped text."""

    if raw is None:
        raise PayloadError("Payload is missing")

    if isinstance(raw, (bytes, bytearray)):
        if len(raw) > MAX_PAYLOAD_BYTES:
            raise PayloadError("Payload is too large")
        try:
            text = bytes(raw).decode("utf-8")
        except UnicodeDecodeError as error:
            raise PayloadError("Payload is not valid UTF-8") from error
    elif isinstance(raw, str):
        text = raw
    else:
        raise PayloadError("Unsupported payload type: " + type(raw).__name__)

    text = text.strip().lstrip("\ufeff")

    if not text:
        raise PayloadError("Payload is empty")

    return text


def coerce(value):
    """Convert a scalar to int/float/bool/str and validate it."""

    if isinstance(value, bool) or value is None:
        return value

    if isinstance(value, int):
        return value

    if isinstance(value, float):
        if not math.isfinite(value):
            raise PayloadError("Non-finite number in payload")
        return value

    if isinstance(value, str):
        text = value.strip()
        lowered = text.lower()

        if lowered in ("true", "false"):
            return lowered == "true"

        try:
            return int(text)
        except ValueError:
            pass

        try:
            number = float(text)
        except ValueError:
            return text

        if not math.isfinite(number):
            raise PayloadError("Non-finite number in payload")

        return number

    raise PayloadError("Unsupported value type: " + type(value).__name__)


def _flatten(data, prefix=""):
    fields = {}

    if isinstance(data, dict):
        items = data.items()
    else:
        items = (("value_" + str(i) if not prefix else str(i), v)
                 for i, v in enumerate(data))

    for key, value in items:
        name = f"{prefix}.{key}" if prefix else str(key)

        if isinstance(value, (dict, list)):
            fields.update(_flatten(value, name))
        else:
            fields[name] = coerce(value)

    return fields


def _parse_text(text):
    """Parse a non-JSON payload."""

    value = coerce(text)  # rejects NaN / Infinity

    if isinstance(value, (int, float)):
        return {"value": value}

    tokens = [token for token in _PAIR_SPLIT.split(text) if token]
    pairs = [_PAIR.match(token) for token in tokens]

    if tokens and all(pairs):
        return {m.group(1): coerce(m.group(2)) for m in pairs}

    if _WORD.match(text):
        return {"value": coerce(text)}

    raise PayloadError("Unrecognised payload format")


def parse_payload(raw):
    """Return a flat dict of fields parsed from a raw MQTT payload."""

    text = decode(raw)

    if text[0] in "{[\"" or text in ("true", "false", "null"):
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, ValueError) as error:
            raise PayloadError("Malformed JSON: " + str(error)) from error

        if isinstance(data, dict):
            if not data:
                raise PayloadError("JSON object is empty")
            fields = _flatten(data)
        elif isinstance(data, list):
            if not data:
                raise PayloadError("JSON array is empty")
            fields = _flatten(data)
        else:
            if data is None:
                raise PayloadError("Payload is null")
            fields = {"value": coerce(data)}
    else:
        fields = _parse_text(text)

    if not fields:
        raise PayloadError("Payload contains no fields")

    if len(fields) > MAX_FIELDS:
        raise PayloadError("Payload contains too many fields")

    return fields


def unit_for(sensor, field):
    """Guess the measurement unit of a field."""

    name = field.lower()

    if name == "value" or name.startswith("value_"):
        return config.SENSOR_META.get(sensor, {}).get("default_unit", "")

    for key, unit in config.FIELD_UNITS.items():
        if key in name:
            return unit

    return ""


def type_name(value):
    """Human readable data type of a parsed value."""

    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "float"
    if value is None:
        return "null"
    return "string"
