// Drift: start planned work and record the GPS track with the phone. No inline scripts (CSP).
//
// The recording is a full-screen map, like a navigation app: an arrow for position and heading,
// the track drawn as a band as wide as the implement (what is covered), and a panel with speed,
// time, km and approximate hectares. The recording lives in localStorage until it is saved or
// discarded, so a reload, a lost network or a closed tab does not lose it. Points are sent in
// numbered batches; the server stores a batch sent twice only once.
//
// Offline: the page itself is kept by the service worker, the tasks' outlines are in the page, and
// a recording stopped with no network goes into a queue on the phone ("Kørsler på telefonen").
// The queue is sent when the network is back; then Afslut shows the covered area and saves it.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const el = $("driftkort");
  if (!el || !window.L) return;
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const KEY = "mr-drift-optag";
  const GAP_S = 60; // as the server: a longer pause or a jump starts a new run
  const JUMP_M = 60;
  const msg = $("driftbesked");
  const screen = $("optag");
  const sheet = screen.querySelector('[data-field="panel"]');
  const fin = $("afslut");
  const field = (root, name) => root.querySelector(`[data-field="${name}"]`);
  const fmt = (n, d = 2) => Number(n).toLocaleString("da-DK", { minimumFractionDigits: d, maximumFractionDigits: d });

  // Results go to the shared notifications (app.js); a "… working" text stays in the page.
  function say(text, kind = "") {
    if (window.mrBesked && text && !/…$/.test(text)) { msg.hidden = true; window.mrBesked(text, kind); return; }
    msg.hidden = !text;
    msg.className = "mapmsg " + kind;
    msg.textContent = text;
  }
  // throws when there is no network (the callers say so); a 401 means logged out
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
  let state = null; // { uuid, aktivitetId, label, bredde, points: [], sent, paused, m }
  const QKEY = "mr-drift-koe"; // recordings stopped with no network, waiting to be sent and finished
  const read = (k, empty) => { try { return JSON.parse(localStorage.getItem(k)) || empty; } catch (e) { return empty; } };
  let queue = read(QKEY, []);
  const save = () => localStorage.setItem(KEY, JSON.stringify(state));
  const saveQueue = () => localStorage.setItem(QKEY, JSON.stringify(queue));
  const load = () => read(KEY, null);
  const clear = () => { localStorage.removeItem(KEY); state = null; };
  const shapes = JSON.parse(el.dataset.opgaver || "{}"); // each task's surface, for the map offline
  const width = () => Number(String((state && state.bredde) || "").replace(",", ".")) || 0;

  // --- map ---
  const layersCfg = JSON.parse(el.dataset.layers);
  const view = JSON.parse(el.dataset.view || "null");
  const map = L.map(el, { zoomControl: false });
  if (view && view.bounds) map.fitBounds(view.bounds); else if (view && view.center) map.setView(view.center, view.zoom); else map.setView([56, 10.5], 7);
  layersCfg.forEach((l, i) => {
    const t = L.tileLayer(l.url, { maxZoom: l.maxZoom, attribution: l.attribution, referrerPolicy: "strict-origin-when-cross-origin" });
    if (i === layersCfg.length - 1) t.addTo(map); // the orthophoto, when there is one
  });
  const plannedLayer = L.geoJSON(null, { interactive: false, style: { color: "#1e5bb8", weight: 2, fillOpacity: 0.08, dashArray: "6 4" } }).addTo(map);
  // what is covered: the track as a band as wide as the implement (its weight follows the zoom)
  const band = L.polyline([], { color: "#e67e22", opacity: 0.45, lineCap: "butt", lineJoin: "round", interactive: false }).addTo(map);
  const line = L.polyline([], { color: "#c0392b", weight: 2, interactive: false }).addTo(map);
  const coverLayer = L.geoJSON(null, { interactive: false, style: { color: "#e67e22", weight: 1, fillColor: "#e67e22", fillOpacity: 0.5 } }).addTo(map);
  const arrowIcon = L.divIcon({
    className: "drivearrow", iconSize: [28, 28], iconAnchor: [14, 14],
    html: '<svg viewBox="0 0 28 28"><circle cx="14" cy="14" r="12" fill="#1e5bb8" stroke="#fff" stroke-width="2.5"/>' +
      '<path d="M14 5 L20 20 L14 16.5 L8 20 Z" fill="#fff"/></svg>',
  });
  const here = L.marker([0, 0], { icon: arrowIcon, interactive: false, keyboard: false });
  const accCircle = L.circle([0, 0], { radius: 1, color: "#1e5bb8", weight: 1, fillOpacity: 0.08, interactive: false });
  let follow = true;
  const recenter = screen.querySelector('[data-action="centrer"]');
  map.on("dragstart", () => { follow = false; recenter.hidden = false; });
  recenter.addEventListener("click", () => {
    follow = true;
    recenter.hidden = true;
    const p = state && state.points[state.points.length - 1];
    if (p) map.setView([p.lat, p.lon], Math.max(map.getZoom(), 17), { animate: false });
  });

  function bandWeight() {
    const w = width();
    if (!w) { band.setStyle({ weight: 0 }); return; }
    const lat = map.getCenter().lat;
    const metresPerPixel = 40075016.686 * Math.cos(lat * Math.PI / 180) / 2 ** (map.getZoom() + 8);
    band.setStyle({ weight: Math.max(2, w / metresPerPixel) });
  }
  map.on("zoomend", bandWeight);

  // the runs as the server will see them: a new one after a pause or a jump
  function runs(points) {
    const out = [];
    let cur = [];
    points.forEach((p, i) => {
      const prev = points[i - 1];
      if (prev && ((Date.parse(p.t) - Date.parse(prev.t)) / 1000 > GAP_S || map.distance([prev.lat, prev.lon], [p.lat, p.lon]) > JUMP_M)) {
        if (cur.length) out.push(cur);
        cur = [];
      }
      cur.push([p.lat, p.lon]);
    });
    if (cur.length) out.push(cur);
    return out;
  }
  function drawTrack() {
    const r = runs(state.points);
    band.setLatLngs(r);
    line.setLatLngs(r);
    bandWeight();
  }

  function showTask(id) {
    plannedLayer.clearLayers();
    if (!shapes[id]) return; // planned in another year, or since the page was loaded
    plannedLayer.addData(shapes[id]);
    if (!state || !state.points.length) map.fitBounds(plannedLayer.getBounds(), { padding: [40, 40] });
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

  function gpsBadge(acc) {
    const b = field(screen, "gps");
    b.classList.remove("god", "middel", "svag");
    if (acc == null) { b.textContent = "GPS …"; return; }
    b.classList.add(acc <= 5 ? "god" : acc <= 15 ? "middel" : "svag");
    b.textContent = acc <= 15 ? `GPS ±${Math.round(acc)} m` : `Svag GPS ±${Math.round(acc)} m`;
  }

  function onFix(pos) {
    const c = pos.coords;
    const p = {
      nr: state.points.length,
      t: new Date(pos.timestamp).toISOString(),
      lat: Number(c.latitude.toFixed(7)), lon: Number(c.longitude.toFixed(7)),
      v: c.speed != null && !Number.isNaN(c.speed) ? Number((c.speed * 3.6).toFixed(1)) : null,
      dir: c.heading != null && !Number.isNaN(c.heading) ? Number(c.heading.toFixed(1)) : null,
      acc: c.accuracy != null ? Number(c.accuracy.toFixed(1)) : null,
    };
    const prev = state.points[state.points.length - 1];
    const step = prev ? map.distance([prev.lat, prev.lon], [p.lat, p.lon]) : 0;
    const dt = prev ? (Date.parse(p.t) - Date.parse(prev.t)) / 1000 : 0;
    const newRun = !prev || dt > GAP_S || step > JUMP_M;
    if (!newRun) state.m = (state.m || 0) + step;
    if (p.v == null && prev && dt > 0 && !newRun) p.v = Number((step / dt * 3.6).toFixed(1));
    state.points.push(p);
    if (p.nr % 10 === 0) save();
    // the track: extend the last run, or start a new one
    const ll = [p.lat, p.lon];
    for (const layer of [band, line]) {
      const lls = layer.getLatLngs(); // one array per run (drawTrack sets them as nested arrays)
      if (newRun || !lls.length) layer.setLatLngs([...lls, [ll]]); // rare: a new run
      else layer.addLatLng(ll, lls[lls.length - 1]); // the usual case: extend the last run
    }
    here.setLatLng(ll).addTo(map);
    const arrow = here.getElement();
    if (arrow && p.dir != null && (p.v == null || p.v > 1)) arrow.firstChild.style.transform = `rotate(${p.dir}deg)`;
    accCircle.setLatLng(ll).setRadius(p.acc || 1).addTo(map);
    if (follow) map.setView(ll, Math.max(map.getZoom(), 17), { animate: false });
    field(screen, "fart").textContent = p.v != null ? fmt(p.v, 0) : "–";
    gpsBadge(p.acc);
    if (p.nr % 3 === 0) stats();
  }
  function onError(err) {
    const text = { 1: "Telefonen må ikke bruge GPS. Tillad placering for siden i browseren.", 2: "Ingen GPS-position lige nu.", 3: "GPS svarer ikke. Venter …" }[err.code] || "GPS-fejl.";
    field(screen, "status").textContent = text;
    gpsBadge(null);
  }
  function startWatch() {
    if (!("geolocation" in navigator)) { field(screen, "status").textContent = "Telefonen har ingen GPS i browseren."; return; }
    watch = navigator.geolocation.watchPosition(onFix, onError, { enableHighAccuracy: true, maximumAge: 0, timeout: 30000 });
    keepAwake();
    if (!timer) timer = setInterval(() => { upload(state); stats(); }, 10000);
  }
  function stopWatch() {
    if (watch !== null) navigator.geolocation.clearWatch(watch);
    watch = null;
    if (wake) { wake.release(); wake = null; }
  }

  function stats() {
    if (!state) return;
    const pts = state.points;
    const secs = pts.length > 1 ? (Date.parse(pts[pts.length - 1].t) - Date.parse(pts[0].t)) / 1000 : 0;
    field(screen, "tid").textContent = `${Math.floor(secs / 3600)}:${String(Math.floor(secs % 3600 / 60)).padStart(2, "0")}`;
    field(screen, "km").textContent = fmt((state.m || 0) / 1000);
    // rough: distance × width; overlaps and headland turns count too. The server works it out on Stop.
    field(screen, "ha").textContent = width() ? fmt((state.m || 0) * width() / 10000) : "–";
    const waiting = pts.length - state.sent;
    field(screen, "status").textContent = (state.paused ? "Pause · " : "") + `${pts.length} punkter` +
      (waiting > 0 ? ` · ${waiting} venter på net` : " · alle sendt");
  }

  // Send a recording's unsent points. True when all are sent. A batch counts as sent only when the
  // server answers with the track (a 401 when logged out keeps them for later).
  const busy = new Set();
  async function upload(rec) {
    if (!rec || busy.has(rec.uuid) || rec.sent >= rec.points.length) return Boolean(rec);
    busy.add(rec.uuid);
    try {
      while (rec.sent < rec.points.length) {
        const batch = rec.points.slice(rec.sent, rec.sent + 500);
        const r = await send(`/api/spor/${rec.uuid}/punkter`, { aktivitet_id: rec.aktivitetId, enhed: navigator.userAgent.slice(0, 100), punkter: batch });
        if (r.status !== 200 || !r.data.spor) {
          const why = r.status === 401 ? "Du er logget ud. Log ind igen; punkterne er gemt på telefonen." : r.data.detail || "Punkterne blev afvist.";
          if (rec === state) field(screen, "status").textContent = why; else say(why, "error");
          return false;
        }
        rec.sent += batch.length;
        if (rec === state) save(); else saveQueue();
      }
      return true;
    } catch (e) {
      return false; // no network: try again later
    } finally {
      busy.delete(rec.uuid);
    }
  }

  // --- recordings waiting on the phone ---
  function renderQueue() {
    const box = $("venter");
    const list = field(box, "liste");
    list.replaceChildren(...queue.map((rec) => {
      const li = document.createElement("li");
      li.className = "workcard";
      const waiting = rec.points.length - rec.sent;
      const text = document.createElement("div");
      text.innerHTML = "<strong></strong><br><span class=\"small\"></span>";
      text.querySelector("strong").textContent = rec.label;
      text.querySelector("span").textContent = `${rec.points.length} punkter · ` + (waiting > 0 ? `${waiting} venter på net` : "sendt, klar til at afslutte");
      const b = document.createElement("button");
      b.type = "button";
      b.className = "primary big";
      b.textContent = "Afslut";
      b.disabled = waiting > 0 || state !== null;
      b.addEventListener("click", () => finishQueued(rec.uuid));
      li.append(text, b);
      return li;
    }));
    box.hidden = queue.length === 0;
    const onPhone = new Set(queue.map((r) => r.aktivitetId));
    if (state) onPhone.add(state.aktivitetId);
    document.querySelectorAll("[data-start]").forEach((b) => {
      const busyTask = onPhone.has(Number(b.dataset.start));
      b.disabled = busyTask;
      b.textContent = busyTask ? "På telefonen" : "Start";
    });
  }
  async function syncQueue() {
    for (const rec of queue) await upload(rec);
    renderQueue();
  }
  function finishQueued(uuid) {
    const rec = queue.find((r) => r.uuid === uuid);
    if (!rec || state) return;
    queue = queue.filter((r) => r.uuid !== uuid);
    saveQueue();
    state = { ...rec, paused: true };
    save();
    renderQueue();
    showRecording();
    openFinish();
  }
  function online() {
    $("offline").hidden = navigator.onLine;
    if (navigator.onLine) { syncQueue(); upload(state); }
  }
  window.addEventListener("online", online);
  window.addEventListener("offline", online);
  setInterval(syncQueue, 30000);

  function showRecording() {
    document.body.classList.add("driving");
    screen.hidden = false;
    sheet.hidden = false;
    fin.hidden = true;
    coverLayer.clearLayers();
    field(screen, "titel").textContent = state.label + (state.maskine ? ` · ${state.maskine}` : "");
    screen.querySelector('[data-action="pause"]').textContent = state.paused ? "Fortsæt" : "Pause";
    map.invalidateSize();
    drawTrack();
    const last = state.points[state.points.length - 1];
    if (last) map.setView([last.lat, last.lon], 17, { animate: false });
    showTask(state.aktivitetId);
    stats();
  }
  function closeScreen() {
    document.body.classList.remove("driving");
    screen.hidden = true;
  }

  document.querySelectorAll("[data-start]").forEach((b) => b.addEventListener("click", () => {
    if (state) { say("Der er allerede en optagelse i gang.", "error"); return; }
    if (b.disabled) return;
    // the machine chosen on the card (the planned one by default): its width is the working width
    const pick = document.querySelector(`[data-maskine-for="${b.dataset.start}"]`);
    const chosen = pick && pick.selectedOptions[0];
    const machine = chosen && chosen.value ? { id: Number(chosen.value), navn: chosen.textContent.split(" · ")[0], bredde: chosen.dataset.bredde } : null;
    state = {
      uuid: crypto.randomUUID(), aktivitetId: Number(b.dataset.start), label: b.dataset.label,
      redskabId: machine ? machine.id : null, maskine: machine ? machine.navn : null,
      bredde: machine ? machine.bredde : b.dataset.bredde, points: [], sent: 0, paused: false, m: 0,
    };
    save();
    say("");
    renderQueue();
    showRecording();
    startWatch();
  }));
  screen.querySelector('[data-action="pause"]').addEventListener("click", () => {
    state.paused = !state.paused;
    save();
    if (state.paused) stopWatch(); else startWatch();
    showRecording();
  });
  screen.querySelector('[data-action="stop"]').addEventListener("click", async () => {
    stopWatch();
    state.paused = true;
    save();
    field(screen, "status").textContent = "Sender punkterne …";
    if (await upload(state)) { openFinish(); return; }
    // no network (or logged out): the recording waits on the phone, and the phone is free for the next
    queue.push(state);
    saveQueue();
    clear();
    closeScreen();
    renderQueue();
    say("Kørslen er gemt på telefonen. Den sendes, når der er net; derefter trykker du Afslut.", "warn");
  });

  // --- finish: covered area, save as done, or discard ---
  async function openFinish() {
    sheet.hidden = true;
    fin.hidden = false;
    fin.elements.bredde.value = state.bredde ? String(state.bredde).replace(".", ",") : "";
    // the width comes from the machine (assumed fixed); typed only when the machine has none
    const fromMachine = Boolean(state.bredde) && Boolean(state.maskine);
    fin.elements.bredde.readOnly = fromMachine;
    field(fin, "bredde-kilde").textContent = fromMachine ? `fra ${state.maskine}` : state.maskine ? `${state.maskine} har ingen bredde; skriv den` : "";
    fin.elements.dato.value = new Date().toISOString().slice(0, 10);
    await preview();
  }
  async function preview() {
    const out = field(fin, "resultat");
    if (!fin.elements.bredde.value) { out.textContent = "Angiv arbejdsbredden for at se det dækkede areal."; out.className = "wide mapmsg warn"; return; }
    out.textContent = "Beregner …";
    out.className = "wide mapmsg";
    let r;
    try { r = await send(`/api/drift/arbejde/${state.aktivitetId}/daekning`, { spor: state.uuid, bredde: fin.elements.bredde.value, redskab_id: state.redskabId || "" }); }
    catch (e) { out.textContent = "Ingen forbindelse. Det dækkede areal beregnes, når der er net."; out.className = "wide mapmsg warn"; return; }
    coverLayer.clearLayers();
    if (r.status !== 200) { out.textContent = r.data.detail || "Det dækkede areal kunne ikke beregnes."; out.className = "wide mapmsg error"; return; }
    const d = r.data;
    if (d.flade) { coverLayer.addData(d.flade); follow = false; map.fitBounds(coverLayer.getBounds(), { padding: [30, 30] }); }
    out.textContent = `Dækket ${fmt(d.areal_ha)} ha af ${fmt(d.planlagt_ha)} ha planlagt` +
      (d.udenfor_ha > 0.01 ? ` (+ ${fmt(d.udenfor_ha)} ha uden for områderne, tælles ikke)` : "") +
      ` · ${fmt(d.km)} km · ${d.arbejdstid} arbejdstid af ${d.koerselstid} · bredde ${fmt(d.bredde, 1)} m`;
  }
  fin.elements.bredde.addEventListener("change", () => { state.bredde = fin.elements.bredde.value; save(); bandWeight(); preview(); });
  fin.addEventListener("submit", async (e) => {
    e.preventDefault();
    let r;
    try { r = await send(`/api/drift/arbejde/${state.aktivitetId}/udfoer`, { spor: state.uuid, bredde: fin.elements.bredde.value, redskab_id: state.redskabId || "", dato: fin.elements.dato.value, note: fin.elements.note.value }); }
    catch (err) { field(fin, "resultat").textContent = "Ingen forbindelse. Prøv igen, når der er net."; field(fin, "resultat").className = "wide mapmsg warn"; return; }
    if (r.status !== 200) { field(fin, "resultat").textContent = r.data.detail || "Det lykkedes ikke."; field(fin, "resultat").className = "wide mapmsg error"; return; }
    clear();
    sessionStorage.setItem("drift-besked", `Gemt som udført: ${fmt(r.data.areal_ha)} ha.`
      + (r.data.rest_ha ? ` Resten (${fmt(r.data.rest_ha)} ha) står som en ny planlagt opgave.` : ""));
    location.reload();
  });
  fin.querySelector('[data-action="fortsaet"]').addEventListener("click", () => {
    state.paused = false;
    follow = true;
    save();
    showRecording();
    startWatch();
  });
  fin.querySelector('[data-action="kasser"]').addEventListener("click", async () => {
    if (!window.confirm("Kassér sporet? Opgaven forbliver planlagt.")) return;
    if (state.sent > 0) { // the server has some of it
      let r;
      try { r = await send(`/api/spor/${state.uuid}/kasser`); }
      catch (err) { field(fin, "resultat").textContent = "Ingen forbindelse. Kassér, når der er net."; return; }
      if (r.status !== 200 && r.status !== 422) { field(fin, "resultat").textContent = r.data.detail || "Det lykkedes ikke."; return; }
    }
    clear();
    closeScreen();
    sessionStorage.setItem("drift-besked", "Sporet er kasseret. Opgaven er stadig planlagt.");
    location.reload();
  });

  // --- on load: a message from the last action, or a recording to resume ---
  const kept = sessionStorage.getItem("drift-besked");
  sessionStorage.removeItem("drift-besked");
  if (kept) say(kept);
  state = load();
  renderQueue();
  online();
  if (state) {
    showRecording();
    if (!state.paused) startWatch(); else field(screen, "status").textContent = "Pause. Tryk Fortsæt eller Stop.";
    upload(state);
  }
  el.drift = { map, state: () => state, queue: () => queue, onFix, upload, syncQueue }; // for tests
})();
