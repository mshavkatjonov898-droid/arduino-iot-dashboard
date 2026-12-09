# Task 1 - MQTT Data Investigation

Run `python mqtt_investigate.py --duration 60` on a machine connected to the lab network.
The script writes the measured results to `docs/mqtt_investigation_report.md`.
Copy the confirmed findings into the table below for the report/demonstration.

Broker: `192.168.232.253`, TCP port `1883`, no TLS.
Manual alternative: `mosquitto_sub -h 192.168.232.253 -p 1883 -t "arduino/#" -v`

| Topic | Example payload | Format | Fields | Data type | Unit | Range / values | Interval |
|---|---|---|---|---|---|---|---|
| `arduino/thermo` | _fill in_ | | | | °C (expected) | | |
| `arduino/distance` | _fill in_ | | | | cm (expected) | | |
| `arduino/knob` | _fill in_ | | | | raw ADC (expected) | 0-1023 (10-bit) / 0-16383 (14-bit) | |
| `arduino/movement` | _fill in_ | | | | state (expected) | 0/1 or true/false | |
| `arduino/buttons` | _fill in_ | | | | state (expected) | 0/1 per button | |

## Checklist

- [ ] Which topics publish periodically and which only on change (movement, buttons)?
- [ ] Is the payload JSON, a plain number, or text?
- [ ] Field names and data types (integer / float / boolean / string)?
- [ ] Measurement units (check the Arduino sketch)?
- [ ] Are messages retained? (`retain=True` printed by the script)
- [ ] Are there malformed messages or other topics under `arduino/`?

## How the dashboard uses the findings

* `payload.py` already handles all of the above formats.
* Units are derived from field names via `FIELD_UNITS` in `config.py` and from
  `SENSOR_META[...]["default_unit"]` for single-value payloads. Update these two
  tables if the findings differ.
