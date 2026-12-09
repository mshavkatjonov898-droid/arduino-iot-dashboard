"""Flask application availability and JSON API responses."""

import app as app_module
from app import create_app


def test_dashboard_page_available(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Arduino IoT Monitoring Dashboard" in html
    for sensor in ("thermo", "distance", "knob", "movement", "buttons"):
        assert f'id="card-{sensor}"' in html
    assert "dashboard.js" in html


def test_static_files_served(client):
    assert client.get("/static/dashboard.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.is_json
    assert response.get_json() == {"status": "ok"}


def test_status_reports_mqtt_connection(client, service, fake_client):
    data = client.get("/api/status").get_json()
    assert data["mqtt"]["connected"] is False
    assert data["has_data"] is False

    service.start()
    service._on_connect(fake_client, None, {}, 0, None)
    data = client.get("/api/status").get_json()
    assert data["mqtt"]["connected"] is True
    assert data["mqtt"]["state"] == "connected"
    assert len(data["mqtt"]["topics"]) == 5


def test_sensors_without_data(client):
    response = client.get("/api/sensors")
    assert response.status_code == 200
    data = response.get_json()
    assert len(data["sensors"]) == 5
    for entry in data["sensors"].values():
        assert entry["available"] is False
        assert entry["values"] == {}
    assert data["stats"]["messages_received"] == 0


def test_sensors_with_data_and_units(client, service):
    service.handle_message("arduino/thermo", b'{"temperature": 24.5, "humidity": 40}')
    service.handle_message("arduino/distance", b"87")

    data = client.get("/api/sensors?history=10").get_json()
    thermo = data["sensors"]["thermo"]
    assert thermo["available"] is True
    assert thermo["stale"] is False
    assert thermo["values"]["temperature"] == {"value": 24.5, "unit": "\u00b0C"}
    assert thermo["values"]["humidity"] == {"value": 40, "unit": "%"}
    assert data["sensors"]["distance"]["values"]["value"]["unit"] == "cm"
    assert len(thermo["history"]) == 1


def test_single_sensor_endpoint(client, service):
    for value in range(3):
        service.handle_message("arduino/knob", str(value).encode())

    data = client.get("/api/sensors/knob?limit=2").get_json()
    assert data["available"] is True
    assert data["latest"]["fields"] == {"value": 2}
    assert [r["fields"]["value"] for r in data["history"]] == [1, 2]


def test_single_sensor_without_data(client):
    data = client.get("/api/sensors/movement").get_json()
    assert data["available"] is False
    assert data["latest"] is None
    assert data["history"] == []


def test_unknown_sensor_returns_json_404(client):
    response = client.get("/api/sensors/unknown")
    assert response.status_code == 404
    assert response.get_json()["error"] == "Unknown sensor"


def test_unknown_api_route_returns_json_404(client):
    response = client.get("/api/nothing")
    assert response.status_code == 404
    assert response.is_json


def test_invalid_query_parameters_ignored(client):
    assert client.get("/api/sensors?history=abc").status_code == 200
    assert client.get("/api/sensors/knob?limit=-5").status_code == 200


def test_invalid_messages_visible_in_api(client, service):
    service.handle_message("arduino/buttons", b"{broken")
    service.handle_message("arduino/other", b"1")
    data = client.get("/api/status").get_json()
    assert data["stats"]["messages_invalid"] == 1
    assert data["stats"]["messages_unsupported"] == 1
    assert len(data["errors"]) == 2


def test_app_without_mqtt_service():
    client = create_app().test_client()
    assert client.get("/").status_code == 200
    assert client.get("/api/status").get_json()["mqtt"]["state"] == "disabled"


def test_module_level_app_does_not_connect_on_import():
    assert app_module.mqtt_service.get_status()["state"] == "stopped"
    assert app_module.app.test_client().get("/health").status_code == 200
