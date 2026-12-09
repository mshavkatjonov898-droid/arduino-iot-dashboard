"""MQTT service: message handling, subscriptions and reconnection status.

A fake client replaces paho, so no broker is required.
"""

from conftest import FakeMessage, TOPICS

from mqtt_client import MQTTService


class ReasonCode:
    """Minimal stand-in for paho.mqtt.reasoncodes.ReasonCode."""

    def __init__(self, failure, text="Success"):
        self.is_failure = failure
        self.text = text

    def __str__(self):
        return self.text


def test_start_configures_client(service, fake_client):
    service.start()

    assert fake_client.connected_to == ("broker.test", 1883, service.keepalive)
    assert fake_client.loop_started
    assert fake_client.reconnect_delay is not None
    assert fake_client.on_message is not None
    assert service.get_status()["state"] == "connecting"
    assert service.get_status()["connected"] is False


def test_credentials_are_used(store, fake_client):
    service = MQTTService(store, username="user", password="secret",
                          client_factory=lambda cid: fake_client)
    service.start()
    assert fake_client.credentials == ("user", "secret")


def test_subscribes_to_all_five_topics_on_connect(service, fake_client):
    service.start()
    service._on_connect(fake_client, None, {}, ReasonCode(False), None)

    subscribed = [topic for topic, qos in fake_client.subscriptions[-1]]
    assert sorted(subscribed) == sorted(TOPICS)
    status = service.get_status()
    assert status["connected"] is True
    assert status["state"] == "connected"
    assert status["broker"] == "broker.test:1883"


def test_connection_refused(service, fake_client):
    service.start()
    service._on_connect(fake_client, None, {}, ReasonCode(True, "Not authorized"), None)

    status = service.get_status()
    assert status["connected"] is False
    assert status["state"] == "connection_refused"
    assert "Not authorized" in status["last_error"]
    assert fake_client.subscriptions == []


def test_reconnect_after_connection_loss(service, fake_client):
    service.start()
    service._on_connect(fake_client, None, {}, ReasonCode(False), None)
    service._on_disconnect(fake_client, None, {}, ReasonCode(True, "Keep alive timeout"), None)

    status = service.get_status()
    assert status["state"] == "reconnecting"
    assert status["connected"] is False
    assert "Keep alive timeout" in status["last_error"]

    # paho reconnects automatically and calls on_connect again -> resubscribe
    service._on_connect(fake_client, None, {}, ReasonCode(False), None)
    assert service.get_status()["connected"] is True
    assert service.get_status()["connect_count"] == 2
    assert len(fake_client.subscriptions) == 2


def test_broker_unreachable_status(service, fake_client):
    service.start()
    service._on_connect_fail(fake_client, None)
    status = service.get_status()
    assert status["state"] == "reconnecting"
    assert "unreachable" in status["last_error"]


def test_integer_reason_codes_supported(service, fake_client):
    service.start()
    service._on_connect(fake_client, None, {}, 0, None)
    assert service.get_status()["connected"] is True


def test_valid_message_is_stored(service, store, fake_client):
    service._on_message(fake_client, None,
                        FakeMessage("arduino/thermo", b'{"temperature": 25.1}'))
    assert store.latest("thermo")["fields"] == {"temperature": 25.1}


def test_all_topics_processed(service, store):
    for topic in TOPICS:
        assert service.handle_message(topic, b"1") is True
    assert all(store.latest(sensor) for sensor in TOPICS.values())


def test_malformed_message_does_not_crash(service, store):
    assert service.handle_message("arduino/distance", b'{"distance": ') is False
    assert service.handle_message("arduino/distance", b"") is False
    assert service.handle_message("arduino/distance", b"\xff\xfe") is False
    assert store.latest("distance") is None
    assert store.stats()["messages_invalid"] == 3
    # valid data still processed afterwards
    assert service.handle_message("arduino/distance", b'{"distance": 42}') is True
    assert store.latest("distance")["fields"]["distance"] == 42


def test_unsupported_topic_is_ignored(service, store):
    assert service.handle_message("arduino/unknown", b'{"x": 1}') is False
    assert service.handle_message("other/thermo", b"25") is False
    stats = store.stats()
    assert stats["messages_unsupported"] == 2
    assert stats["messages_valid"] == 0
    assert store.errors()[-1]["reason"] == "Unsupported topic"


def test_unexpected_processing_error_is_contained(service, store, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(store, "update", broken)
    assert service.handle_message("arduino/knob", b"5") is False
    assert "boom" in store.errors()[-1]["reason"]


def test_start_failure_is_reported(store):
    def failing_factory(client_id):
        raise OSError("network down")

    service = MQTTService(store, client_factory=failing_factory)
    service.start()  # must not raise
    status = service.get_status()
    assert status["state"] == "error"
    assert "network down" in status["last_error"]


def test_stop(service, fake_client):
    service.start()
    service.stop()
    assert fake_client.disconnected
    assert not fake_client.loop_started
    assert service.get_status()["state"] == "stopped"
