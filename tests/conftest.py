"""Shared fixtures. No test needs the Arduino or a real MQTT broker."""

import pytest

from app import create_app
from mqtt_client import MQTTService
from sensor_store import SensorStore

TOPICS = {
    "arduino/thermo": "thermo",
    "arduino/distance": "distance",
    "arduino/knob": "knob",
    "arduino/movement": "movement",
    "arduino/buttons": "buttons",
}


class FakeMQTTClient:
    """Stands in for paho.mqtt.client.Client and records every call."""

    def __init__(self, client_id=None):
        self.client_id = client_id
        self.subscriptions = []
        self.connected_to = None
        self.loop_started = False
        self.disconnected = False
        self.reconnect_delay = None
        self.credentials = None

    def username_pw_set(self, username, password=None):
        self.credentials = (username, password)

    def reconnect_delay_set(self, min_delay=1, max_delay=120):
        self.reconnect_delay = (min_delay, max_delay)

    def connect_async(self, host, port=1883, keepalive=60):
        self.connected_to = (host, port, keepalive)

    def loop_start(self):
        self.loop_started = True

    def loop_stop(self):
        self.loop_started = False

    def disconnect(self):
        self.disconnected = True

    def subscribe(self, topics, qos=0):
        self.subscriptions.append(topics)


class FakeMessage:
    def __init__(self, topic, payload):
        self.topic = topic
        self.payload = payload
        self.qos = 0
        self.retain = False


@pytest.fixture
def store():
    return SensorStore(topics=TOPICS, history_size=10, error_log_size=5)


@pytest.fixture
def fake_client():
    return FakeMQTTClient()


@pytest.fixture
def service(store, fake_client):
    return MQTTService(
        store,
        host="broker.test",
        port=1883,
        client_id="test-client",
        client_factory=lambda client_id: fake_client,
    )


@pytest.fixture
def app(store, service):
    application = create_app(store, service)
    application.config["TESTING"] = True
    return application


@pytest.fixture
def client(app):
    return app.test_client()
