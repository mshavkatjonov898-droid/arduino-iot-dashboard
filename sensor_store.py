"""Thread-safe in-memory storage for sensor readings.

The MQTT network thread writes readings while Flask request threads read
them at the same time, so every access is protected by a lock and readers
always receive copies, never references to internal data.
"""

import copy
import threading
import time
from collections import deque

import config


class UnsupportedTopicError(KeyError):
    """Raised when data arrives for a topic that is not configured."""


class SensorStore:

    def __init__(self, topics=None, history_size=None, error_log_size=None):
        self._topics = dict(topics or config.TOPICS)
        self._history_size = history_size or config.HISTORY_SIZE
        self._lock = threading.RLock()
        self._latest = {}
        self._history = {
            sensor: deque(maxlen=self._history_size)
            for sensor in self._topics.values()
        }
        self._errors = deque(maxlen=error_log_size or config.ERROR_LOG_SIZE)
        self._stats = {
            "messages_received": 0,
            "messages_valid": 0,
            "messages_invalid": 0,
            "messages_unsupported": 0,
            "last_message_at": None,
        }

    # Topic helpers

    @property
    def topics(self):
        return dict(self._topics)

    @property
    def sensors(self):
        return list(self._topics.values())

    def sensor_for(self, topic):
        if topic not in self._topics:
            raise UnsupportedTopicError(topic)
        return self._topics[topic]

    # Writing

    def update(self, topic, fields, timestamp=None):
        """Store a processed reading and return a copy of it."""

        sensor = self.sensor_for(topic)

        if not isinstance(fields, dict) or not fields:
            raise ValueError("fields must be a non-empty dict")

        reading = {
            "sensor": sensor,
            "topic": topic,
            "timestamp": timestamp if timestamp is not None else time.time(),
            "fields": dict(fields),
        }

        with self._lock:
            self._latest[sensor] = reading
            self._history[sensor].append(reading)
            self._stats["messages_received"] += 1
            self._stats["messages_valid"] += 1
            self._stats["last_message_at"] = reading["timestamp"]

        return copy.deepcopy(reading)

    def record_error(self, topic, raw, reason, unsupported=False):
        """Remember an invalid or unsupported message."""

        if isinstance(raw, (bytes, bytearray)):
            preview = bytes(raw[:120]).decode("utf-8", errors="replace")
        else:
            preview = str(raw)[:120]

        entry = {
            "topic": topic,
            "payload": preview,
            "reason": str(reason),
            "timestamp": time.time(),
        }

        with self._lock:
            self._errors.append(entry)
            self._stats["messages_received"] += 1
            key = "messages_unsupported" if unsupported else "messages_invalid"
            self._stats[key] += 1

        return dict(entry)

    def clear(self):
        with self._lock:
            self._latest.clear()
            for history in self._history.values():
                history.clear()
            self._errors.clear()
            for key in self._stats:
                self._stats[key] = 0 if key != "last_message_at" else None

    # Reading

    def latest(self, sensor):
        with self._lock:
            reading = self._latest.get(sensor)
            return copy.deepcopy(reading) if reading else None

    def history(self, sensor, limit=None):
        if sensor not in self._history:
            raise UnsupportedTopicError(sensor)

        with self._lock:
            items = list(self._history[sensor])

        if limit is not None and limit >= 0:
            items = items[-limit:] if limit else []

        return copy.deepcopy(items)

    def errors(self):
        with self._lock:
            return [dict(entry) for entry in self._errors]

    def stats(self):
        with self._lock:
            return dict(self._stats)

    def has_data(self):
        with self._lock:
            return bool(self._latest)

    def snapshot(self, history_limit=0):
        """Complete JSON-serialisable view of the store."""

        now = time.time()
        sensors = {}

        with self._lock:
            for topic, sensor in self._topics.items():
                reading = self._latest.get(sensor)
                age = now - reading["timestamp"] if reading else None
                entry = {
                    "sensor": sensor,
                    "topic": topic,
                    "available": reading is not None,
                    "timestamp": reading["timestamp"] if reading else None,
                    "age_seconds": round(age, 2) if age is not None else None,
                    "stale": age is None or age > config.STALE_AFTER_SECONDS,
                    "fields": dict(reading["fields"]) if reading else {},
                }
                if history_limit:
                    entry["history"] = [
                        {"timestamp": r["timestamp"], "fields": dict(r["fields"])}
                        for r in list(self._history[sensor])[-history_limit:]
                    ]
                sensors[sensor] = entry

            return {
                "sensors": sensors,
                "stats": dict(self._stats),
                "errors": [dict(e) for e in self._errors],
                "server_time": now,
            }
