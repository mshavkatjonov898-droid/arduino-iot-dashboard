"""Flask web dashboard for real-time Arduino UNO R4 WiFi sensor data.

Run:  python app.py
Open: http://127.0.0.1:5000/

JSON API
  GET /health                 application availability
  GET /api/status             MQTT connection status and message statistics
  GET /api/sensors            latest value of every sensor (+ ?history=N)
  GET /api/sensors/<sensor>   latest value and history of one sensor
"""

import logging

from flask import Flask, jsonify, render_template, request

import config
from mqtt_client import MQTTService
from payload import unit_for
from sensor_store import SensorStore, UnsupportedTopicError

MAX_HISTORY = 500


def _with_units(sensor, fields):
    return {
        name: {"value": value, "unit": unit_for(sensor, name)}
        for name, value in fields.items()
    }


def _int_arg(name, default, maximum=MAX_HISTORY):
    try:
        value = int(request.args.get(name, default))
    except (TypeError, ValueError):
        return default
    return max(0, min(value, maximum))


def create_app(store=None, mqtt_service=None):
    """Application factory. Tests pass their own store and fake service."""

    app = Flask(__name__)
    store = store if store is not None else SensorStore()
    app.config["STORE"] = store
    app.config["MQTT_SERVICE"] = mqtt_service

    def mqtt_status():
        if mqtt_service is None:
            return {
                "state": "disabled",
                "connected": False,
                "broker": f"{config.MQTT_HOST}:{config.MQTT_PORT}",
                "topics": list(store.topics.keys()),
            }
        return mqtt_service.get_status()

    @app.route("/")
    def index():
        return render_template(
            "index.html",
            sensors=store.sensors,
            meta=config.SENSOR_META,
            topics=store.topics,
            broker=f"{config.MQTT_HOST}:{config.MQTT_PORT}",
            refresh_ms=config.DASHBOARD_REFRESH_MS,
            stale_after=config.STALE_AFTER_SECONDS,
        )

    @app.route("/health")
    def health():
        return jsonify({"status": "ok"})

    @app.route("/api/status")
    def api_status():
        return jsonify({
            "mqtt": mqtt_status(),
            "stats": store.stats(),
            "has_data": store.has_data(),
            "errors": store.errors(),
        })

    @app.route("/api/sensors")
    def api_sensors():
        snapshot = store.snapshot(history_limit=_int_arg("history", 0))

        for sensor, entry in snapshot["sensors"].items():
            entry["title"] = config.SENSOR_META.get(sensor, {}).get("title", sensor)
            entry["values"] = _with_units(sensor, entry["fields"])

        snapshot["mqtt"] = mqtt_status()
        return jsonify(snapshot)

    @app.route("/api/sensors/<sensor>")
    def api_sensor(sensor):
        try:
            history = store.history(sensor, limit=_int_arg("limit", 50))
        except UnsupportedTopicError:
            return jsonify({"error": "Unknown sensor", "sensor": sensor}), 404

        latest = store.latest(sensor)

        return jsonify({
            "sensor": sensor,
            "available": latest is not None,
            "latest": latest,
            "values": _with_units(sensor, latest["fields"]) if latest else {},
            "history": history,
        })

    @app.errorhandler(404)
    def not_found(error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Not found", "path": request.path}), 404
        return error

    @app.errorhandler(500)
    def server_error(error):
        return jsonify({"error": "Internal server error"}), 500

    return app


# Module level objects (used by `python app.py`, Docker and `from app import app`).
# The MQTT client is created here but only started in main().

store = SensorStore()
mqtt_service = MQTTService(store)
app = create_app(store, mqtt_service)


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    mqtt_service.start()
    try:
        app.run(host=config.FLASK_HOST, port=config.FLASK_PORT,
                threaded=True, use_reloader=False)
    finally:
        mqtt_service.stop()


if __name__ == "__main__":
    main()
