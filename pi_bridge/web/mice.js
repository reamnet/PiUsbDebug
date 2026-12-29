"use strict";

const models = document.getElementById("models");
const feedback = document.getElementById("profile-feedback");
const modelChoice = document.getElementById("mouse-profile");
const trigger = document.getElementById("learned-trigger");
const learned = document.getElementById("learned-button");
const useLearned = document.getElementById("use-learned");
const rows = [...document.querySelectorAll("[data-control]")];
let lastInput = "";
let polling = false;

async function refresh() {
  if (polling || document.hidden) return;
  polling = true;
  try {
    const response = await fetch("/api/mouse-input", { signal: AbortSignal.timeout(2000) });
    if (!response.ok) return;
    const status = await response.json();
    const token = response.headers.get("X-HWAC-CSRF");
    if (token && document.querySelector('[name="csrf"]')?.value !== token) {
      document.querySelectorAll('[name="csrf"]').forEach(input => { input.value = token; });
    }
    const warning = document.getElementById("access-warning");
    if (warning) warning.hidden = response.headers.get("X-HWAC-Login") !== "disabled";
    const reconnected = models.dataset.switching === "1" && status.running === models.dataset.active && !status.switching;
    if (reconnected || (models.dataset.editable === "0" && status.editable)) {
      window.location.replace("/mice");
      return;
    }
    if (models.dataset.switching === "0") document.getElementById("mouse-status").textContent = status.status;
    if (learned && status.control !== lastInput) {
      lastInput = status.control;
      learned.textContent = lastInput || "Waiting for input";
      useLearned.disabled = !rows.some((row) => row.dataset.control === lastInput);
      for (const row of rows) row.classList.toggle("learned-row", row.dataset.control === lastInput);
    }
  } catch {
    document.getElementById("mouse-status").textContent = "Waiting for the bridge to reconnect";
  } finally {
    polling = false;
  }
}

useLearned?.addEventListener("click", () => {
  trigger.value = lastInput;
  trigger.focus();
});

document.getElementById("export-mouse").addEventListener("click", async () => {
  try {
    const response = await fetch("/api/mouse-profiles", { signal: AbortSignal.timeout(2000) });
    if (!response.ok) throw new Error();
    const profiles = await response.json();
    const profile = profiles[modelChoice.value];
    if (!profile) {
      feedback.textContent = "Choose a custom model to export. G502 X settings use the backup on its dashboard.";
      return;
    }
    const url = URL.createObjectURL(new Blob([JSON.stringify(profile, null, 2) + "\n"], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `${profile.name.replace(/[^a-z0-9_-]+/gi, "-") || "hwac-mouse"}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch {
    feedback.textContent = "The Pi could not export this profile. Try again when the bridge is connected.";
  }
});

document.getElementById("mouse-file").addEventListener("change", async (event) => {
  const [file] = event.target.files;
  if (!file) return;
  if (file.size > 16000) {
    feedback.textContent = "Choose a mouse profile smaller than 16 KB.";
    return;
  }
  try {
    const form = document.getElementById("import-mouse");
    form.elements.mouse_backup.value = await file.text();
    form.requestSubmit();
  } catch {
    feedback.textContent = "Could not read the selected profile.";
  }
});

refresh();
setInterval(refresh, 1000);
