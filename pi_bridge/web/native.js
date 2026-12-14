"use strict";

const byId = (id) => document.getElementById(id);
let lastPressed = "";
let refreshing = false;
let latestStatus = null;
let startingMotion = false;

function list(id, lines) {
  byId(id).replaceChildren(...lines.map((line) => {
    const row = document.createElement("li");
    row.textContent = line;
    return row;
  }));
}

function desktopUsbStatus(link) {
  if (!link) return "";
  const speed = link.negotiated || "waiting for Windows";
  const interval = link.poll_us === null ? "" : ` · ${link.poll_us} µs advertised mouse interval`;
  return `Desktop USB · ${speed} (requested ${link.requested})${interval}`;
}

function motionSummary(motion) {
  const trace = motion.result;
  byId("motion-start").disabled = startingMotion || motion.remaining > 0 || motion.processing;
  if (!startingMotion) {
    byId("motion-progress").textContent = motion.remaining ? `Capturing · ${motion.remaining}s remaining`
      : motion.processing ? "Summarizing capture…" : trace ? "Capture complete" : "";
  }
  motionGraphs.setCapture(trace?.id);
  list("motion-lines", trace?.lines || []);
  list("motion-controls", (trace?.controls || []).map(([at, control]) => `${at.toFixed(3)}s · ${control}`));
  const peaks = trace?.peaks || [];
  byId("motion-peaks").hidden = peaks.length === 0;
  byId("motion-rows").replaceChildren(...peaks.map(([at, raw, sent, queue]) => {
    const row = document.createElement("tr");
    for (const value of [at.toFixed(3), raw?.join(" / ") ?? "Generated", sent.join(" / "), queue?.toFixed(2) ?? "—"]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    return row;
  }));
}

async function refresh() {
  if (refreshing || document.hidden) return;
  refreshing = true;
  try {
    const response = await fetch("/api/status", { cache: "no-store", signal: AbortSignal.timeout(2000) });
    if (!response.ok) throw new Error("Dashboard unavailable");
    const status = await response.json();
    latestStatus = status;
    const fields = {
      connection: status.connection,
      "last-control": status.control,
      received: status.received.toLocaleString(),
      written: status.written.toLocaleString(),
      "queue-waits": status.queue_waits.toLocaleString(),
      "desktop-usb": desktopUsbStatus(status.desktop_usb),
    };
    for (const [id, value] of Object.entries(fields)) byId(id).textContent = value;
    lastPressed = status.pressed;
    byId("capture").disabled = !lastPressed;
    byId("diagnostic-report").disabled = false;
    list("timings", status.timings);
    list("input-history", status.inputs.slice().reverse());
    motionSummary(status.motion || { remaining: 0, result: null });
  } catch {
    byId("connection").textContent = "Waiting for the Pi connection";
  } finally {
    refreshing = false;
  }
}

byId("capture").addEventListener("click", () => {
  byId("trigger").value = lastPressed;
  byId("trigger").focus();
});
refresh();
setInterval(refresh, 1000);

byId("motion-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (startingMotion || byId("motion-start").disabled) return;
  startingMotion = true;
  byId("motion-start").disabled = true;
  byId("motion-progress").textContent = "Starting capture…";
  const form = event.currentTarget;
  try {
    const response = await fetch(form.action, { method: "POST", body: new URLSearchParams(new FormData(form)),
      signal: AbortSignal.timeout(3000) });
    if (!response.ok) throw new Error("Capture unavailable");
  } catch {
    byId("motion-progress").textContent = "Could not start the capture. Refresh the dashboard and try again.";
  } finally {
    startingMotion = false;
    byId("motion-start").disabled = false;
    refresh();
  }
});

byId("diagnostic-report").addEventListener("click", () => {
  if (!latestStatus) return;
  const { connection, received, written, queue_waits, timings, inputs, motion, desktop_usb } = latestStatus;
  const trace = motion?.result;
  const movement = trace ? ["", "10-second motion trace", ...trace.lines,
    "Largest movement reports · time | receiver X/Y | desktop X/Y | queue time",
    ...trace.peaks.map(([at, raw, sent, queue]) => `${at.toFixed(3)}s | ${raw?.join("/") ?? "generated"} | ${sent.join("/")} | ${queue === null ? "—" : `${queue.toFixed(2)}ms`}`),
    "Logitech button events", ...trace.controls.map(([at, control]) => `${at.toFixed(3)}s · ${control}`)] : [];
  const report = ["HWAC mouse bridge", connection, desktopUsbStatus(desktop_usb), `Receiver reports · ${received}`,
    `Desktop writes · ${written}`, `Queue waits · ${queue_waits}`, ...timings,
    "Recent input", ...inputs, ...movement, ""].join("\n");
  const url = URL.createObjectURL(new Blob([report], { type: "text/plain" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "hwac-diagnostics.txt";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

byId("backup-file").addEventListener("change", async (event) => {
  const [file] = event.target.files;
  if (!file) return;
  if (file.size > 64000) {
    byId("import-status").textContent = "Choose a HWAC backup smaller than 64 KB.";
    return;
  }
  if (!window.confirm("Replace saved settings and profiles with this backup? Automation will pause.")) {
    event.target.value = "";
    return;
  }
  const form = byId("backup-form");
  form.elements.backup.value = await file.text();
  form.requestSubmit();
});

const pad = byId("test-pad");
const start = byId("test-start");
let test = null;

function finish(at) {
  const { count, peak, started, duration, timer } = test;
  const seconds = started === null ? 0 : Math.min(duration, (at - started) / 1000);
  const average = seconds > 0 ? count / seconds : 0;
  clearTimeout(timer);
  byId("test-result").textContent = `Clicks ${count} · Average ${average.toFixed(2)} CPS · Peak ${peak} CPS`;
  pad.textContent = "Click here to measure desktop delivery";
  start.textContent = "Start test";
  test = null;
}

start.addEventListener("click", () => {
  if (test) {
    finish(performance.now());
    return;
  }
  test = { button: Number(byId("test-button").value), duration: Number(byId("test-duration").value),
    count: 0, peak: 0, started: null, recent: [], timer: null };
  start.textContent = "End test";
  pad.textContent = "The first matching click starts the timer";
  byId("test-result").textContent = "Clicks 0 · Average 0 CPS · Peak 0 CPS";
  pad.focus();
});

pad.addEventListener("contextmenu", (event) => { if (test) event.preventDefault(); });
pad.addEventListener("mousedown", (event) => {
  if (!test || event.button !== test.button) return;
  event.preventDefault();
  const now = performance.now();
  if (test.started === null) {
    test.started = now;
    test.timer = setTimeout(() => finish(performance.now()), test.duration * 1000);
  }
  if (now - test.started >= test.duration * 1000) {
    finish(now);
    return;
  }
  test.count++;
  test.recent = test.recent.filter((time) => now - time < 1000);
  test.recent.push(now);
  test.peak = Math.max(test.peak, test.recent.length);
  pad.textContent = `${test.count} clicks`;
});
