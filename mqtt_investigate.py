"""Task 1 - MQTT data investigation.

Connects to the broker, listens to the Arduino topics for a fixed time and
writes a report describing payload structure, data types, value ranges,
probable units and publishing intervals.

Usage:
    python mqtt_investigate.py                       # 60 s on arduino/#
    python mqtt_investigate.py --duration 120
    python mqtt_investigate.py --host 192.168.232.253 --port 1883 --topic arduino/#

Output:
    docs/mqtt_investigation_report.md   human readable report
    docs/mqtt_samples.json              raw samples (first 20 per topic)
"""

import argparse
import json
import statistics
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path

import paho.mqtt.client as mqtt

import config
from payload import PayloadError, parse_payload, type_name, unit_for

SAMPLES_PER_TOPIC = 20


class Investigator:

    def __init__(self):
        self.lock = threading.Lock()
        self.messages = defaultdict(list)   # topic -> [(time, raw_text)]
        self.fields = defaultdict(lambda: defaultdict(list))  # topic -> field -> values
        self.errors = defaultdict(list)
        self.connected = threading.Event()

    def on_connect(self, client, userdata, flags, reason_code, properties=None):
        print("Connected:", reason_code)
        for topic in userdata["topics"]:
            client.subscribe(topic)
            print("Subscribed:", topic)
        self.connected.set()

    def on_message(self, client, userdata, message):
        raw = message.payload.decode("utf-8", errors="replace")
        now = time.time()
        print(f"[{time.strftime('%H:%M:%S')}] {message.topic}  qos={message.qos} "
              f"retain={message.retain}  {raw}")

        with self.lock:
            self.messages[message.topic].append((now, raw))
            try:
                for name, value in parse_payload(message.payload).items():
                    self.fields[message.topic][name].append(value)
            except PayloadError as error:
                self.errors[message.topic].append(f"{raw!r}: {error}")


def detect_format(raw):
    text = raw.strip()
    if text.startswith("{"):
        return "JSON object"
    if text.startswith("["):
        return "JSON array"
    try:
        float(text)
        return "plain number"
    except ValueError:
        pass
    if "=" in text or ":" in text:
        return "key/value text"
    return "plain text"


def summarise_field(sensor, name, values):
    types = sorted({type_name(v) for v in values})
    numbers = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    row = {
        "field": name,
        "types": ", ".join(types),
        "unit": unit_for(sensor, name) or "-",
        "count": len(values),
        "min": min(numbers) if numbers else "-",
        "max": max(numbers) if numbers else "-",
        "distinct": sorted({str(v) for v in values})[:8],
    }
    return row


def build_report(inv, args, duration):
    lines = [
        "# MQTT Data Investigation Report",
        "",
        f"* Broker: `{args.host}:{args.port}`",
        f"* Subscription: `{', '.join(args.topic)}`",
        f"* Listening time: {duration:.0f} s",
        f"* Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        "",
    ]

    expected = list(config.TOPICS.keys())
    seen = sorted(inv.messages.keys())
    missing = [t for t in expected if t not in inv.messages]
    extra = [t for t in seen if t not in config.TOPICS]

    lines += ["## Summary", "", "| Topic | Messages | Avg. interval (s) | Format | Example |",
              "|---|---|---|---|---|"]

    for topic in sorted(set(seen) | set(expected)):
        msgs = inv.messages.get(topic, [])
        if len(msgs) > 1:
            gaps = [b[0] - a[0] for a, b in zip(msgs, msgs[1:])]
            interval = f"{statistics.mean(gaps):.2f}"
        else:
            interval = "-"
        example = msgs[-1][1].replace("|", "\\|") if msgs else "(no message)"
        fmt = detect_format(msgs[-1][1]) if msgs else "-"
        lines.append(f"| `{topic}` | {len(msgs)} | {interval} | {fmt} | `{example}` |")

    if missing:
        lines += ["", "**No messages received on:** " + ", ".join(f"`{t}`" for t in missing)]
    if extra:
        lines += ["", "**Other topics seen (not used by the dashboard):** "
                  + ", ".join(f"`{t}`" for t in extra)]

    for topic in seen:
        sensor = config.TOPICS.get(topic, topic)
        lines += ["", f"## `{topic}`", "",
                  "| Field | Data type | Probable unit | Count | Min | Max | Observed values |",
                  "|---|---|---|---|---|---|---|"]
        for name, values in inv.fields[topic].items():
            r = summarise_field(sensor, name, values)
            observed = ", ".join(r["distinct"]).replace("|", "\\|")
            lines.append(f"| `{r['field']}` | {r['types']} | {r['unit']} | {r['count']} "
                         f"| {r['min']} | {r['max']} | {observed} |")
        if inv.errors[topic]:
            lines += ["", "Rejected payloads:", ""]
            lines += [f"* {e}" for e in inv.errors[topic][:10]]

    lines += ["", "## Notes for the developer", "",
              "* Verify units against the Arduino sketch (e.g. DHT/thermistor gives \u00b0C, "
              "HC-SR04 distance is usually cm, knob = analogRead 0-1023 (14-bit 0-16383 on R4 "
              "if analogReadResolution(14) is used), movement/buttons are 0/1 states).",
              "* If field names differ from the defaults, update `FIELD_UNITS` and "
              "`SENSOR_META` in `config.py`.", ""]

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Investigate Arduino MQTT topics")
    parser.add_argument("--host", default=config.MQTT_HOST)
    parser.add_argument("--port", type=int, default=config.MQTT_PORT)
    parser.add_argument("--topic", action="append",
                        help="topic filter (repeatable), default arduino/#")
    parser.add_argument("--duration", type=int, default=60, help="seconds to listen")
    parser.add_argument("--output", default="docs/mqtt_investigation_report.md")
    args = parser.parse_args()
    args.topic = args.topic or ["arduino/#"]

    inv = Investigator()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id=config.MQTT_CLIENT_ID + "-investigate",
                         userdata={"topics": args.topic})
    if config.MQTT_USERNAME:
        client.username_pw_set(config.MQTT_USERNAME, config.MQTT_PASSWORD)
    client.on_connect = inv.on_connect
    client.on_message = inv.on_message

    print(f"Connecting to {args.host}:{args.port} ...")
    try:
        client.connect(args.host, args.port, keepalive=60)
    except OSError as error:
        print("Cannot connect to broker:", error)
        sys.exit(1)

    client.loop_start()
    start = time.time()
    try:
        if not inv.connected.wait(timeout=15):
            print("Broker did not accept the connection within 15 s")
            sys.exit(1)
        print(f"Listening for {args.duration} s (Ctrl+C to stop early)...")
        time.sleep(args.duration)
    except KeyboardInterrupt:
        print("\nStopped by user")
    finally:
        client.loop_stop()
        client.disconnect()

    duration = time.time() - start
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)

    with inv.lock:
        report = build_report(inv, args, duration)
        samples = {t: [m[1] for m in msgs[:SAMPLES_PER_TOPIC]]
                   for t, msgs in inv.messages.items()}

    output.write_text(report, encoding="utf-8")
    output.with_name("mqtt_samples.json").write_text(
        json.dumps(samples, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n" + report)
    print("Report written to", output)


if __name__ == "__main__":
    main()
