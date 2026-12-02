// FlockFence web UI (no build step). Leaflet map + REST + WebSocket.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const S = { devices: [], fences: [], status: null, selected: null, token: localStorage.getItem("ff_token") || "" };
const IMPORTANT = new Set(["ESCAPED", "PULSE", "RETURNED", "LOW_BATTERY", "GNSS_LOST", "STIM_INHIBITED"]);

// ------------------------------------------------------------------ in-page dialogs and toasts
// (native alert/confirm/prompt are blocked in some embedded browsers and look alarming)
function toast(msg, kind = "") {
  const t = document.createElement("div");
  t.className = "toast " + kind;
  t.textContent = msg;
  $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), kind === "err" ? 7000 : 3500);
}

function modal(msg, { input = null, okText = "OK", cancel = true, danger = false } = {}) {
  return new Promise(resolve => {
    const m = $("#modal"), inp = $("#modal-input"), ok = $("#modal-ok"), no = $("#modal-cancel");
    $("#modal-msg").textContent = msg;
    inp.classList.toggle("hidden", input === null);
    inp.value = input ?? "";
    ok.textContent = okText;
    ok.classList.toggle("danger", danger);
    no.classList.toggle("hidden", !cancel);
    m.classList.remove("hidden");
    (input !== null ? inp : ok).focus();
    const done = v => { m.classList.add("hidden"); ok.onclick = no.onclick = inp.onkeydown = m.onkeydown = null; resolve(v); };
    ok.onclick = () => done(input !== null ? inp.value : true);
    no.onclick = () => done(input !== null ? null : false);
    m.onkeydown = e => { if (e.key === "Escape") no.onclick(); if (e.key === "Enter") ok.onclick(); };
  });
}
const uiConfirm = (msg, opts = {}) => modal(msg, { okText: opts.okText || "OK", danger: !!opts.danger });
const uiPrompt = (msg, def = "") => modal(msg, { input: def });

window.addEventListener("unhandledrejection", e => {
  const msg = (e.reason && e.reason.message) || String(e.reason);
  if (msg !== "auth") toast(msg, "err");
  e.preventDefault();
});

// token from a login link (#token=...), then removed from the address bar
if (location.hash.startsWith("#token=")) {
  S.token = decodeURIComponent(location.hash.slice(7));
  localStorage.setItem("ff_token", S.token);
  history.replaceState(null, "", location.pathname);
}

function showAuthBar(show) { $("#authbar").classList.toggle("hidden", !show); }

// ------------------------------------------------------------------ API
async function api(path, opts = {}) {
  const headers = { "Content-Type": "application/json" };
  if (S.token) headers.Authorization = "Bearer " + S.token;
  const r = await fetch(path, { ...opts, headers, body: opts.body ? JSON.stringify(opts.body) : undefined });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch (_) {}
    if (r.status === 401) {
      showAuthBar(true);
      toast("Read-only: enter the admin token in the bar at the top to make changes.", "err");
      $("#authbar-token").focus();
      throw new Error("auth");
    }
    throw new Error(msg);
  }
  return r.json();
}

// ------------------------------------------------------------------ map
const map = L.map("map", { zoomControl: true }).setView([55.62, 11.85], 15);
const osm = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap" });
const sat = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
  { maxZoom: 19, attribution: "Imagery © Esri" }).addTo(map);
L.control.layers({ Satellite: sat, Map: osm }).addTo(map);
// Keep Leaflet's idea of the map size in sync when banners/bars above it appear or disappear
// (a stale size made clicks land in the wrong place and left grey areas).
new ResizeObserver(() => map.invalidateSize()).observe(map.getContainer());
const fenceLayer = L.layerGroup().addTo(map);
const sheepLayer = L.layerGroup().addTo(map);
const trackLayer = L.layerGroup().addTo(map);
let fittedOnce = false;

function stateName(s) { return (S.status && S.status.state_names[s]) || "?"; }
function ago(ts) {
  if (!ts) return "never";
  const s = Date.now() / 1000 - ts;
  if (s < 90) return Math.round(s) + " s";
  if (s < 5400) return Math.round(s / 60) + " min";
  if (s < 172800) return Math.round(s / 3600) + " h";
  return Math.round(s / 86400) + " d";
}
function battPct(mv) { return Math.max(0, Math.min(100, Math.round((mv - 3300) / 9))); }

function drawFences() {
  fenceLayer.clearLayers();
  for (const f of S.fences) {
    const poly = L.polygon(f.vertices, { color: "#ffd23f", weight: 3, fillOpacity: 0.06 })
      .bindTooltip(`${f.name} (v${f.version})`, { sticky: true });
    poly.addTo(fenceLayer);
  }
  if (!fittedOnce && S.fences.length) {
    map.invalidateSize();  // the container may have had no size when Leaflet started
    map.fitBounds(L.featureGroup(fenceLayer.getLayers()).getBounds().pad(0.3));
    fittedOnce = true;
  }
}

