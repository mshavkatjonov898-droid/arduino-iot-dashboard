/* Real-time dashboard: polls the JSON API and redraws without page reload.
   No external libraries (works without Internet access in the lab). */

(function () {
    "use strict";

    var cfg = window.DASHBOARD_CONFIG || { refreshMs: 1000, historyPoints: 60 };
    var COLORS = ["#2563eb", "#dc2626", "#16a34a", "#d97706", "#7c3aed", "#0891b2"];
    var failures = 0;

    function el(id) { return document.getElementById(id); }

    function text(value) {
        if (value === null || value === undefined) { return "\u2014"; }
        if (typeof value === "boolean") { return value ? "ON" : "OFF"; }
        if (typeof value === "number") {
            return Number.isInteger(value) ? String(value) : value.toFixed(2);
        }
        return String(value);
    }

    function setBadge(node, label, kind) {
        node.textContent = label;
        node.className = "badge badge-" + kind;
    }

    function formatAge(seconds) {
        if (seconds === null || seconds === undefined) { return "no data"; }
        if (seconds < 1) { return "just now"; }
        if (seconds < 60) { return Math.round(seconds) + " s ago"; }
        return Math.round(seconds / 60) + " min ago";
    }

    function renderValues(sensor, entry) {
        var box = el("values-" + sensor);
        var names = Object.keys(entry.values || {});
        if (!entry.available || names.length === 0) {
            box.innerHTML = '<p class="empty">No data available</p>';
            return;
        }
        var html = "";
        names.forEach(function (name) {
            var item = entry.values[name];
            var cls = typeof item.value === "boolean" ? (item.value ? " on" : " off") : "";
            html += '<div class="value' + cls + '"><span class="label"></span>' +
                    '<span class="number"></span><span class="unit"></span></div>';
        });
        box.innerHTML = html;
        // fill using textContent (never inject payload text as HTML)
        var rows = box.querySelectorAll(".value");
        names.forEach(function (name, i) {
            rows[i].querySelector(".label").textContent = name;
            rows[i].querySelector(".number").textContent = text(entry.values[name].value);
            rows[i].querySelector(".unit").textContent = entry.values[name].unit || "";
        });
    }

    function numericSeries(history) {
        var series = {};
        (history || []).forEach(function (point) {
            Object.keys(point.fields).forEach(function (name) {
                var v = point.fields[name];
                if (typeof v === "boolean") { v = v ? 1 : 0; }
                if (typeof v !== "number") { return; }
                (series[name] = series[name] || []).push(v);
            });
        });
        return series;
    }

    function drawChart(sensor, history) {
        var canvas = el("chart-" + sensor);
        if (!canvas || !canvas.getContext) { return; }
        var ctx = canvas.getContext("2d");
        var w = canvas.width, h = canvas.height, pad = 6;
        ctx.clearRect(0, 0, w, h);

        var series = numericSeries(history);
        var names = Object.keys(series);
        if (names.length === 0) {
            ctx.fillStyle = "#94a3b8";
            ctx.font = "12px sans-serif";
            ctx.fillText("no numeric history", pad, h / 2);
            return;
        }

        names.forEach(function (name, index) {
            var data = series[name];
            var min = Math.min.apply(null, data), max = Math.max.apply(null, data);
            if (min === max) { min -= 1; max += 1; }
            ctx.strokeStyle = COLORS[index % COLORS.length];
            ctx.lineWidth = 2;
            ctx.beginPath();
            data.forEach(function (v, i) {
                var x = pad + (data.length === 1 ? 0 : i * (w - 2 * pad) / (data.length - 1));
                var y = h - pad - (v - min) * (h - 2 * pad) / (max - min);
                if (i === 0) { ctx.moveTo(x, y); } else { ctx.lineTo(x, y); }
            });
            ctx.stroke();
            ctx.fillStyle = COLORS[index % COLORS.length];
            ctx.font = "11px sans-serif";
            ctx.fillText(name, pad + index * 80, 12);
        });
    }

    function renderStatus(mqtt) {
        var node = el("mqtt-status");
        var state = (mqtt && mqtt.state) || "unknown";
        if (mqtt && mqtt.connected) {
            setBadge(node, "MQTT: connected", "ok");
        } else if (state === "connecting" || state === "reconnecting") {
            setBadge(node, "MQTT: " + state + "\u2026", "warn");
        } else {
            setBadge(node, "MQTT: " + state, "error");
        }
        node.title = (mqtt && mqtt.last_error) || "";
    }

    function renderStats(stats, errors) {
        el("stat-received").textContent = stats.messages_received || 0;
        el("stat-valid").textContent = stats.messages_valid || 0;
        el("stat-invalid").textContent = stats.messages_invalid || 0;
        el("stat-unsupported").textContent = stats.messages_unsupported || 0;

        var body = el("errors");
        body.innerHTML = "";
        if (!errors || errors.length === 0) {
            body.innerHTML = '<tr><td colspan="4" class="empty">None</td></tr>';
            return;
        }
        errors.slice(-10).reverse().forEach(function (e) {
            var row = document.createElement("tr");
            [new Date(e.timestamp * 1000).toLocaleTimeString(), e.topic, e.payload, e.reason]
                .forEach(function (value) {
                    var cell = document.createElement("td");
                    cell.textContent = value;
                    row.appendChild(cell);
                });
            body.appendChild(row);
        });
    }

    function render(data) {
        var anyData = false;
        Object.keys(data.sensors).forEach(function (sensor) {
            var entry = data.sensors[sensor];
            var card = el("card-" + sensor);
            if (!card) { return; }
            anyData = anyData || entry.available;
            card.classList.toggle("stale", entry.available && entry.stale);
            card.classList.toggle("nodata", !entry.available);
            el("age-" + sensor).textContent = formatAge(entry.age_seconds);
            renderValues(sensor, entry);
            drawChart(sensor, entry.history);
        });
        el("no-data").style.display = anyData ? "none" : "block";
        renderStatus(data.mqtt);
        renderStats(data.stats || {}, data.errors);
    }

    function refresh() {
        fetch("/api/sensors?history=" + cfg.historyPoints, { cache: "no-store" })
            .then(function (response) {
                if (!response.ok) { throw new Error("HTTP " + response.status); }
                return response.json();
            })
            .then(function (data) {
                failures = 0;
                setBadge(el("server-status"), "Server: online", "ok");
                render(data);
            })
            .catch(function () {
                failures += 1;
                setBadge(el("server-status"), "Server: unreachable", "error");
            })
            .finally(function () {
                // back off when the server is down, never stop trying
                setTimeout(refresh, Math.min(cfg.refreshMs * (1 + failures), 10000));
            });
    }

    refresh();
})();
