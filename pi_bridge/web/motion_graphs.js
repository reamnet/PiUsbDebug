"use strict";

const motionGraphs = (() => {
  let binUs = 50_000;
  const colors = ["#65e6c1", "#ffcc8d"];
  const views = {
    x: ["X movement", "Peak HID counts"],
    y: ["Y movement", "Peak HID counts"],
    wheel: ["Vertical scroll", "HID counts summed"],
    pan: ["Horizontal scroll", "HID counts summed"],
    reports: ["Report counts", "Reports"],
    timing: ["USB timing", "Peak milliseconds"],
  };
  const element = (id) => document.getElementById(`motion-graph${id ? `-${id}` : ""}`);
  const chart = element("");
  const canvas = element("plot");
  const select = element("view");
  const time = element("time");
  const load = element("load");
  const status = element("status");
  const format = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format;
  let captureId, capture, series, names;

  const panel = document.getElementById("motion-trace");
  let visible = false;
  let pending = false;
  let generation = 0;
  const bins = new Map();

  new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; }).observe(panel);

  function setCapture(id) {
    if (captureId === id) {
      if (id === "live") refreshLive();
      return;
    }
    generation++;
    bins.clear();
    captureId = id;
    capture = null;
    chart.hidden = true;
    element("tools").hidden = id === undefined;
    load.hidden = load.disabled = false;
    status.textContent = "";
    element("download").hidden = id === "live";
    if (id === "live") {
      load.hidden = true;
      refreshLive();
    }
  }

  function populate(mouse, vendor) {
    const options = Object.entries(views).map(([key, [label]]) => new Option(label, key));
    for (const [kind, buttons] of [["button", mouse], ["vendor", vendor]]) {
      for (const name of buttons) options.push(new Option(`${name} button presses`, `${kind}:${name}`));
    }
    select.replaceChildren(...options);
  }

  async function refreshLive() {
    if (pending || document.hidden || !panel.open || !visible) return;
    const requested = generation;
    pending = true;
    try {
      const response = await fetch("/api/motion-live?cursor=" + encodeURIComponent(capture?.cursor || ""),
        { signal: AbortSignal.timeout(5000) });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (!data || generation !== requested) return;
      const follow = !capture || time.value === time.max;
      if (data.reset) {
        bins.clear();
        const previous = select.value;
        populate(data.buttons, data.vendor);
        if ([...select.options].some(option => option.value === previous)) select.value = previous;
      }
      for (const index of bins.keys()) if (index < data.first) bins.delete(index);
      for (const [index, row] of Object.entries(data.bins)) bins.set(Number(index), row);
      binUs = data.width;
      capture = { ...data, duration_us: (data.last - data.first + 1) * binUs };
      chart.hidden = false;
      status.textContent = "Live · time relative to visible window" +
        (data.trimmed.some(Boolean) ? " · raw samples trimmed" : "");
      time.max = data.last - data.first;
      if (follow) time.value = time.max;
      selectView();
    } catch {
      if (generation === requested) status.textContent = "Live graph disconnected. Retrying…";
    } finally {
      pending = false;
    }
  }

  function plotData(data, key) {
    if (data.cursor) {
      const empty = ["x", "y", "wheel", "pan", "timing"].includes(key) ? null : 0;
      return [0, 1].map(side => Array.from({ length: data.last - data.first + 1 },
        (_, i) => bins.get(data.first + i)?.[key]?.[side] ?? empty));
    }
    const count = Math.ceil(data.duration_us / binUs);
    const values = [Array(count).fill(null), Array(count).fill(null)];
    const bin = (stamp) => Math.max(0, Math.min(count - 1, Math.floor(stamp / binUs)));
    const record = (side, stamp, value, mode) => {
      if (stamp === null || value === null) return;
      const index = bin(stamp);
      const old = values[side][index];
      if (mode === "sum") values[side][index] = (old ?? 0) + value;
      else if (old === null || Math.abs(value) > Math.abs(old)) values[side][index] = value;
    };

    if (key === "timing") {
      for (const [read, submit, complete] of data.reports) {
        if (read !== null) record(0, submit, (submit - read) / 1000, "peak");
        record(1, submit, (complete - submit) / 1000, "peak");
      }
    } else if (key === "reports") {
      values.forEach((line) => line.fill(0));
      for (const [read, , complete] of data.reports) {
        record(0, read, 1, "sum");
        record(1, complete, 1, "sum");
      }
    } else if (key.startsWith("button:") || key.startsWith("vendor:")) {
      const [kind, name] = key.split(":");
      const mask = (kind === "vendor" ? data.vendor_buttons : data.buttons)[name];
      const previous = [false, false];
      values.forEach((line) => line.fill(0));
      const button = (side, stamp, buttons) => {
        if (buttons === null) return;
        const held = Boolean(buttons & mask);
        if (held && !previous[side]) record(side, stamp, 1, "sum");
        previous[side] = held;
      };
      if (kind === "vendor") {
        for (const [stamp, raw, sent] of data.vendor) {
          button(0, stamp, raw);
          button(1, stamp, sent);
        }
      } else {
        for (const [read, , complete, raw, sent] of data.reports) {
          button(0, read, raw?.[4] ?? null);
          button(1, complete, sent?.[4] ?? null);
        }
      }
    } else {
      const axis = data.input_columns.indexOf(key);
      const mode = key === "x" || key === "y" ? "peak" : "sum";
      for (const [read, , complete, raw, sent] of data.reports) {
        record(0, read, raw?.[axis] ?? null, mode);
        record(1, complete, sent?.[axis] ?? null, mode);
      }
    }
    return values;
  }

  function draw() {
    if (chart.hidden || !series) return;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (width < 100 || height < 100) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    const context = canvas.getContext("2d");
    if (!context) return;
    context.scale(ratio, ratio);
    context.font = "12px system-ui";
    const samples = series.flat().filter((value) => value !== null);
    const low = Math.min(0, ...samples);
    const high = Math.max(0, ...samples) || (low === 0 ? 1 : 0);
    const labels = [high, (high + low) / 2, low];
    const left = Math.max(...labels.map((value) => context.measureText(format(value)).width)) + 14;
    const right = width - 17;
    const top = 17;
    const bottom = height - 28;
    const x = (index) => left + (right - left) * index / series[0].length;
    const y = (value) => top + (bottom - top) * (high - value) / (high - low);
    context.fillStyle = "#aab7c9";
    context.strokeStyle = "#303a49";
    for (const label of labels) {
      context.fillText(format(label), 5, y(label) + 4);
      context.beginPath();
      context.moveTo(left, y(label));
      context.lineTo(right, y(label));
      context.stroke();
    }
    for (let tick = 0; tick <= 5; tick++) {
      const index = tick * series[0].length / 5;
      const seconds = (tick * capture.duration_us / 5_000_000).toFixed(1).replace(/\.0$/, "");
      context.fillText(`${seconds}s`, x(index) - (tick === 5 ? 20 : 9), height - 9);
    }
    const selected = Number(time.value);
    context.fillStyle = "#273444";
    context.fillRect(x(selected), top, Math.max(2, x(selected + 1) - x(selected)), bottom - top);
    series.forEach((line, side) => {
      context.fillStyle = colors[side];
      context.strokeStyle = colors[side];
      context.lineWidth = side === 0 ? 2.5 : 1.25;
      context.beginPath();
      let connected = false;
      line.forEach((value, index) => {
        if (value === null) {
          connected = false;
          return;
        }
        const px = x(index + 0.5);
        if (connected) context.lineTo(px, y(value));
        else {
          context.moveTo(px, y(value));
          context.fillRect(px - 1.5 + side, y(value) - 1, 2, 2);
        }
        connected = true;
      });
      context.stroke();
    });
    const sample = names.map((name, side) => {
      const value = series[side][selected];
      return `${name} ${value === null ? "no sample" : format(value)}`;
    });
    const seconds = (index) => (Math.min(index * binUs, capture.duration_us) / 1_000_000).toFixed(2);
    element("values").textContent = `${seconds(selected)}–${seconds(selected + 1)} s · ${sample.join(" · ")}`;
  }

  function selectView() {
    const key = select.value;
    series = plotData(capture, key);
    names = key === "timing" ? ["Receiver read to submit", "Desktop write"]
      : key.startsWith("vendor:") ? ["Receiver", "Forwarded HID++"] : ["Receiver", "Desktop USB"];
    const units = views[key]?.[1] ?? "Button presses";
    time.max = series[0].length - 1;
    const legend = names.map((name) => Object.assign(document.createElement("span"), { textContent: name }));
    legend.push(Object.assign(document.createElement("small"), { textContent: `${units} per ${binUs / 1000} ms` }));
    element("legend").replaceChildren(...legend);
    draw();
  }

  load.addEventListener("click", async () => {
    const requested = captureId;
    load.disabled = true;
    status.textContent = "Loading capture…";
    try {
      const response = await fetch("/api/motion-timeline", { signal: AbortSignal.timeout(25000) });
      if (!response.ok) throw new Error("Capture unavailable");
      const data = await response.json();
      if (requested !== captureId) return;
      if (data?.id !== requested) throw new Error("Capture changed");
      capture = data;
      binUs = Math.max(50_000, Math.ceil(data.duration_us / 20_000_000) * 50_000);
      populate(Object.keys(data.buttons), Object.keys(data.vendor_buttons));
      time.value = "0";
      chart.hidden = false;
      load.hidden = true;
      status.textContent = data.trimmed || data.vendor_trimmed
        ? `Older samples trimmed · mouse ${data.trimmed} · Logitech ${data.vendor_trimmed}` : "";
      selectView();
    } catch {
      if (requested !== captureId) return;
      load.hidden = load.disabled = false;
      chart.hidden = true;
      status.textContent = "Could not load graphs. Try again.";
    }
  });

  select.addEventListener("change", selectView);
  time.addEventListener("input", draw);
  new ResizeObserver(draw).observe(canvas);
  element("download").addEventListener("click", () => {
    if (!capture) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(capture)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "hwac-mouse-capture.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  return { setCapture };
})();