function drawSheep() {
  sheepLayer.clearLayers();
  for (const d of S.devices) {
    const st = d.status;
    if (!st || (!st.lat && !st.lon)) continue;
    const name = stateName(st.state);
    const color = { SAFE: "#2f8f4e", NEAR: "#7a9a3a", WARNING: "#d88a1a", ESCAPED: "#b33a2a" }[name] || "#777";
    L.circle([st.lat, st.lon], { radius: Math.max(st.hacc_m, 1), color, weight: 1, fillOpacity: 0.15 }).addTo(sheepLayer);
    const stale = !d.online;
    L.marker([st.lat, st.lon], {
      icon: L.divIcon({ className: stale ? "stale" : "", html: `<div class="sheep-icon">🐑</div><div class="sheep-label" style="border:1px solid ${color}">${d.virtual ? "🧪 " : ""}${d.name}${stale ? " · " + ago(d.last_seen) : ""}</div>`, iconSize: [40, 40], iconAnchor: [12, 14] }),
      title: `${d.name}: ${name}, last report ${ago(d.last_seen)} ago`,
    }).on("click", e => {
      // while drawing a fence, a click on a sheep adds a corner instead of selecting it
      if (ED.mode === "draw") { ED.verts.push([e.latlng.lat, e.latlng.lng]); redrawEditor(); }
      else selectDevice(d.id);
    }).addTo(sheepLayer);
  }
}

// ------------------------------------------------------------------ flock tab
// Rows and the detail panel are updated in place: live updates arrive every few seconds and a
// full re-render used to swallow clicks and wipe a half-edited settings form.
const ROWS = new Map();
function renderDevices() {
  const tb = $("#devices tbody");
  let escaped = 0, online = 0, i = 0;
  const seen = new Set();
  for (const d of S.devices) {
    seen.add(d.id);
    const st = d.status || {};
    const name = st.state !== undefined ? stateName(st.state) : "–";
    if (name === "ESCAPED") escaped++;
    if (d.online) online++;
    const pend = d.pending.config || d.pending.fence || d.pending.commands ? " ⏳" : "";
    let tr = ROWS.get(d.id);
    if (!tr) {
      tr = document.createElement("tr");
      tr.onclick = () => selectDevice(d.id);
      ROWS.set(d.id, tr);
    }
    tr.className = (S.selected === d.id ? "sel " : "") + (d.online ? "" : "offline");
    const html = `<td>${d.name}<small> #${d.id}</small>${d.virtual ? '<span class="virtual-badge" title="simulated by the Lab">🧪 virtual</span>' : ""}${pend}</td>
      <td><span class="st st-${name}">${name}</span>${st.flag_names && !st.flag_names.includes("fix") ? ' <small title="no GPS fix in the last report">📡✗</small>' : ""}</td>
      <td>${st.dist_m != null ? st.dist_m.toFixed(0) + " m" : "–"}</td>
      <td>${st.batt_mv ? battPct(st.batt_mv) + "%" : "–"}</td>
      <td>${d.last_rssi != null ? Math.round(d.last_rssi) + " dBm" : "–"}</td>
      <td class="${d.online ? "" : "warn"}">${ago(d.last_seen)}</td>`;
    if (tr._html !== html) { tr.innerHTML = html; tr._html = html; }
    if (tb.children[i] !== tr) tb.insertBefore(tr, tb.children[i] || null);
    i++;
  }
  for (const [id, tr] of ROWS) if (!seen.has(id)) { tr.remove(); ROWS.delete(id); }
  $("#flock-summary").textContent = `${online}/${S.devices.length} online${escaped ? ` · ${escaped} OUTSIDE` : ""}`;
  renderDetail();
}

async function selectDevice(id) {
  S.selected = id;
  switchTab("flock");
  renderDevices();
  trackLayer.clearLayers();
  const pts = await api(`/api/devices/${id}/track?hours=24`);
  if (pts.length) L.polyline(pts.map(p => [p.lat, p.lon]), { color: "#3fa7ff", weight: 2, opacity: 0.8 }).addTo(trackLayer);
}

