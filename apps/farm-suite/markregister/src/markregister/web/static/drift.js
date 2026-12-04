// Drift: start planned work and record the GPS track with the phone. No inline scripts (CSP).
// The recording lives in localStorage until it is saved or discarded, so a reload, a lost
// network or a closed tab does not lose it. Points are sent in numbered batches; the server
// stores a batch sent twice only once.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const el = $("driftkort");
  if (!el || !window.L) return;
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const KEY = "mr-drift-optag";
  const msg = $("driftbesked");
  const rec = $("optag");
  const fin = $("afslut");
  const field = (root, name) => root.querySelector(`[data-field="${name}"]`);
  const fmt = (n, d = 2) => Number(n).toLocaleString("da-DK", { minimumFractionDigits: d, maximumFractionDigits: d });

  function say(text, kind = "") {
    msg.hidden = !text;
    msg.className = "mapmsg " + kind;
    msg.textContent = text;
  }
  async function send(url, body) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "content-type": "application/json", "x-csrf-token": csrf },
      body: JSON.stringify(body || {}),
    });
    let data = {};
    try { data = await r.json(); } catch (e) { /* not JSON */ }
    return { status: r.status, data };
  }

  // --- state, kept on the phone ---
  let state = null; // { uuid, aktivitetId, label, bredde, points: [], sent, paused }
  const save = () => localStorage.setItem(KEY, JSON.stringify(state));
  const load = () => { try { return JSON.parse(localStorage.getItem(KEY)); } catch (e) { return null; } };
  const clear = () => { localStorage.removeItem(KEY); state = null; };

  // --- map ---
  const layersCfg = JSON.parse(el.dataset.layers);
  const view = JSON.parse(el.dataset.view || "null");
  const map = L.map(el);
  if (view && view.bounds) map.fitBounds(view.bounds); else if (view && view.center) map.setView(view.center, view.zoom); else map.setView([56, 10.5], 7);
  layersCfg.forEach((l, i) => {
    const t = L.tileLayer(l.url, { maxZoom: l.maxZoom, attribution: l.attribution, referrerPolicy: "strict-origin-when-cross-origin" });
    if (i === layersCfg.length - 1) t.addTo(map); // the orthophoto, when there is one
  });
  const plannedLayer = L.geoJSON(null, { interactive: false, style: { color: "#1e5bb8", weight: 2, fillOpacity: 0.1 } }).addTo(map);
  const coverLayer = L.geoJSON(null, { interactive: false, style: { color: "#e67e22", weight: 1, fillColor: "#e67e22", fillOpacity: 0.45 } }).addTo(map);
  const line = L.polyline([], { color: "#c0392b", weight: 3 }).addTo(map);
  const here = L.circleMarker([0, 0], { radius: 7, color: "#fff", weight: 2, fillColor: "#1e5bb8", fillOpacity: 1 });
  const accCircle = L.circle([0, 0], { radius: 1, color: "#1e5bb8", weight: 1, fillOpacity: 0.08, interactive: false });
  let follow = true;
  map.on("dragstart", () => { follow = false; });

  async function showTask(id) {
    const r = await fetch(`/api/plan/arbejde/${id}`);
    if (r.status !== 200) return;
    const data = await r.json();
    plannedLayer.clearLayers().addData(data.flade);
    if (!state || !state.points.length) map.fitBounds(plannedLayer.getBounds(), { padding: [20, 20] });
  }

  // --- recording ---
  let watch = null;
  let wake = null;
  let timer = null;
  async function keepAwake() {
    try { if ("wakeLock" in navigator && !wake) { wake = await navigator.wakeLock.request("screen"); wake.addEventListener("release", () => { wake = null; }); } }
    catch (e) { /* not allowed now; tried again when the page is visible */ }
  }
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && watch !== null) keepAwake(); });

  function onFix(pos) {
    const c = pos.coords;
    const p = {
      nr: state.points.length,
      t: new Date(pos.timestamp).toISOString(),
      lat: Number(c.latitude.toFixed(7)), lon: Number(c.longitude.toFixed(7)),
      v: c.speed != null ? Number((c.speed * 3.6).toFixed(1)) : null,
      dir: c.heading != null && !Number.isNaN(c.heading) ? Number(c.heading.toFixed(1)) : null,
      acc: c.accuracy != null ? Number(c.accuracy.toFixed(1)) : null,
    };
    const prev = state.points[state.points.length - 1];
    if (prev) state.m = (state.m || 0) + map.distance([prev.lat, prev.lon], [p.lat, p.lon]);
    state.points.push(p);
    if (p.nr % 10 === 0) save();
    const ll = [p.lat, p.lon];
    line.addLatLng(ll);
    here.setLatLng(ll).addTo(map);
    accCircle.setLatLng(ll).setRadius(p.acc || 1).addTo(map);
    if (follow) map.setView(ll, Math.max(map.getZoom(), 17), { animate: false });
    field(rec, "fart").textContent = p.v != null ? fmt(p.v, 0) : "–";
    field(rec, "acc").textContent = p.acc != null ? `${fmt(p.acc, 0)} m` : "–";
    if (p.nr % 5 === 0) stats();
  }
  function onError(err) {
    const text = { 1: "Telefonen må ikke bruge GPS. Tillad placering for siden i browseren.", 2: "Ingen GPS-position lige nu.", 3: "GPS svarer ikke. Venter …" }[err.code] || "GPS-fejl.";
    field(rec, "status").textContent = text;
  }
  function startWatch() {
    if (!("geolocation" in navigator)) { field(rec, "status").textContent = "Telefonen har ingen GPS i browseren."; return; }
    watch = navigator.geolocation.watchPosition(onFix, onError, { enableHighAccuracy: true, maximumAge: 0, timeout: 30000 });
    keepAwake();
    if (!timer) timer = setInterval(() => { upload(); stats(); }, 10000);
  }
  function stopWatch() {
    if (watch !== null) navigator.geolocation.clearWatch(watch);
    watch = null;
    if (wake) { wake.release(); wake = null; }
  }

  const km = () => (state.m || 0) / 1000;
  function stats() {
    if (!state) return;
    const pts = state.points;
    const secs = pts.length > 1 ? (Date.parse(pts[pts.length - 1].t) - Date.parse(pts[0].t)) / 1000 : 0;
    field(rec, "tid").textContent = `${Math.floor(secs / 3600)}:${String(Math.floor(secs % 3600 / 60)).padStart(2, "0")}`;
    field(rec, "km").textContent = fmt(km());
    const waiting = pts.length - state.sent;
    field(rec, "status").textContent = (state.paused ? "Pause. " : "") + `${pts.length} punkter` +
      (waiting > 0 ? `, ${waiting} venter på net.` : ", alle sendt.");
  }

  let uploading = false;
  async function upload() {
    if (!state || uploading || state.sent >= state.points.length) return true;
    uploading = true;
    try {
      while (state && state.sent < state.points.length) {
        const batch = state.points.slice(state.sent, state.sent + 500);
        const r = await send(`/api/spor/${state.uuid}/punkter`, { aktivitet_id: state.aktivitetId, enhed: navigator.userAgent.slice(0, 100), punkter: batch });
        if (r.status !== 200) { if (r.status === 422) say(r.data.detail || "Punkterne blev afvist.", "error"); return false; }
        state.sent += batch.length;
        save();
      }
      return true;
    } catch (e) {
      return false; // no network: try again later
    } finally {
      uploading = false;
    }
  }

  function showRecording() {
    document.getElementById("opgaver").hidden = true;
    fin.hidden = true;
    rec.hidden = false;
    field(rec, "titel").textContent = state.label;
    rec.querySelector('[data-action="pause"]').textContent = state.paused ? "Fortsæt" : "Pause";
    map.invalidateSize();
    line.setLatLngs(state.points.map((p) => [p.lat, p.lon]));
    if (state.points.length) map.fitBounds(line.getBounds(), { padding: [20, 20], maxZoom: 18 });
    showTask(state.aktivitetId);
    stats();
  }

  document.querySelectorAll("[data-start]").forEach((b) => b.addEventListener("click", () => {
    if (state) { say("Der er allerede en optagelse i gang.", "error"); return; }
    state = { uuid: crypto.randomUUID(), aktivitetId: Number(b.dataset.start), label: b.dataset.label, bredde: b.dataset.bredde, points: [], sent: 0, paused: false };
    save();
    say("");
    showRecording();
    startWatch();
  }));
  rec.querySelector('[data-action="pause"]').addEventListener("click", () => {
    state.paused = !state.paused;
    save();
    if (state.paused) stopWatch(); else startWatch();
    showRecording();
  });
  rec.querySelector('[data-action="stop"]').addEventListener("click", async () => {
    stopWatch();
    state.paused = true;
    save();
    field(rec, "status").textContent = "Sender punkterne …";
    if (!(await upload())) {
      field(rec, "status").textContent = "Ingen forbindelse. Punkterne er gemt på telefonen; tryk Stop igen, når der er net.";
      return;
    }
    openFinish();
  });

  // --- finish: covered area, save as done, or discard ---
  async function openFinish() {
    rec.hidden = true;
    fin.hidden = false;
    field(fin, "titel").textContent = state.label;
    fin.elements.bredde.value = state.bredde ? String(state.bredde).replace(".", ",") : "";
    fin.elements.dato.value = new Date().toISOString().slice(0, 10);
    rec.after(fin);
    rec.hidden = false;
    rec.querySelector(".drivestats").hidden = true;
    rec.querySelector(".drivebuttons").hidden = true;
    map.invalidateSize();
    await preview();
  }
  async function preview() {
    const out = field(fin, "resultat");
    if (!fin.elements.bredde.value) { out.textContent = "Angiv arbejdsbredden for at se det dækkede areal."; out.className = "wide mapmsg warn"; return; }
    out.textContent = "Beregner …";
    out.className = "wide mapmsg";
    const r = await send(`/api/drift/arbejde/${state.aktivitetId}/daekning`, { spor: state.uuid, bredde: fin.elements.bredde.value });
    coverLayer.clearLayers();
    if (r.status !== 200) { out.textContent = r.data.detail || "Det dækkede areal kunne ikke beregnes."; out.className = "wide mapmsg error"; return; }
    const d = r.data;
    if (d.flade) { coverLayer.addData(d.flade); map.fitBounds(coverLayer.getBounds(), { padding: [20, 20] }); }
    out.textContent = `Dækket ${fmt(d.areal_ha)} ha af ${fmt(d.planlagt_ha)} ha planlagt` +
      (d.udenfor_ha > 0.01 ? ` (+ ${fmt(d.udenfor_ha)} ha uden for områderne, tælles ikke)` : "") +
      ` · ${fmt(d.km)} km · ${d.arbejdstid} arbejdstid af ${d.koerselstid} · bredde ${fmt(d.bredde, 1)} m`;
  }
  fin.elements.bredde.addEventListener("change", () => { state.bredde = fin.elements.bredde.value; save(); preview(); });
  fin.addEventListener("submit", async (e) => {
    e.preventDefault();
    const r = await send(`/api/drift/arbejde/${state.aktivitetId}/udfoer`, { spor: state.uuid, bredde: fin.elements.bredde.value, dato: fin.elements.dato.value, note: fin.elements.note.value });
    if (r.status !== 200) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
    clear();
    sessionStorage.setItem("drift-besked", `Gemt som udført: ${fmt(r.data.areal_ha)} ha.`);
    location.reload();
  });
  fin.querySelector('[data-action="fortsaet"]').addEventListener("click", () => {
    rec.querySelector(".drivestats").hidden = false;
    rec.querySelector(".drivebuttons").hidden = false;
    coverLayer.clearLayers();
    state.paused = false;
    save();
    showRecording();
    startWatch();
  });
  fin.querySelector('[data-action="kasser"]').addEventListener("click", async () => {
    if (!window.confirm("Kassér sporet? Opgaven forbliver planlagt.")) return;
    const r = await send(`/api/spor/${state.uuid}/kasser`);
    if (r.status !== 200 && r.status !== 422) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
    clear();
    sessionStorage.setItem("drift-besked", "Sporet er kasseret. Opgaven er stadig planlagt.");
    location.reload();
  });

  // --- on load: a message from the last action, or a recording to resume ---
  const kept = sessionStorage.getItem("drift-besked");
  sessionStorage.removeItem("drift-besked");
  if (kept) say(kept);
  state = load();
  if (state) {
    showRecording();
    if (!state.paused) startWatch(); else say("Optagelsen er på pause. Tryk Fortsæt eller Stop.", "warn");
    upload();
  }
  el.drift = { map, state: () => state, onFix, upload }; // for the screenshot script
})();
