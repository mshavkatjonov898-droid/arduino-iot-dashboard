"""MQTT payload processing and invalid message handling."""

import pytest

from payload import PayloadError, parse_payload, type_name, unit_for


@pytest.mark.parametrize("raw, expected", [
    (b'{"temperature": 24.5, "humidity": 41}', {"temperature": 24.5, "humidity": 41}),
    (b'{"distance": 120}', {"distance": 120}),
    (b'{"button1": true, "button2": false}', {"button1": True, "button2": False}),
    (b'{"dht": {"t": 21.5, "h": 50}}', {"dht.t": 21.5, "dht.h": 50}),
    (b'{"value": "512"}', {"value": 512}),
    (b"[1, 0]", {"value_0": 1, "value_1": 0}),
    (b"24.5", {"value": 24.5}),
    (b"  1023 \n", {"value": 1023}),
    (b"true", {"value": True}),
    (b'"ON"', {"value": "ON"}),
    (b"MOTION", {"value": "MOTION"}),
    (b"temp=24.5,hum=41", {"temp": 24.5, "hum": 41}),
    (b"b1:1;b2:0", {"b1": 1, "b2": 0}),
    ("12", {"value": 12}),
])
def test_valid_payloads(raw, expected):
    assert parse_payload(raw) == expected


@pytest.mark.parametrize("raw", [
    b"",
    b"   ",
    None,
    b"\xff\xfe\xfa",
    b'{"temperature": 24.5',
    b"{}",
    b"[]",
    b"null",
    b'{"t": NaN}',
    b'{"t": Infinity}',
    b"nan",
    b"inf",
    b"hello world !!!",
    b"x" * 5000,
    123,
])
def test_malformed_payloads_raise(raw):
    with pytest.raises(PayloadError):
        parse_payload(raw)


def test_payload_error_is_value_error():
    assert issubclass(PayloadError, ValueError)


def test_units_from_field_names():
    assert unit_for("thermo", "temperature") == "\u00b0C"
    assert unit_for("thermo", "humidity") == "%"
    assert unit_for("distance", "distance_cm") == "cm"
    assert unit_for("distance", "value") == "cm"
    assert unit_for("knob", "value") == ""
    assert unit_for("buttons", "button1") == ""


def test_type_names():
    assert type_name(True) == "boolean"
    assert type_name(3) == "integer"
    assert type_name(3.5) == "float"
    assert type_name("ON") == "string"
    assert type_name(None) == "null"