const DETAIL = { id: null, sig: null };
function renderDetail(force = false) {
  const d = S.devices.find(x => x.id === S.selected);
  const el = $("#device-detail");
  if (!d) { el.classList.add("hidden"); DETAIL.id = null; return; }
  el.classList.remove("hidden");
  const st = d.status || {};
  const disarmed = (st.flag_names || []).includes("disarmed");
  const sig = JSON.stringify([d.id, d.name, d.fence_id, d.config, disarmed, S.fences.map(f => [f.id, f.name])]);
  const editing = el.contains(document.activeElement) || ($("details", el) || {}).open;
  if (force || DETAIL.id !== d.id || (sig !== DETAIL.sig && !editing)) {
    DETAIL.id = d.id;
    DETAIL.sig = sig;
    buildDetail(el, d, disarmed);
  }
  // live part: always fresh
  $(".dd-live", el).innerHTML = `
    <div class="hint">${(st.flag_names || []).join(" · ") || "no report yet"}</div>
    <div>Battery ${st.batt_mv || "–"} mV · ${st.temp_c ?? "–"} °C · ${st.sats ?? "–"} sats ±${st.hacc_m ?? "–"} m</div>
    <div>Today: ${st.warn_today ?? 0} warnings, ${st.pulse_today ?? 0} pulses · activity ${st.activity ?? "–"} s</div>
    <div>Last report ${ago(d.last_seen)} ago${d.online ? "" : ' · <b class="warn">no contact</b>'} ·
      collar has fence v${d.reported_fence_ver ?? "?"}, settings v${d.reported_cfg_ver ?? "?"}
      ${d.pending.fence ? " · ⏳ fence syncing" : ""}${d.pending.config ? " · ⏳ settings pending" : ""}${d.pending.commands ? ` · ⏳ ${d.pending.commands} command(s) queued` : ""}</div>`;
}

function buildDetail(el, d, disarmed) {
  const fenceOpts = S.fences.map(f => `<option value="${f.id}" ${f.id === d.fence_id ? "selected" : ""}>${f.name}</option>`).join("");
  el.innerHTML = `
    <h3>${d.name}${d.virtual ? ' <span class="virtual-badge">🧪 virtual (Lab)</span>' : ""} <small>#${d.id} · fw ${d.fw_version ? (d.fw_version >> 8) + "." + (d.fw_version & 255) : "?"}</small></h3>
    <div class="dd-live"></div>
    <div>Fence: <select id="dd-fence"><option value="">(none)</option>${fenceOpts}</select></div>
    <div class="row">
      <button data-cmd="LOCATE" data-arg="30">🔊 Locate (30 s)</button>
      <button data-cmd="TEST_TONE">Test tone</button>
      <button data-cmd="CLEAR_ESCAPE">Clear escape</button>
      <button data-cmd="${disarmed ? "REARM" : "DISARM"}" class="danger">${disarmed ? "Re-arm" : "Disarm stimulus"}</button>
    </div>
    <div class="row">Preset: <select id="dd-preset"><option value="">choose use case…</option>${Object.entries(S.presets || {}).map(([k, p]) => `<option value="${k}" title="${p.desc}">${p.title}</option>`).join("")}</select>
      <button id="dd-preset-one">Apply</button><button id="dd-preset-all">Apply to all</button></div>
    <details><summary>Collar settings</summary><div id="dd-config"></div></details>
    <div class="row"><button id="dd-rename">Rename</button><button id="dd-delete" class="danger">Remove</button></div>`;
  $$("button[data-cmd]", el).forEach(b => b.onclick = async () => {
    await api(`/api/devices/${d.id}/commands`, { method: "POST", body: { cmd: b.dataset.cmd, arg: +(b.dataset.arg || 0) } });
    b.textContent = b.textContent.replace(/ ✓ queued$/, "") + " ✓ queued";
    await refresh();
  });
  $("#dd-fence", el).onchange = async e => {
    const v = e.target.value;
    await api(`/api/devices/${d.id}`, { method: "PATCH", body: v ? { fence_id: +v } : { clear_fence: true } });
    e.target.blur();
    await refresh();
    renderDetail(true);
  };
  const applyPreset = async target => {
    const p = $("#dd-preset", el).value;
    if (!p) { toast("Choose a preset first."); return; }
    await api(`/api/devices/${target}/preset`, { method: "POST", body: { preset: p } });
    await refresh();
    renderDetail(true);
  };
  $("#dd-preset-one", el).onclick = () => applyPreset(d.id);
  $("#dd-preset-all", el).onclick = async () => (await uiConfirm("Apply this preset to ALL collars?\n(A preset never enables the stimulus.)")) && applyPreset(0);
  $("#dd-rename", el).onclick = async () => {
    const n = await uiPrompt("New name", d.name);
    if (n) { await api(`/api/devices/${d.id}`, { method: "PATCH", body: { name: n } }); await refresh(); renderDetail(true); }
  };
  $("#dd-delete", el).onclick = async () => {
    if (await uiConfirm(`Remove ${d.name}? Its history is deleted too.`, { danger: true, okText: "Remove" })) { await api(`/api/devices/${d.id}`, { method: "DELETE" }); S.selected = null; refresh(); }
  };
  const form = $("#config-template").content.firstElementChild.cloneNode(true);
  for (const [k, v] of Object.entries(d.config)) {
    const inp = form.elements[k];
    if (!inp) continue;
    if (inp.type === "checkbox") inp.checked = !!v; else inp.value = v;
  }
  form.onsubmit = async e => {
    e.preventDefault();
    const body = {};
    for (const inp of form.elements) {
      if (!inp.name) continue;
      body[inp.name] = inp.type === "checkbox" ? inp.checked : +inp.value;
    }
    if (body.stim_enabled && !body.learning_mode &&
        !(await uiConfirm("Enable the electric stimulus for this collar?\n\nOnly do this after the training period, where it is legal, and after you have measured the pulse (docs/10, docs/11).", { danger: true, okText: "Enable stimulus" }))) return;
    await api(`/api/devices/${d.id}/config`, { method: "PUT", body });
    document.activeElement && document.activeElement.blur();
    await refresh();
    renderDetail(true);
  };
  $("#dd-config", el).appendChild(form);
}

