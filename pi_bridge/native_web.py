"""HTML dashboard for the native mouse bridge."""

from html import escape

from .motion_debug import CAPTURE_LENGTHS, MAX_DELAY_SECONDS, effective_settings
from .native_repeat import CLICK_MODES, PULL_PAUSE_INPUT, TRIGGERS, wheel_choices


def status_payload(state):
    timing = getattr(state, "native_timing", None)
    timings = [timing.describe(label, tuple(samples)) for label, samples in (
        ("Receiver report interval", timing.intervals),
        ("Receiver read to desktop submit", timing.submit_delays),
        ("Desktop write duration", timing.gadget_delays),
    )] if timing else []
    received, written = getattr(state, "report_counts", (0, 0))
    debug = getattr(state, "motion_debug", None)
    motion = debug.status() if debug is not None else {"remaining": 0, "result": None}
    runtime = effective_settings(state)
    return {"pull_down": runtime.pull_down, "armed": runtime.armed, "connection": state.status, "control": state.last_control or "Waiting for input",
            "pressed": state.last_pressed, "received": received, "written": written,
            "queue_waits": state.queue_waits, "timings": timings, "inputs": tuple(state.input_history), "motion": motion,
            "desktop_usb": getattr(state, "desktop_usb", None)}


def options(values, selected):
    return "".join(f'<option value="{escape(value)}"{" selected" if value == selected else ""}>'
                   f'{escape(label)}</option>' for value, label in values)


def render_page(state, layout, csrf, notice, *, mouse_menu=False, release_panel="", password_link=False):
    s = effective_settings(state)
    current = status_payload(state)
    buttons = tuple(layout.buttons)
    controls = (*buttons, *TRIGGERS)
    directions = wheel_choices(layout)

    def select(field, label, values):
        return (f'<label>{label}<select id="{field}" name="{field}">'
                f'{options(values, getattr(s, field))}</select></label>')

    def toggle(field, label):
        checked = " checked" if getattr(s, field) else ""
        return f'<label class="toggle"><input type="checkbox" name="{field}" value="1"{checked}>{label}</label>'

    def number(field, label, minimum, maximum, step="1"):
        return (f'<label>{label}<input type="number" name="{field}" value="{getattr(s, field)}" '
                f'min="{minimum}" max="{maximum}" step="{step}" required></label>')

    def remaps(prefix, sources, targets, mapping, taps=False):
        choices = (("", "Pass through"), *((name, f"Hold {name}" if taps else name) for name in targets),
                   *((f"Click {name}", f"Click {name}") for name in targets if taps), ("Ignore", "Ignore"))
        return "".join(f'<label class="map-row"><span>{name}</span><select name="{prefix}_{name}">'
                       f'{options(choices, mapping.get(name, ""))}</select></label>' for name in sources)

    names = sorted({s.profile, *s.profiles}, key=str.casefold)
    preset_names = sorted(s.motion_presets, key=str.casefold)
    notice_html = f'<p class="notice" role="status">{escape(notice)}</p>' if notice else ""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
  <title>HWAC Mouse Bridge</title>
  <link rel="stylesheet" href="/assets/native.css">
  <script src="/assets/motion_graphs.js" defer></script>
  <script src="/assets/native.js" defer></script>
</head>
<body>
<aside class="rail">
  <a class="brand" href="#overview"><span class="mark" aria-hidden="true"></span><strong>HWAC</strong></a>
  <nav aria-label="Dashboard">
    {'<a href="/mice">Mouse models</a>' if mouse_menu else ''}
    <a href="#bindings">Bindings</a><a href="#remap">Remapping</a><a href="#motion">Movement</a>
    <a href="#profiles">Profiles</a><a href="#diagnostics">Diagnostics</a>
    {'<a href="/account">Password &amp; access</a>' if password_link else ''}
  </nav>
  <p class="hardware">Raspberry Pi · C547</p>
