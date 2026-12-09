# Task Analysis - AI-Assisted Development of a Real-Time IoT Monitoring Dashboard

**Objective:** adapt the existing RAG-enabled Python coding agent
(`student-grade-manager/agent.py`) to develop, test and deploy a real-time web
application that visualises MQTT data published by an Arduino UNO R4 WiFi.

## Requirements -> implementation

| # | Requirement | Implementation |
|---|---|---|
| 1 | Connect to broker 192.168.232.253:1883, investigate 5 topics, identify payload structure, types, units, values | `mqtt_investigate.py` -> `docs/mqtt_investigation_report.md`; template in `docs/MQTT_INVESTIGATION.md` |
| 2 | Extend `agent.py` knowledge base: MQTT, Flask, JSON, concurrency, real-time visualisation, testing; rebuild and demonstrate retrieval | `DOCUMENTATION` dict (6 categories, 22 sources), `--index`, `--retrieve "..."` shows score, category, source |
| 3 | Configure source files, broker parameters, prompts, dependencies, test commands, Git publication; generation, testing, error correction, human approval | `APP_FILES`, `READ_ONLY_FILES`, `MQTT_HOST/PORT/TOPICS`, `prompts/development_prompts.json`, `DEPENDENCIES` + `check_dependencies()`, `TEST_COMMANDS`, `GIT_REMOTE/GIT_BRANCH/PUBLISH_FILES` + `publish()` with y/n approval, `MAX_ATTEMPTS` loop |
| 4 | Dashboard: connect, subscribe to 5 topics, process data, show real-time values, no manual refresh, connection status, malformed messages, reconnect, works without data | `mqtt_client.py` (subscribe in `on_connect`, `connect_async` + `loop_start`, `reconnect_delay_set`, `on_connect_fail`), `payload.py`, `sensor_store.py`, `app.py`, `static/dashboard.js` (fetch polling, canvas charts, status badges, "no data" state) |
| 5 | Unit tests: payload processing, storage/retrieval, invalid messages, unsupported topics, Flask availability, JSON API; independent of Arduino/broker | `tests/test_payload.py`, `tests/test_sensor_store.py`, `tests/test_mqtt_client.py`, `tests/test_app.py` with `FakeMQTTClient` |
| 6 | GitHub repo, dependencies, Docker configuration, publish | `requirements.txt`, `requirements-dev.txt`, `requirements-agent.txt`, `Dockerfile`, `.dockerignore`, `.gitignore` (git commands: user) |
| 7 | Jenkins: retrieve from GitHub, validate syntax, run tests, build image, deploy, verify, auto-detect changes | `Jenkinsfile` stages *Checkout, Syntax validation, Automated tests, Build Docker image, Deploy, Verify*; `pollSCM` trigger (job creation: user) |
| 8 | Demonstration | `docs/DEMO_GUIDE.md` |

## Key design decisions

* **paho-mqtt 2.x** with `CallbackAPIVersion.VERSION2`; network loop in a background
  thread (`loop_start`), so Flask request threads and the MQTT thread run concurrently.
* **Thread safety:** all shared state lives in `SensorStore`, guarded by `threading.RLock`;
  readers get deep copies; history is a bounded `collections.deque`.
* **Resilience:** `connect_async` lets the web server start while the broker is down;
  paho reconnects automatically (1 s .. 30 s back-off); subscriptions are renewed in
  `on_connect`; `handle_message` never raises, so one bad message cannot kill the MQTT thread.
* **Unknown payload format:** the exact Arduino payloads must be confirmed in Task 1, so the
  parser accepts JSON objects/arrays/scalars, plain numbers, `key=value` text and single words,
  and rejects empty / non-UTF-8 / broken JSON / NaN / oversized payloads.
* **Real-time UI without dependencies:** the browser polls `/api/sensors` every second with
  `fetch()` and draws charts on `<canvas>`; no CDN, so it works on an isolated lab network.
  Payload text is inserted with `textContent` (no HTML injection).
* **Testability:** `create_app(store, mqtt_service)` factory and an injectable
  `client_factory` let tests replace paho with a fake client.
* **Unique client id** (`iot-dashboard-<random>`) so several dashboards on the same broker do
  not disconnect each other.
* **Deployment** uses host port 5001 so it can run next to the previous grade-manager
  application on port 5000.