$("#add-device").onsubmit = async e => {
  e.preventDefault();
  const f = e.target;
  await api("/api/devices", { method: "POST", body: { id: +f.id.value, name: f.name.value } });
  f.reset();
  refresh();
};

// ------------------------------------------------------------------ fences tab
function renderFences() {
  const el = $("#fence-list");
  el.innerHTML = "";
  for (const f of S.fences) {
    const div = document.createElement("div");
    div.className = "card";
    div.innerHTML = `<b>${f.name}</b> <small>v${f.version} · ${f.vertices.length} pts · ${(f.area_m2 / 10000).toFixed(2)} ha · ${f.perimeter_m} m · ${f.devices.length} collars</small>
      <div class="row"><button data-a="zoom">Zoom</button><button data-a="edit">Edit</button>
      <button data-a="assign">Assign to all</button><button data-a="export">GeoJSON</button>
      <button data-a="del" class="danger">Delete</button></div>`;
    div.querySelector('[data-a="zoom"]').onclick = () => map.fitBounds(L.polygon(f.vertices).getBounds().pad(0.2));
    div.querySelector('[data-a="edit"]').onclick = () => startEditor("draw", f);
    div.querySelector('[data-a="assign"]').onclick = async () => {
      const dry = await api(`/api/fences/${f.id}/assign`, { method: "POST", body: { dry_run: true } });
      let msg = `Send "${f.name}" to all ${dry.would_assign.length} collars?`;
      if (dry.outside.length)
        msg += `\n\n⚠ ${dry.outside.length} sheep are currently OUTSIDE this fence and will be treated as escaped ` +
               `(no cues, escape alarms):\n` + dry.outside.map(o => `  ${o.name}: ${-o.dist_m} m outside`).join("\n") +
               `\n\nMove the animals first, or move the fence in steps (docs/09).`;
      if (await uiConfirm(msg, { danger: dry.outside.length > 0, okText: "Assign" })) { await api(`/api/fences/${f.id}/assign`, { method: "POST", body: {} }); refresh(); }
    };
    div.querySelector('[data-a="export"]').onclick = async () => {
      // download without leaving the page
      const gj = await api(`/api/fences/${f.id}/geojson`);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([JSON.stringify(gj, null, 2)], { type: "application/geo+json" }));
      a.download = `${f.name}.geojson`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
      toast(`Exported ${f.name}.geojson`);
    };
    div.querySelector('[data-a="del"]').onclick = async () => {
      if (await uiConfirm(`Delete fence "${f.name}"? Collars using it will have no fence.`, { danger: true, okText: "Delete" })) { await api(`/api/fences/${f.id}`, { method: "DELETE" }); refresh(); }
    };
    el.appendChild(div);
  }
}

// Editor: draw by clicking (drag points to adjust) or walk with the phone's GPS.
const ED = { mode: null, verts: [], markers: [], poly: null, editing: null, watch: null, recent: [], lastTrace: null };

function startEditor(mode, fence = null) {
  stopEditor();
  ED.mode = mode;
  ED.editing = fence;
  ED.verts = fence ? fence.vertices.map(v => [...v]) : [];
  $("#editor").classList.remove("hidden");
  $("#walk-panel").classList.toggle("hidden", mode !== "walk");
  $("#ed-name").value = fence ? fence.name : "";
  $("#editor-help").textContent = mode === "walk"
    ? "Walk along the boundary. At each corner, stand still and press 'Add corner' (it averages 10 s of positions). Or tick auto-trace and walk the whole line."
    : "Click the map to add corners in order around the paddock. Drag points to adjust. Keep the line 3–5 m inside the physical hazard (road, ditch).";
  if (mode === "walk") startWalk();
  redrawEditor();
}

