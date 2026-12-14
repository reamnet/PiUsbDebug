"use strict";

(() => {
  const form = document.getElementById("update-form");
  const install = document.getElementById("install-release");
  const check = document.getElementById("check-release");
  const message = document.getElementById("release-message");
  const checked = document.getElementById("release-checked");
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
      if (response.status === 404) {
        clearInterval(refreshTimer);
        message.textContent = "Software updates are available in the boot service dashboard. Refresh after the service restarts.";
        install.disabled = check.disabled = true;
        return;
      }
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
      checked.textContent = data.checked_at ? `Last checked ${new Date(data.checked_at * 1000).toLocaleString()}` : "";
      result.textContent = data.result || (data.available && !data.can_update ? "Run the Pi installer to update this setup." : "");
      notes.hidden = !data.notes;
      if (data.notes) notes.href = data.notes;
      install.hidden = !(data.can_update || data.installing);
      install.disabled = submitting || data.installing || data.checking;
      install.textContent = data.installing ? "Updating…" : `Install ${data.latest}`;
      check.disabled = submitting || data.installing || data.checking || !data.installed;
      check.textContent = data.checking ? "Checking…" : "Check for updates";
      awaitingRestart = data.installing;
    } catch {
      message.textContent = awaitingRestart ? "Waiting for the bridge to restart…" : "Waiting for the Pi connection…";
    } finally {
      polling = false;
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const action = event.submitter?.value || "check";
    const control = action === "install" ? install : check;
    if (submitting || control.disabled) return;
    submitting = true;
    install.disabled = check.disabled = true;
    if (action === "install") {
      result.textContent = "Preparing the release. The mouse may disconnect briefly when the bridge restarts.";
      awaitingRestart = true;
    } else {
      check.textContent = "Checking…";
      message.textContent = "Checking GitHub…";
    }
    const body = new URLSearchParams(new FormData(form));
    body.set("update_action", action);
    try {
      const response = await fetch(form.action, { method: "POST", body,
        signal: AbortSignal.timeout(5000) });
      if (!response.ok) result.textContent = "The Pi did not accept the request. Refresh the dashboard and try again.";
    } catch {
      message.textContent = action === "install" ? "Waiting for the bridge to reconnect…" : "Waiting for the Pi connection…";
    } finally {
      submitting = false;
      refresh();
    }
  });

  const refreshTimer = setInterval(refresh, 3000);
  refresh();
})();
