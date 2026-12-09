# Demonstration Guide (Task 8)

## 1. Data source (Task 1)
```powershell
python mqtt_investigate.py --duration 30
```
Show live messages and the generated `docs/mqtt_investigation_report.md`.

## 2. RAG mechanism (Task 2)
```powershell
python agent.py --index
python agent.py --retrieve "subscribe to multiple topics and reconnect automatically with paho mqtt"
python agent.py --retrieve "Flask route returning JSON with jsonify"
python agent.py --retrieve "share data between threads safely with a lock"
python agent.py --retrieve "update a web page periodically with fetch"
python agent.py --retrieve "pytest fixture with Flask test client"
```
Explain: documents are downloaded -> cleaned with BeautifulSoup -> split into 1200-character
chunks with 200 overlap -> embedded with `nomic-embed-text` (`search_document:` prefix) ->
stored in `knowledge.json`. A question is embedded (`search_query:` prefix), cosine
similarity is computed with NumPy, the top 4 chunks are written to `rag_context.md`, and
Aider passes them to the coding model as read-only context.

## 3. Coding agent workflow (Tasks 3-4)
```powershell
python agent.py --check
python agent.py            # choose e.g. prompt 2 "Improve MQTT connection status display"
```
Point out: clean-tree check, dependency check, baseline tests, retrieval, Aider generation,
automatic tests, error feedback loop (max 3 attempts), diff, human approval, Git push.

## 4. Automated tests (Task 5)
```powershell
python -m pytest -v
```
Explain the `FakeMQTTClient` (conftest.py): the MQTT service is created with a
`client_factory`, so tests call `_on_connect`, `_on_disconnect`, `_on_message` directly -
no Arduino and no broker needed.

## 5. CI/CD (Tasks 6-7)
Make a small visible change (e.g. dashboard title via the agent), approve the push, and show
Jenkins starting automatically (poll every 2 min): Checkout -> Syntax validation ->
Automated tests -> Build Docker image -> Deploy -> Verify.

## 6. Result
Open `http://<jenkins-host>:5001/` - live sensor values, charts, "MQTT: connected" badge.
Stop/disconnect the broker or network briefly to show "reconnecting" and automatic recovery.

## Talking points - generated code
* `payload.parse_payload` - format detection, type coercion, validation.
* `SensorStore` - `RLock`, bounded `deque` history, deep copies, statistics.
* `MQTTService` - VERSION2 callbacks, subscribe in `on_connect`, `connect_async` + `loop_start`,
  `reconnect_delay_set`, `on_connect_fail`, `handle_message` never raises.
* `create_app` - application factory, JSON API, JSON 404 handler.
* `dashboard.js` - polling with back-off, `textContent` rendering, canvas charts, stale data.