function stopEditor() {
  ED.markers.forEach(m => m.remove());
  if (ED.poly) ED.poly.remove();
  if (ED.watch !== null) navigator.geolocation.clearWatch(ED.watch);
  Object.assign(ED, { mode: null, verts: [], markers: [], poly: null, editing: null, watch: null, recent: [] });
  $("#editor").classList.add("hidden");
}

function redrawEditor() {
  ED.markers.forEach(m => m.remove());
  ED.markers = ED.verts.map((v, i) => L.marker(v, { draggable: true, title: `#${i}` })
    .on("drag", e => { ED.verts[i] = [e.latlng.lat, e.latlng.lng]; ED.poly.setLatLngs(ED.verts); })
    .on("dragend", () => validateEditor())
    .addTo(map));
  if (ED.poly) ED.poly.remove();
  ED.poly = L.polygon(ED.verts, { color: "#ff4fd8", weight: 2, dashArray: "6 4" }).addTo(map);
  $("#ed-count").textContent = ED.verts.length;
  validateEditor();
}

let validateTimer = null;
function validateEditor() {
  clearTimeout(validateTimer);
  validateTimer = setTimeout(async () => {
    if (ED.verts.length < 3) { $("#ed-area").textContent = "–"; $("#ed-perim").textContent = "–"; $("#ed-problems").textContent = ""; return; }
    const r = await api("/api/fences/validate", { method: "POST", body: { vertices: ED.verts } });
    $("#ed-area").textContent = r.area_m2 != null ? (r.area_m2 / 10000).toFixed(2) + " ha" : "–";
    $("#ed-perim").textContent = r.perimeter_m != null ? r.perimeter_m + " m" : "–";
    $("#ed-problems").textContent = r.problems.join("; ");
  }, 250);
}

map.on("click", e => {
  if (LAB.pick) { labPicked(e.latlng); return; }
  if (ED.mode !== "draw") return;
  ED.verts.push([e.latlng.lat, e.latlng.lng]);
  redrawEditor();
});

function startWalk() {
  if (!navigator.geolocation) { toast("This browser has no geolocation.", "err"); return; }
  if (!window.isSecureContext) toast("Phones only give GPS to HTTPS pages (or localhost). See docs/09.", "err");
  ED.watch = navigator.geolocation.watchPosition(p => {
    const c = p.coords;
    ED.recent.push({ t: Date.now(), lat: c.latitude, lon: c.longitude, acc: c.accuracy });
    ED.recent = ED.recent.filter(x => Date.now() - x.t < 10000);
    $("#walk-acc").textContent = `±${c.accuracy.toFixed(1)} m (${ED.recent.length} samples)`;
    if ($("#walk-trace").checked && c.accuracy < 8) {
      const here = L.latLng(c.latitude, c.longitude);
      if (!ED.lastTrace || here.distanceTo(ED.lastTrace) > 3) { ED.verts.push([c.latitude, c.longitude]); ED.lastTrace = here; redrawEditor(); }
    }
  }, err => { $("#walk-acc").textContent = "GPS error: " + err.message; }, { enableHighAccuracy: true, maximumAge: 0 });
}

$("#walk-corner").onclick = () => {
  const good = ED.recent.filter(x => x.acc < 15);
  if (!good.length) { toast("No good GPS samples yet: wait for the accuracy to improve.", "err"); return; }
  // accuracy-weighted mean
  let w = 0, la = 0, lo = 0;
  for (const s of good) { const k = 1 / (s.acc * s.acc); w += k; la += s.lat * k; lo += s.lon * k; }
  ED.verts.push([la / w, lo / w]);
  redrawEditor();
  map.panTo([la / w, lo / w]);
};
$("#draw-start").onclick = () => startEditor("draw");
$("#walk-start").onclick = () => startEditor("walk");
$("#ed-undo").onclick = () => { ED.verts.pop(); redrawEditor(); };
$("#ed-cancel").onclick = stopEditor;
$("#ed-simplify").onclick = async () => {
  const r = await api("/api/fences/simplify", { method: "POST", body: { vertices: ED.verts, tolerance_m: 1.5 } });
  ED.verts = r.vertices; redrawEditor();
};
$("#ed-save").onclick = async () => {
  const name = $("#ed-name").value.trim() || "Fence " + new Date().toLocaleDateString();
  if (ED.verts.length < 3) { toast("A fence needs at least 3 corners.", "err"); return; }
  if (ED.verts.length > 64) { toast("Max 64 corners: press Simplify first.", "err"); return; }
  if (ED.editing) await api(`/api/fences/${ED.editing.id}`, { method: "PUT", body: { name, vertices: ED.verts } });
  else await api("/api/fences", { method: "POST", body: { name, vertices: ED.verts } });
  toast(`Fence "${name}" saved. Use "Assign" to send it to collars.`);
  stopEditor();
  refresh();
};
$("#import-file").onchange = async e => {
  const file = e.target.files[0];
  if (!file) return;
  const text = await file.text();
  try { await api("/api/fences/import", { method: "POST", body: { name: file.name.replace(/\.\w+$/, ""), text } }); refresh(); }
  catch (err) { if (err.message !== "auth") toast("Import failed: " + err.message, "err"); }
};

