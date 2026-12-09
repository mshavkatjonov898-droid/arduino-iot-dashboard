"""MQTT subscriber that feeds the SensorStore.

Uses paho-mqtt 2.x. The network loop runs in a background thread started
by loop_start(); paho reconnects automatically after a connection loss
(delay grows from MQTT_RECONNECT_MIN_DELAY to MQTT_RECONNECT_MAX_DELAY).
connect_async() means the web application starts even if the broker is
not reachable yet.
"""

import logging
import threading
import time

import config
from payload import PayloadError, parse_payload
from sensor_store import UnsupportedTopicError

log = logging.getLogger(__name__)


def _default_client_factory(client_id):
    import paho.mqtt.client as mqtt

    return mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
        clean_session=True,
    )


def _is_failure(reason_code):
    if hasattr(reason_code, "is_failure"):
        return reason_code.is_failure
    return reason_code != 0


class MQTTService:

    def __init__(
        self,
        store,
        host=None,
        port=None,
        topics=None,
        client_id=None,
        keepalive=None,
        username=None,
        password=None,
        client_factory=None,
    ):
        self.store = store
        self.host = host or config.MQTT_HOST
        self.port = port or config.MQTT_PORT
        self.topics = list(topics or store.topics.keys())
        self.client_id = client_id or config.MQTT_CLIENT_ID
        self.keepalive = keepalive or config.MQTT_KEEPALIVE
        self.username = username if username is not None else config.MQTT_USERNAME
        self.password = password if password is not None else config.MQTT_PASSWORD
        self._client_factory = client_factory or _default_client_factory
        self._client = None
        self._lock = threading.Lock()
        self._status = {
            "state": "stopped",
            "connected": False,
            "last_connected_at": None,
            "last_disconnected_at": None,
            "last_error": None,
            "connect_count": 0,
            "disconnect_count": 0,
        }

    # Status

    def _set_status(self, **values):
        with self._lock:
            self._status.update(values)

    def get_status(self):
        with self._lock:
            status = dict(self._status)

        status.update({
            "broker": f"{self.host}:{self.port}",
            "client_id": self.client_id,
            "topics": list(self.topics),
        })
        return status

    # Message processing (independent of the network -> easy to unit test)

    def handle_message(self, topic, payload):
        """Process one MQTT message. Never raises; returns True if stored."""

        try:
            self.store.sensor_for(topic)
        except UnsupportedTopicError:
            self.store.record_error(topic, payload, "Unsupported topic",
                                    unsupported=True)
            log.warning("Ignored message on unsupported topic %s", topic)
            return False

        try:
            fields = parse_payload(payload)
            self.store.update(topic, fields)
            return True
        except (PayloadError, ValueError) as error:
            self.store.record_error(topic, payload, error)
            log.warning("Invalid payload on %s: %s", topic, error)
            return False
        except Exception as error:  # keep the MQTT thread alive
            self.store.record_error(topic, payload, "Processing error: " + str(error))
            log.exception("Unexpected error while processing %s", topic)
            return False

    # paho callbacks (VERSION2 signatures)

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if _is_failure(reason_code):
            self._set_status(state="connection_refused", connected=False,
                             last_error="Connection refused: " + str(reason_code))
            log.error("MQTT connection refused: %s", reason_code)
            return

        # Subscribing in on_connect restores subscriptions after a reconnect.
        client.subscribe([(topic, 0) for topic in self.topics])

        with self._lock:
            self._status.update(state="connected", connected=True,
                                last_connected_at=time.time(), last_error=None)
            self._status["connect_count"] += 1

        log.info("Connected to MQTT broker %s:%s", self.host, self.port)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        with self._lock:
            self._status.update(
                state="reconnecting" if self._status["state"] != "stopped" else "stopped",
                connected=False,
                last_disconnected_at=time.time(),
            )
            self._status["disconnect_count"] += 1
            if _is_failure(reason_code):
                self._status["last_error"] = "Connection lost: " + str(reason_code)

        log.warning("Disconnected from MQTT broker: %s", reason_code)

    def _on_connect_fail(self, client, userdata):
        with self._lock:
            if self._status["state"] != "stopped":
                self._status.update(
                    state="reconnecting", connected=False,
                    last_error=f"Broker {self.host}:{self.port} unreachable, retrying",
                )

        log.warning("MQTT broker %s:%s unreachable, retrying", self.host, self.port)

    def _on_message(self, client, userdata, message):
        self.handle_message(message.topic, message.payload)

    # Lifecycle

    def start(self):
        """Start the background MQTT loop. Never raises."""

        try:
            client = self._client_factory(self.client_id)

            if self.username:
                client.username_pw_set(self.username, self.password)

            client.on_connect = self._on_connect
            client.on_disconnect = self._on_disconnect
            client.on_message = self._on_message
            client.on_connect_fail = self._on_connect_fail
            client.reconnect_delay_set(
                min_delay=config.MQTT_RECONNECT_MIN_DELAY,
                max_delay=config.MQTT_RECONNECT_MAX_DELAY,
            )

            self._client = client
            self._set_status(state="connecting", connected=False)
            client.connect_async(self.host, self.port, self.keepalive)
            client.loop_start()
        except Exception as error:
            self._set_status(state="error", connected=False, last_error=str(error))
            log.exception("Could not start MQTT client")

        return self

    def stop(self):
        self._set_status(state="stopped", connected=False)

        if self._client is not None:
            try:
                self._client.disconnect()
                self._client.loop_stop()
            except Exception:
                log.exception("Error while stopping MQTT client")