</aside>
<main id="overview">
  <header class="intro">
    <div><h1>Mouse bridge</h1><p><span class="status-light" aria-hidden="true"></span>
         <span id="connection">{escape(current['connection'])}</span></p></div>
    <div class="toolbar">
      <button class="primary" type="submit" form="settings">Apply &amp; save</button>
      <button class="warning" type="submit" form="settings" name="operation" value="pause" formnovalidate>Pause automation</button>
    </div>
  </header>
  {notice_html}
  {release_panel}
  <form id="settings" method="post" action="/">
    <input type="hidden" name="csrf" value="{csrf}">
    <section class="panel" id="bindings">
      <div class="panel-head"><div><h2>Bindings</h2><p>Choose what happens when you press a mouse button.</p></div>
        {toggle("armed", "Automation enabled")}</div>
      <div class="fields cols-3">
        {select("trigger", "Trigger button", tuple((name, name) for name in controls))}
        {select("output", "Output button", tuple((name, name) for name in buttons))}
        {select("mode", "Action", tuple(CLICK_MODES.items()))}
      </div>
      <div class="capture"><span>Last input</span><strong id="last-control">{escape(current['control'])}</strong>
        <button class="subtle" type="button" id="capture" disabled>Use last press</button></div>
      <div class="fields cols-4">
        {number("cps", "Clicks per second", 1, 50, "any")}
        {number("variation", "Rate variation (%)", 0, 50, "any")}
        {number("hold_min", "Minimum hold (ms)", 1, 1000)}
        {number("hold_max", "Maximum hold (ms)", 1, 1000)}
      </div>
      <div class="checks">{toggle("enabled", "Enable binding")}{toggle("suppress", "Suppress trigger input")}
        {toggle("wiggle", "Wiggle before timed clicks")}</div>
      <details><summary>Mouse sequence</summary>
        <label for="sequence">Button, hold time, and gap in milliseconds</label>
        <textarea id="sequence" name="sequence" rows="4" maxlength="2048" placeholder="Left 35 40&#10;Right 45 70">{escape(s.sequence)}</textarea>
        <p>Enter one step per line. Repeat mode loops while held. Once per press plays the sequence once.</p>
      </details>
    </section>
    <section class="panel" id="remap">
      <div class="panel-head"><div><h2>Remapping</h2><p>Reroute buttons and scroll directions.</p></div></div>
      <div class="mapping-grid"><div><h3>Buttons</h3>{remaps("button", controls, buttons, s.button_map, taps=True)}</div>
        <div><h3>Scroll wheel</h3>{remaps("wheel", directions, directions, s.wheel_map)}</div></div>
    </section>
    <section class="panel" id="motion">
      <div class="panel-head"><div><h2>Pull-down</h2><p>Hold the physical left and right buttons together to move downward.</p></div>
        {toggle("pull_down", "Enabled")}</div>
      <div class="checks">{toggle("pull_with_repeat", "Also activate with the repeat-click trigger")}</div>
      <div class="fields cols-3">
        {number("pull_speed", "Speed (HID counts/s)", 1, 1000)}
        {number("pull_variation", "Speed variation (%)", 0, 50, "any")}
        {number("pull_angle", "Angle variation (°)", 0, 15, "any")}
      </div>
      <div class="fields cols-3">
        {select("pull_pause_button", "Hold to pause pull-down", (("", "None"), *((name, name) for name in controls)))}
        {select("pull_pause_input", "Pause button input", PULL_PAUSE_INPUT.items())}
      </div>
      <p>Pass through and Block take priority over remapping and trigger suppression while pull-down is enabled.</p>
      <div class="fields cols-3">
        {select("pull_toggle_button", "Multi-press toggle", (("", "Off"), *((name, name) for name in controls)))}
        {number("pull_toggle_count", "Press count", 2, 8)}
        {number("pull_toggle_ms", "Total window (ms)", 100, 5000)}
      </div>
      <p id="pull-status" role="status"></p>
      <p>Press and release the selected button repeatedly within the window. Normal mappings still run.
        The toggle lasts until settings are applied or the bridge restarts. Release active triggers before starting movement.</p>
      <details><summary>Pull-down presets</summary>
        <div class="profile-row"><label>Saved presets<select name="motion_selected">
          {options(zip(preset_names, preset_names), "")}</select></label>
          <button name="operation" value="load_motion" formnovalidate>Load</button>
          <button name="operation" value="delete_motion" formnovalidate>Delete</button></div>
        <div class="profile-row"><label>Preset name<input type="text" name="motion_name" maxlength="40"></label>
          <button name="operation" value="save_motion">Save preset</button></div>
      </details>
    </section>
    <section class="panel" id="profiles">
      <div class="panel-head"><div><h2>Profiles</h2><p>Active profile <strong>{escape(s.profile)}</strong></p></div></div>
      <div class="profile-row">
        <label>Saved profiles<select name="selected_profile">{options(zip(names, names), s.profile)}</select></label>
        <button name="operation" value="load" formnovalidate>Load</button>
        <button name="operation" value="delete" formnovalidate>Delete</button>
      </div>
      <div class="profile-row">
        <label>Profile name<input type="text" name="profile_name" maxlength="40" value="{escape(s.profile)}"></label>
        <button name="operation" value="save">Save profile</button>
      </div>
      <div class="checks"><a class="button" href="/api/settings" download="hwac-settings.json">Export JSON</a>
        <label class="button import">Import JSON <input id="backup-file" type="file" accept=".json,application/json"></label>
      </div>
      <p id="import-status" role="status"></p>
    </section>
  </form>
  <form method="post" action="/" id="backup-form" hidden>
    <input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="operation" value="import">
    <textarea name="backup"></textarea>
  </form>
  <section class="panel" id="diagnostics">
    <div class="panel-head"><div><h2>Diagnostics</h2><p>Live USB report counts and a desktop click test.</p></div></div>
    <dl class="metrics">
      <div><dt>Receiver reports</dt><dd id="received">{current['received']}</dd></div>
      <div><dt>Desktop writes</dt><dd id="written">{current['written']}</dd></div>
      <div><dt>Queue waits</dt><dd id="queue-waits">{current['queue_waits']}</dd></div>
    </dl>
    <p id="desktop-usb"></p>
    <ul class="timings" id="timings"></ul>
    <details id="motion-trace"><summary>Motion trace and input graphs</summary>
      <form id="motion-form" action="/diagnostics/motion" method="post" class="profile-row">
        <input type="hidden" name="csrf" value="{csrf}">
        <label>Capture window<select name="capture_seconds">
          {options(((str(seconds), f'{seconds} seconds') for seconds in CAPTURE_LENGTHS), str(CAPTURE_LENGTHS[0]))}
        </select></label>
        <label>Start delay (seconds)<input type="number" name="capture_delay" min="0" max="{MAX_DELAY_SECONDS}" value="0" required></label>
        <button id="motion-start" type="submit" name="capture_action" value="timed">Start capture</button>
        <button id="motion-rolling" type="submit" name="capture_action" value="rolling">Start rolling</button>
        <button id="motion-stop" type="submit" name="capture_action" value="stop" formnovalidate hidden>Stop</button>
      </form>
      <p>Timed capture ends automatically. Live graphs update while this panel is visible. Stop rolling to inspect and download the latest window.</p>
      <p id="motion-progress" role="status"></p><ul id="motion-lines" class="timings"></ul>
      <div id="motion-graph-tools" hidden>
        <button type="button" id="motion-graph-load">Show graphs</button>
        <p id="motion-graph-status" role="status"></p>
      </div>
      <div id="motion-graph" hidden>
        <div class="profile-row">
          <div class="graph-view"><label for="motion-graph-view">Graph</label><select id="motion-graph-view"></select></div>
          <button type="button" id="motion-graph-download">Download capture (JSON)</button>
        </div>
        <canvas id="motion-graph-plot" aria-label="Mouse capture time series" role="img"></canvas>
        <div class="graph-legend" id="motion-graph-legend"></div>
        <label>Inspect time<input type="range" id="motion-graph-time" min="0" value="0"></label>
        <output id="motion-graph-values" for="motion-graph-time"></output>
      </div>
      <div class="mouse-table" id="motion-peaks" hidden><table>
        <caption>Largest movement reports in HID counts</caption>
        <thead><tr><th>Desktop submit (s)</th><th>Receiver X/Y</th><th>Desktop X/Y</th><th>Queue time (ms)</th></tr></thead>
        <tbody id="motion-rows"></tbody>
      </table></div>
      <ul id="motion-controls" class="timings" aria-label="Logitech button events"></ul>
    </details>
    <details id="mouse-lifetime"><summary>Lifetime mouse totals</summary>
      <p>Save receiver reports, desktop writes, and queue waits across reboots. The daily graph keeps the latest 30 days with activity.</p>
      <form id="mouse-lifetime-form" action="/diagnostics/history" method="post" class="checks">
        <input type="hidden" name="csrf" value="{csrf}">
        <button id="mouse-lifetime-toggle" name="history_action" value="enable" disabled>Enable lifetime logging</button>
        <button type="button" id="mouse-lifetime-download" disabled>Download lifetime totals (JSON)</button>
      </form>
      <p id="mouse-lifetime-status" role="status"></p>
      <dl class="metrics">
        <div><dt>Total receiver reports</dt><dd id="history-received">—</dd></div>
        <div><dt>Total desktop writes</dt><dd id="history-written">—</dd></div>
        <div><dt>Total queue waits</dt><dd id="history-waits">—</dd></div>
      </dl>
      <div class="mouse-table" id="mouse-lifetime-days" hidden><table>
        <caption>Daily mouse traffic · UTC</caption>
        <thead><tr><th>Date</th><th>Receiver reports</th><th>Desktop writes</th><th>Queue waits</th></tr></thead>
        <tbody id="mouse-lifetime-rows"></tbody>
      </table></div>
    </details>
    <details><summary>Recent input</summary><ol id="input-history" class="timings"></ol></details>
    <p class="checks"><button type="button" id="diagnostic-report" disabled>Download diagnostics</button></p>
    <div class="test-row"><h3>CPS test</h3>
      <label>Button<select id="test-button"><option value="0">Left</option><option value="2">Right</option><option value="1">Middle</option></select></label>
      <label>Duration<select id="test-duration"><option>5</option><option selected>10</option><option>15</option></select></label>
      <button id="test-start" type="button">Start test</button>
    </div>
    <div tabindex="0" class="test-pad" id="test-pad">Click here to measure desktop delivery</div>
    <p id="test-result" role="status">Clicks 0 · Average 0 CPS · Peak 0 CPS</p>
  </section>
</main>
</body>
</html>"""