// ------------------------------------------------------------------ events tab
async function renderEvents() {
  const evs = await api("/api/events?limit=300");
  const only = $("#ev-important").checked;
  const names = Object.fromEntries(S.devices.map(d => [d.id, d.name]));
  $("#events").innerHTML = evs.filter(e => !only || IMPORTANT.has(e.name)).slice(0, 150).map(e => {
    let extra = "";
    if (e.name === "STIM_INHIBITED") extra = " (" + (S.status?.inhibit_reasons?.[e.arg] || e.arg) + ")";
    if (e.name === "PULSE") extra = ` #${e.arg}`;
    return `<li><b>${e.name}</b>${extra} · ${names[e.device_id] || e.device_id} · ${e.dist != null ? e.dist.toFixed(1) + " m" : ""} <small>${new Date(e.ts * 1000).toLocaleString()}</small></li>`;
  }).join("") || "<li class='hint'>No events yet.</li>";
  $("#alerts").innerHTML = (S.status?.alerts || []).map(a =>
    `<li><b>${a.title}</b><br><small>${a.message} · ${new Date(a.ts * 1000).toLocaleString()}</small></li>`).join("") || "<li class='hint'>No alerts.</li>";
}
$("#ev-important").onchange = renderEvents;

// ------------------------------------------------------------------ settings
async function saveToken(tok) {
  S.token = tok.trim();
  localStorage.setItem("ff_token", S.token);
  try {
    await api("/api/auth/check");
    showAuthBar(false);
    $("#token-state").textContent = "✓ valid";
    toast("Unlocked: changes allowed.");
    return true;
  } catch (_) {
    $("#token-state").textContent = "✗ invalid";
    return false;
  }
}
$("#authbar-save").onclick = () => saveToken($("#authbar-token").value);
$("#authbar-token").onkeydown = e => { if (e.key === "Enter") saveToken(e.target.value); };
$("#testbanner-lab").onclick = e => { e.preventDefault(); switchTab("lab"); };
$("#token").value = S.token;
$("#token-save").onclick = () => saveToken($("#token").value);

// ------------------------------------------------------------------ setup checklist
async function renderSetup() {
  const s = await api("/api/setup");
  $("#setup-progress").textContent = `${s.done}/${s.total}`;
  $("#setup-steps").innerHTML = s.steps.map(x =>
    `<li>${x.ok ? "✅" : "⬜"} ${x.title}${x.ok ? "" : `<span class="hint">${x.hint}</span>`}</li>`).join("");
}

// ------------------------------------------------------------------ lab (mock devices)
const LAB = { data: null, sel: null, pick: null, timer: null, layer: L.layerGroup().addTo(map), busy: false };

async function labPost(path, body) {
  LAB.data = await api("/api/lab" + path, { method: "POST", body });
  renderLab();
}

async function labRefresh() {
  if (LAB.busy) return;
  LAB.busy = true;
  try { LAB.data = await api("/api/lab"); renderLabMap(); if ($("#tab-lab").classList.contains("active")) renderLab(); }
  catch (_) { /* lab not running */ }
  finally { LAB.busy = false; }
}

function devName(id) { return (S.devices.find(d => d.id === id) || {}).name || `#${id}`; }

function renderLabMap() {
  LAB.layer.clearLayers();
  if (!LAB.data || !$("#lab-truth").checked) return;
  for (const c of LAB.data.collars) {
    const truth = [c.lat, c.lon];
    L.marker(truth, { icon: L.divIcon({ className: "", html: `<div class="truth-icon"></div>${c.audio_hz ? '<span class="audio-badge">🔊</span>' : ""}`, iconSize: [18, 18], iconAnchor: [9, 9] }),
      title: `${devName(c.id)}: true position (${c.behaviour}, gps ${c.gnss})` }).addTo(LAB.layer);
    const dev = S.devices.find(d => d.id === c.id);
    if (dev && dev.status && (dev.status.lat || dev.status.lon))
      L.polyline([truth, [dev.status.lat, dev.status.lon]], { color: "#ff4fd8", weight: 1, dashArray: "3 3" }).addTo(LAB.layer);
    if (c.goal) L.polyline([truth, c.goal], { color: "#ff4fd8", weight: 2, opacity: .5 }).addTo(LAB.layer);
  }
}

