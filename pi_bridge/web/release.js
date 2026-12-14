"use strict";

(() => {
  const form = document.getElementById("update-form");
  const button = document.getElementById("install-release");
  const message = document.getElementById("release-message");
  const result = document.getElementById("release-result");
  const notes = document.getElementById("release-notes");
  let polling = false;
  let submitting = false;
  let awaitingRestart = false;
  let installedVersion = "";

  async function refresh() {
    if (polling || document.hidden) return;
    polling = true;
    try {
      const response = await fetch("/api/update", { signal: AbortSignal.timeout(2500) });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (awaitingRestart && installedVersion && data.installed && installedVersion !== data.installed) {
        window.location.replace(window.location.pathname);
        return;
      }
      installedVersion = data.installed;
      const installed = data.installed ? `Installed ${data.installed}. ` : "";
      const detail = data.error || (data.checking ? "Checking GitHub…"
        : data.available ? `${data.latest} is available.` : data.latest ? "Up to date." : "Waiting for a stable release.");
      message.textContent = installed + detail;
      result.textContent = data.result || (data.available && !data.can_update ? "Run the Pi installer to update this setup." : "");
      notes.hidden = !data.notes;
      if (data.notes) notes.href = data.notes;
      button.hidden = !(data.can_update || data.installing);
      button.disabled = submitting || data.installing;
      button.textContent = data.installing ? "Updating…" : `Install ${data.latest}`;
      awaitingRestart = data.installing;
    } catch {
      message.textContent = awaitingRestart ? "Waiting for the bridge to restart…" : "Waiting for the Pi connection…";
    } finally {
      polling = false;
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submitting || button.disabled) return;
    submitting = true;
    button.disabled = true;
    result.textContent = "Preparing the release. The mouse may disconnect briefly when the bridge restarts.";
    awaitingRestart = true;
    try {
      const response = await fetch(form.action, { method: "POST", body: new URLSearchParams(new FormData(form)),
        signal: AbortSignal.timeout(5000) });
      if (!response.ok) result.textContent = "The Pi did not accept the update. Refresh if this page was open during a restart.";
    } catch {
      message.textContent = "Waiting for the bridge to reconnect…";
    } finally {
      submitting = false;
      refresh();
    }
  });

  refresh();
  setInterval(refresh, 3000);
})();
