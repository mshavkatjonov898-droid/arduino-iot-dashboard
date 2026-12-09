"""Sensor data storage and retrieval, including thread safety."""

import json
import threading

import pytest

from sensor_store import SensorStore, UnsupportedTopicError


def test_store_starts_empty(store):
    assert not store.has_data()
    assert store.latest("thermo") is None
    assert store.history("thermo") == []
    snapshot = store.snapshot()
    assert set(snapshot["sensors"]) == {"thermo", "distance", "knob", "movement", "buttons"}
    assert all(not s["available"] for s in snapshot["sensors"].values())


def test_update_and_latest(store):
    store.update("arduino/thermo", {"temperature": 22.0}, timestamp=100.0)
    store.update("arduino/thermo", {"temperature": 23.5}, timestamp=101.0)

    latest = store.latest("thermo")
    assert latest["fields"] == {"temperature": 23.5}
    assert latest["topic"] == "arduino/thermo"
    assert latest["timestamp"] == 101.0
    assert store.has_data()


def test_history_is_ordered_and_bounded(store):
    for i in range(15):
        store.update("arduino/knob", {"value": i}, timestamp=float(i))

    history = store.history("knob")
    assert len(history) == 10
    assert [r["fields"]["value"] for r in history] == list(range(5, 15))
    assert [r["fields"]["value"] for r in store.history("knob", limit=3)] == [12, 13, 14]
    assert store.history("knob", limit=0) == []


def test_returned_data_is_a_copy(store):
    store.update("arduino/distance", {"distance": 10}, timestamp=1.0)
    store.latest("distance")["fields"]["distance"] = 999
    store.history("distance")[0]["fields"]["distance"] = 999
    assert store.latest("distance")["fields"]["distance"] == 10


def test_unsupported_topic_rejected(store):
    with pytest.raises(UnsupportedTopicError):
        store.update("arduino/unknown", {"value": 1})
    with pytest.raises(UnsupportedTopicError):
        store.history("unknown")


def test_empty_fields_rejected(store):
    with pytest.raises(ValueError):
        store.update("arduino/knob", {})


def test_statistics_and_error_log(store):
    store.update("arduino/knob", {"value": 1})
    store.record_error("arduino/knob", b"{bad", "Malformed JSON")
    store.record_error("other/topic", b"1", "Unsupported topic", unsupported=True)

    stats = store.stats()
    assert stats["messages_received"] == 3
    assert stats["messages_valid"] == 1
    assert stats["messages_invalid"] == 1
    assert stats["messages_unsupported"] == 1
    assert [e["topic"] for e in store.errors()] == ["arduino/knob", "other/topic"]


def test_error_log_is_bounded(store):
    for i in range(20):
        store.record_error("arduino/knob", str(i), "bad")
    assert len(store.errors()) == 5


def test_snapshot_marks_stale_and_is_json_serialisable(store):
    store.update("arduino/thermo", {"temperature": 20}, timestamp=0.0)
    store.update("arduino/knob", {"value": 5})

    snapshot = store.snapshot(history_limit=5)
    json.dumps(snapshot)
    assert snapshot["sensors"]["thermo"]["stale"] is True
    assert snapshot["sensors"]["knob"]["stale"] is False
    assert snapshot["sensors"]["knob"]["history"][-1]["fields"] == {"value": 5}
    assert snapshot["sensors"]["distance"]["available"] is False


def test_clear(store):
    store.update("arduino/knob", {"value": 1})
    store.clear()
    assert not store.has_data()
    assert store.stats()["messages_received"] == 0


def test_concurrent_writers_and_readers():
    store = SensorStore(history_size=10000)
    errors = []

    def writer(n):
        for i in range(500):
            store.update("arduino/knob", {"value": n * 1000 + i})

    def reader():
        try:
            for _ in range(500):
                store.snapshot(history_limit=20)
                store.history("knob")
        except Exception as error:  # pragma: no cover - only on failure
            errors.append(error)

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(4)]
    threads += [threading.Thread(target=reader) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert store.stats()["messages_valid"] == 2000
    assert len(store.history("knob")) == 2000