function renderLab() {
  const L_ = LAB.data;
  if (!L_) return;
  $("#lab-pause").textContent = L_.paused ? "▶ Resume" : "⏸ Pause";
  if (document.activeElement !== $("#lab-speed")) $("#lab-speed").value = L_.speed;
  $("#lab-speed-v").textContent = L_.speed + "×";
  if (document.activeElement !== $("#lab-loss")) $("#lab-loss").value = L_.global_loss;
  $("#lab-loss-v").textContent = Math.round(L_.global_loss * 100) + "%";
  $("#lab-timers").textContent = LAB.pick
    ? `Click the map to ${LAB.pick.act === "goto" ? "send" : "teleport"} ${devName(LAB.pick.id)} there (Esc cancels)`
    : L_.timers.length ? `Base station outage ends in ${L_.timers[0]} s` : "";
  const sg = $("#lab-scenarios");
  if (!sg.children.length) {
    sg.innerHTML = L_.scenarios.map(s => `<button data-sc="${s.id}">${s.title}<small>${s.desc}</small></button>`).join("");
    $$("button[data-sc]", sg).forEach(b => b.onclick = () => labPost("/scenario", { id: b.dataset.sc }));
  }
  renderLabCollars(L_);
  $("#lab-log").innerHTML = L_.log.map(x => `<li>${new Date(x.ts * 1000).toLocaleTimeString()} ${x.msg}</li>`).join("");
}

// Cards are created once per collar and then updated in place, so clicks and focus survive the
// 1.5 s refresh (a full re-render used to swallow clicks).
const LAB_CARDS = new Map();
const LVL = ["normal", "economy", "CRITICAL", "HIBERNATE"];

function labCard(c, L_) {
  const el = document.createElement("div");
  el.className = "lab-collar";
  el.dataset.id = c.id;
  const opt = list => list.map(x => `<option>${x}</option>`).join("");
  el.innerHTML = `
    <div class="row"><b class="nm"></b> <small>#${c.id}</small> · <span class="live"></span></div>
    <div class="row">
      <select data-k="behaviour" title="behaviour">${opt(L_.behaviours)}</select>
      <select data-k="gnss" title="GPS quality">${opt(L_.gnss_modes)}</select>
      <label title="packet loss for this collar (0-1)">loss <input data-k="radio_loss" type="number" min="0" max="1" step="0.1"></label>
      <label><input data-k="online" type="checkbox"> in range</label>
      <label><input data-k="powered" type="checkbox"> powered</label>
    </div>
    <div class="row">
      <label>batt <input data-k="batt_mv" type="number" min="3000" max="4200" step="50"> mV</label>
      <label title="mV per simulated minute">drain <input data-k="drain_mv_per_min" type="number" step="5"></label>
      <small class="pw"></small>
    </div>
    <div class="row">
      <button data-act="goto" class="small">📍 Move</button>
      <button data-act="teleport" class="small">⚡ Teleport</button>
      <button data-act="select" class="small">Details</button>
      <button data-act="remove" class="small danger">Remove</button>
    </div>`;
  const id = c.id;
  $$("[data-k]", el).forEach(inp => inp.onchange = () => {
    const k = inp.dataset.k;
    const v = inp.type === "checkbox" ? inp.checked : inp.tagName === "SELECT" ? inp.value : +inp.value;
    labPost(`/collars/${id}`, { [k]: v });
  });
  $$("[data-act]", el).forEach(b => b.onclick = async () => {
    const act = b.dataset.act;
    LAB.sel = id;
    if (act === "goto" || act === "teleport") {
      LAB.pick = { id, act };
      document.body.classList.add("picking");
      $("#lab-timers").textContent = `Click the map to ${act === "goto" ? "send" : "teleport"} ${devName(id)} there (Esc cancels)`;
    } else if (act === "select") {
      selectDevice(id);
    } else if (act === "remove" && await uiConfirm(`Remove virtual collar ${devName(id)}? (keeps its history)`, { danger: true, okText: "Remove" })) {
      LAB.data = await api(`/api/lab/collars/${id}`, { method: "DELETE" });
    }
    renderLab();
  });
  return el;
}

