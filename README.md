# Arduino IoT Monitoring Dashboard

AI-assisted development of a real-time IoT monitoring dashboard. A RAG-enabled Python
coding agent (Ollama + Aider) builds and maintains a Flask web application that
shows MQTT data published by an **Arduino UNO R4 WiFi**.

```
Arduino UNO R4 WiFi --MQTT--> broker 192.168.232.253:1883 --> paho-mqtt thread
                                                               |
                                                     SensorStore (thread-safe)
                                                               |
                    Browser <-- fetch() every 1 s -- Flask JSON API / dashboard
```

## Project structure

| File | Purpose | Task |
|---|---|---|
| `mqtt_investigate.py` | Listens to `arduino/#`, writes payload structure / types / units report | 1 |
| `agent.py` | RAG coding agent: knowledge base, retrieval, Aider generation, tests, self-correction, human-approved Git push | 2, 3 |
| `prompts/development_prompts.json` | Predefined development prompts for the agent | 3 |
| `config.py` | MQTT broker parameters, topics, units, web settings (env-overridable) | 3, 4 |
| `payload.py` | MQTT payload parsing and validation (`PayloadError`) | 4 |
| `sensor_store.py` | Thread-safe storage of latest values, history, statistics, error log | 4 |
| `mqtt_client.py` | `MQTTService`: background loop, subscriptions, auto-reconnect, status | 4 |
| `app.py` | Flask app factory, dashboard page and JSON API | 4 |
| `templates/`, `static/` | Dashboard HTML, live-update JavaScript (no CDN), CSS | 4 |
| `tests/` | 70+ pytest tests, no Arduino / broker required (fake MQTT client) | 5 |
| `requirements*.txt`, `Dockerfile`, `.dockerignore` | Dependencies and container | 6 |
| `Jenkinsfile` | CI/CD: checkout, syntax, tests, build, deploy, verify, SCM polling | 7 |
| `docs/` | Task analysis, MQTT investigation template, demonstration guide | 1, 8 |

## Quick start (local)

```powershell
cd arduino-iot-dashboard
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

python -m pytest -v                 # automated tests (offline)
python app.py                       # dashboard on http://127.0.0.1:5000/
```

Override settings with environment variables, e.g.:

```powershell
$env:MQTT_HOST = "192.168.232.253"; $env:MQTT_PORT = "1883"; $env:FLASK_PORT = "5000"
python app.py
```

## Task 1 - MQTT investigation

```powershell
python mqtt_investigate.py --duration 60
```

Creates `docs/mqtt_investigation_report.md` (topics, message counts, publish intervals,
payload format, field names, data types, min/max, probable units). If field names differ
from the defaults, adjust `FIELD_UNITS` / `SENSOR_META` in `config.py`. Quick manual check
with mosquitto clients: `mosquitto_sub -h 192.168.232.253 -p 1883 -t "arduino/#" -v`.

## Tasks 2-3 - RAG coding agent

Prerequisites: [Ollama](https://ollama.com) running locally and Aider installed.

```powershell
pip install -r requirements-agent.txt
ollama pull nomic-embed-text
ollama pull qwen2.5-coder:3b

python agent.py --index                                   # rebuild the knowledge base
python agent.py --retrieve "How do I subscribe to several MQTT topics with paho?"
python agent.py --retrieve "Protect a shared dictionary used by two threads"
python agent.py --check                                   # dependency check + tests
python agent.py --prompts                                 # list development prompts
python agent.py                                           # interactive session (choose prompt number)
python agent.py --prompt status                           # run a predefined prompt
```

The knowledge base covers six categories: MQTT with Python (paho-mqtt), Flask,
JSON processing, concurrency/thread safety, real-time web visualisation (Fetch, SSE,
Canvas, DOM) and automated testing (pytest, fixtures, monkeypatch, unittest.mock,
Flask testing).

Agent workflow: clean Git tree check -> dependency check -> run existing tests ->
prompt -> retrieval (`rag_context.md`) -> Aider edits `APP_FILES` (tests are read-only) ->
syntax + pytest + smoke test -> on failure errors are fed back (max 3 attempts) ->
diff shown -> **human approval** -> `git add/commit/push` -> Jenkins detects the change.

## Tasks 6-7 - GitHub, Docker, Jenkins (performed by you)

```powershell
git init; git add .; git commit -m "Initial IoT dashboard"
git branch -M main
git remote add origin https://github.com/<user>/arduino-iot-dashboard.git
git push -u origin main
```

Optional local container test:

```powershell
docker build -t arduino-iot-dashboard .
docker run --rm -p 5001:5000 -e MQTT_HOST=192.168.232.253 arduino-iot-dashboard
```

Jenkins: *New Item -> Pipeline -> Pipeline script from SCM -> Git* with the repository URL,
branch `*/main`, script path `Jenkinsfile`. The `pollSCM('H/2 * * * *')` trigger makes the
job detect new commits automatically (run the job once manually so the trigger is registered).
The deployed dashboard is served on `http://<jenkins-host>:5001/` (change `HOST_PORT` in the
Jenkinsfile if needed). The Jenkins host needs Docker and must reach the broker network.

## API

| Endpoint | Description |
|---|---|
| `GET /` | Dashboard |
| `GET /health` | `{"status": "ok"}` |
| `GET /api/status` | MQTT state (`connecting`, `connected`, `reconnecting`, `connection_refused`, `stopped`, `disabled`), broker, topics, statistics, recent errors |
| `GET /api/sensors?history=N` | Latest values with units, age, stale flag, optional history |
| `GET /api/sensors/<sensor>?limit=N` | One sensor: latest reading and history; JSON 404 for unknown sensor |