function renderLabCollars(L_) {
  const box = $("#lab-collars");
  const seen = new Set();
  for (const c of L_.collars) {
    seen.add(c.id);
    let el = LAB_CARDS.get(c.id);
    if (!el) { el = labCard(c, L_); LAB_CARDS.set(c.id, el); box.appendChild(el); }
    el.classList.toggle("sel", LAB.sel === c.id);
    $(".nm", el).textContent = devName(c.id);
    $(".live", el).textContent = `${c.state}${c.audio_hz ? ` 🔊 ${c.audio_hz} Hz` : ""}${c.locating ? " 📣 locating" : ""}` +
      ` · tx ${c.stats.tx} / lost ${c.stats.lost}${c.powered ? "" : " · OFF"}`;
    $(".pw", el).textContent = `${LVL[c.power_level]} · learned ${Math.round(c.respect * 100)}%`;
    for (const inp of $$("[data-k]", el)) {
      if (inp === document.activeElement) continue;  // don't fight the user's typing
      const v = c[inp.dataset.k];
      if (inp.type === "checkbox") inp.checked = !!v; else if (String(inp.value) !== String(v)) inp.value = v;
    }
  }
  for (const [id, el] of LAB_CARDS) if (!seen.has(id)) { el.remove(); LAB_CARDS.delete(id); }
}

function labPicked(latlng) {
  const { id, act } = LAB.pick;
  LAB.pick = null;
  document.body.classList.remove("picking");
  labPost(`/collars/${id}`, { [act]: [latlng.lat, latlng.lng] });
}
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && LAB.pick) { LAB.pick = null; document.body.classList.remove("picking"); renderLab(); }
});
$("#lab-pause").onclick = () => labPost("/global", { paused: !LAB.data.paused });
$("#lab-speed").oninput = e => { $("#lab-speed-v").textContent = e.target.value + "×"; };
$("#lab-speed").onchange = e => labPost("/global", { speed: +e.target.value });
$("#lab-loss").oninput = e => { $("#lab-loss-v").textContent = Math.round(e.target.value * 100) + "%"; };
$("#lab-loss").onchange = e => labPost("/global", { loss: +e.target.value });
$("#lab-truth").onchange = renderLabMap;
$("#lab-add").onclick = async () => {
  const name = await uiPrompt("Name of the virtual sheep", "Virtual " + (LAB.data.collars.length + 1));
  if (name) { LAB.data = await api("/api/lab/collars", { method: "POST", body: { name } }); await refresh(); renderLab(); }
};

// ------------------------------------------------------------------ plumbing
function switchTab(name) {
  $$("header nav button").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab").forEach(t => t.classList.toggle("active", t.id === "tab-" + name));
  if (name === "events") renderEvents();
  if (name === "settings") renderSetup();
  if (name === "lab") labRefresh();
}
$$("header nav button").forEach(b => b.onclick = () => switchTab(b.dataset.tab));

async function refresh() {
  [S.devices, S.fences, S.status] = await Promise.all([api("/api/devices"), api("/api/fences"), api("/api/status")]);
  if (!S.presets) S.presets = await api("/api/presets");
  const b = S.status.bridge, lab = S.status.lab;
  const pill = $("#bridge");
  const parts = [];
  if (b.mode === "serial") parts.push(`base ${b.connected ? "connected" : "OFFLINE"}`);
  if (lab) parts.push(`lab: ${lab.collars} virtual${lab.paused ? " (paused)" : ""}`);
  pill.textContent = parts.join(" + ") || "no base station";
  pill.className = "pill " + ((b.connected || lab) ? "ok" : "bad");
  $("#lab-tab-btn").classList.toggle("hidden", !lab);
  document.body.classList.toggle("testenv", !!lab);
  $("#testbanner").classList.toggle("hidden", !lab);
  document.title = lab ? "🧪 TEST · FlockFence" : "FlockFence";
  if (lab && !LAB.timer) LAB.timer = setInterval(labRefresh, 1500);
  $("#stats").textContent = JSON.stringify({ bridge: b, stats: S.status.stats }, null, 2);
  drawFences(); drawSheep(); renderDevices(); renderFences();
}

function connectWs() {
  const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.type === "device" && m.device) {
      const i = S.devices.findIndex(d => d.id === m.device.id);
      if (i >= 0) S.devices[i] = m.device; else S.devices.push(m.device);
      drawSheep(); renderDevices();
    } else if (m.type === "fences") refresh();
    else if (m.type === "event" && $("#tab-events").classList.contains("active")) renderEvents();
  };
  ws.onclose = () => setTimeout(connectWs, 3000);
}

refresh().then(async () => {
  connectWs();
  if (S.status.auth_required) {
    if (!S.token) showAuthBar(true);
    else api("/api/auth/check").then(() => showAuthBar(false)).catch(() => {});
  }
});
setInterval(refresh, 60000);
