// Map page (T1.4, T1.9): show the year's fields and strips, draw new fields, edit boundaries,
// split a field with drawn lines (snapping to edges) and merge strips.
// Talks to the JSON API with the session's CSRF token. No inline scripts (CSP).
(() => {
  "use strict";
  const el = document.getElementById("kort");
  if (!el || !window.L) return;

  const saeson = Number(el.dataset.saeson);
  const layers = JSON.parse(el.dataset.layers);
  const colours = JSON.parse(el.dataset.colours || "{}"); // crop group -> colour
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const fmt = (n) => Number(n).toLocaleString("da-DK", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const $ = (id) => document.getElementById(id);

  // --- base map ---
  // Open at the farm (its fields and parcels, else its address) until the season's fields are loaded.
  const view = JSON.parse(el.dataset.view || "null");
  const map = L.map(el);
  const restored = window.mrKortvisning.restore(map);
  if (restored) { /* the view from the last map or year */ }
  else if (view && view.bounds) map.fitBounds(view.bounds, { padding: [24, 24] });
  else if (view && view.center) map.setView(view.center, view.zoom);
  else map.setView([56.0, 10.5], 7);
  window.mrKortvisning.remember(map);
  const bases = {};
  layers.forEach((l, i) => {
    // Tile servers (OpenStreetMap) want to know which site asks: send only our origin.
    const t = L.tileLayer(l.url, {
      maxZoom: l.maxZoom, attribution: l.attribution, referrerPolicy: "strict-origin-when-cross-origin",
    });
    bases[l.navn] = t;
    if (i === 0) t.addTo(map);
  });

  try { map.pm.setLang("da"); } catch (e) { /* language not bundled: English */ }
  map.pm.addControls({
    position: "topleft", drawPolygon: true, drawMarker: false, drawCircleMarker: false,
    drawPolyline: false, drawRectangle: false, drawCircle: false, drawText: false,
    editMode: false, dragMode: false, cutPolygon: false, removalMode: false, rotateMode: false,
  });
  map.pm.setGlobalOptions({ snappable: true, snapDistance: 25 });

  // --- layers: fields (clickable) and strips (shown for split fields) ---
  const fieldStyle = { color: "#f2c94c", weight: 2, fillColor: "#f2c94c", fillOpacity: 0.05 };
  // Strips are coloured by crop group; a field that is not split is one strip covering it.
  const stripStyle = (f) => {
    const c = colours[f.properties.gruppe];
    return {
      color: f.properties.antal_i_mark > 1 ? "#ffffff" : "transparent", weight: 2, dashArray: "6 4",
      fill: Boolean(c), fillColor: c, fillOpacity: 0.55, interactive: false,
    };
  };
  let splitCounts = {};

  const fields = L.geoJSON(null, {
    style: () => fieldStyle,
    onEachFeature: (f, layer) => {
      if (!(splitCounts[f.id] > 1)) {
        layer.bindTooltip(String(f.properties.marknr), { permanent: true, direction: "center", className: "marklabel" });
      }
      layer.on("click", (e) => openField(f, layer, e.latlng));
    },
  }).addTo(map);

  const strips = L.geoJSON(null, {
    style: stripStyle,
    onEachFeature: (f, layer) => {
      if (f.properties.antal_i_mark > 1) {
        layer.bindTooltip(f.properties.navn, { permanent: true, direction: "center", className: "marklabel strip" });
      }
    },
  }).addTo(map);
  strips.bringToBack();

  // Overlays (O2): parcels and notes can be shown or hidden next to fields and areas.
  const parcels = L.geoJSON(null, {
    style: (f) => ({
      color: f.properties.valgt ? "#c0392b" : "#999999", weight: 1.5, dashArray: "2 4", fill: false, interactive: false,
    }),
  });
  const noteLayer = L.geoJSON(null, {
    pointToLayer: (f, latlng) => L.circleMarker(latlng, {
      radius: 7, color: "#ffffff", weight: 2, fillColor: "#8e44ad", fillOpacity: 0.9,
    }),
    onEachFeature: (f, layer) => {
      const p = f.properties;
      const box = document.createElement("div");
      box.className = "popup";
      const head = document.createElement("strong");
      head.textContent = `${p.dato.split("-").reverse().join(".")} · ${p.sted}`;
      const text = document.createElement("div");
      text.textContent = p.tekst;
      box.append(head, text);
      if (p.foto) {
        const img = document.createElement("img");
        img.src = p.foto;
        img.alt = "Foto";
        img.className = "notefoto";
        img.loading = "lazy";
        box.append(img);
      }
      layer.bindPopup(box);
    },
  });
  fetch("/api/jordstykker").then((r) => r.json()).then((fc) => {
    parcels.addData(fc);
    el.dataset.matrikler = String(fc.features.length);
  });
  fetch(`/api/notater?saeson=${saeson}`).then((r) => r.json()).then((fc) => {
    noteLayer.addData(fc);
    noteLayer.addTo(map);
    el.dataset.notater = String(fc.features.length);
  });
  L.control.layers(layers.length > 1 ? bases : {}, {
    Matrikler: parcels, Marker: fields, "Områder": strips, Notater: noteLayer,
  }, { collapsed: true }).addTo(map);

  const msgBox = $("besked");
  function message(text, kind) {
    msgBox.textContent = text;
    msgBox.className = "mapmsg" + (kind ? " " + kind : "");
    msgBox.hidden = !text;
  }

  async function load(fit) {
    const [fr, sr] = await Promise.all([
      fetch(`/api/marker?saeson=${saeson}`), fetch(`/api/omraader?saeson=${saeson}`),
    ]);
    const fc = await fr.json();
    const sc = await sr.json();
    splitCounts = {};
    sc.features.forEach((s) => { splitCounts[s.properties.mark_id] = s.properties.antal_i_mark; });
    fields.clearLayers();
    fields.addData(fc);
    strips.clearLayers();
    strips.addData(sc);
    el.dataset.antal = String(fc.features.length);
    el.dataset.striber = String(sc.features.filter((s) => s.properties.antal_i_mark > 1).length);
    if (fit && fc.features.length) map.fitBounds(fields.getBounds(), { padding: [24, 24] });
  }

  async function send(method, url, body) {
    const r = await fetch(url, {
      method,
      headers: { "content-type": "application/json", "x-csrf-token": csrf },
      body: JSON.stringify(body),
    });
    return { status: r.status, data: await r.json().catch(() => ({})) };
  }

  let mode = null; // null | "ny" | "ret" | "del" | "flet"
  const busy = () => mode !== null;

  // --- popup on a field ---
  function button(text, onClick, cls = "secondary small") {
    const b = document.createElement("button");
    b.type = "button";
    b.className = cls;
    b.textContent = text;
    b.addEventListener("click", onClick);
    return b;
  }

  function link(text, href) {
    const a = document.createElement("a");
    a.className = "button secondary small";
    a.textContent = text;
    a.href = href;
    return a;
  }

  function openField(f, layer, latlng) {
    if (busy()) return;
    const box = document.createElement("div");
    box.className = "popup";
    const title = document.createElement("strong");
    title.textContent = `Mark ${f.properties.marknr}` + (f.properties.navn ? ` · ${f.properties.navn}` : "");
    const area = document.createElement("div");
    const n = splitCounts[f.id] || 1;
    area.textContent = `${fmt(f.properties.areal_ha)} ha` + (n > 1 ? ` · ${n} områder` : "");
    const actions = document.createElement("div");
    actions.className = "popup-actions";
    actions.append(
      button("Del mark", () => startSplit(f)),
      button("Ret grænse", () => startEdit(f, layer)),
    );
    if (n > 1) actions.append(button("Flet områder", () => startMerge(f)));
    // Work on the tapped area (O2): find it from the tapped point.
    const work = document.createElement("div");
    work.className = "popup-actions";
    const lat = latlng ? latlng.lat.toFixed(6) : "";
    const lon = latlng ? latlng.lng.toFixed(6) : "";
    work.append(
      link("Notat her", `/notater?aar=${saeson}&lat=${lat}&lon=${lon}`),
      link("Åbn mark", `/marker/${f.id}?saeson=${saeson}`),
    );
    box.append(title, area, work, actions);
    layer.unbindPopup();
    layer.bindPopup(box, { autoPan: true }).openPopup(latlng);
    if (latlng) {
      fetch(`/api/her?saeson=${saeson}&lat=${lat}&lon=${lon}`).then((r) => (r.ok ? r.json() : null)).then((h) => {
        if (!h) return;
        if (n > 1) title.textContent += ` · ${h.navn}`;
        work.prepend(link("Ny kørsel her", `/plan?aar=${saeson}&omraade=${h.omraade_id}`));
      });
    }
  }

  // --- draw a new field ---
  const newForm = $("ny-mark");
  let drawn = null;
  map.on("pm:create", (e) => {
    if (e.shape === "Line" && mode === "del") return onSplitLine(e.layer);
    if (e.shape !== "Polygon") return;
    if (drawn) map.removeLayer(drawn);
    drawn = e.layer;
    mode = "ny";
    newForm.hidden = false;
    newForm.elements.marknr.focus();
  });
  newForm.addEventListener("submit", (ev) => { ev.preventDefault(); saveNew(false); });
  newForm.querySelector('[data-action="fortryd-ny"]').addEventListener("click", cancelNew);

  function cancelNew() {
    if (drawn) map.removeLayer(drawn);
    drawn = null;
    newForm.reset();
    newForm.hidden = true;
    mode = null;
  }

  async function saveNew(confirmOverlap) {
    const body = {
      saeson, marknr: newForm.elements.marknr.value, navn: newForm.elements.navn.value,
      geometry: drawn.toGeoJSON().geometry, bekraeft_overlap: confirmOverlap,
    };
    const r = await send("POST", "/api/marker", body);
    if (r.status === 409 && r.data.overlap) {
      const list = r.data.overlap.map((o) => `mark ${o.marknr}: ${fmt(o.areal_ha)} ha (${o.procent} %)`).join("\n");
      if (window.confirm(`Den nye mark overlapper:\n${list}\n\nGem alligevel?`)) return saveNew(true);
      return;
    }
    if (r.status !== 201) { message(r.data.detail || "Marken kunne ikke gemmes.", "error"); return; }
    const nr = body.marknr;
    cancelNew();
    message(`Mark ${nr} er gemt: ${fmt(r.data.areal_ha)} ha.`);
    load(false);
  }

  // --- edit a boundary ---
  const editPanel = $("ret-panel");
  let editing = null;

  function startEdit(f, layer) {
    map.closePopup();
    mode = "ret";
    editing = { f, layer };
    layer.pm.enable({ allowSelfIntersection: false });
    editPanel.querySelector('[data-field="marknr"]').textContent = f.properties.marknr;
    editPanel.hidden = false;
  }

  function stopEdit() {
    if (editing) editing.layer.pm.disable();
    editing = null;
    editPanel.hidden = true;
    mode = null;
  }

  editPanel.querySelector('[data-action="fortryd-ret"]').addEventListener("click", () => { stopEdit(); load(false); });
  editPanel.querySelector('[data-action="gem-graense"]').addEventListener("click", async () => {
    const { f, layer } = editing;
    const r = await send("PUT", `/api/marker/${f.id}/geometri`, { saeson, geometry: layer.toGeoJSON().geometry });
    if (r.status !== 200) { message(r.data.detail || "Grænsen kunne ikke gemmes.", "error"); return; }
    stopEdit();
    const warnings = (r.data.advarsler || []).join(" ");
    message(`Mark ${f.properties.marknr}: ${fmt(r.data.areal_ha_foer)} ha → ${fmt(r.data.areal_ha)} ha. ${warnings}`.trim(),
            warnings ? "warn" : "");
    load(false);
  });

  // --- split with drawn lines ---
  const splitPanel = $("del-panel");
  const splitList = splitPanel.querySelector('[data-field="striber"]');
  const splitSave = splitPanel.querySelector('[data-action="gem-deling"]');
  const previewColors = ["#2f80ed", "#eb5757", "#27ae60", "#9b51e0", "#f2994a", "#56ccf2"];
  const preview = L.geoJSON(null, {
    interactive: false,
    style: (f) => ({ color: "#ffffff", weight: 2, fillColor: previewColors[f.properties.i % previewColors.length], fillOpacity: 0.45 }),
    onEachFeature: (f, layer) => layer.bindTooltip(`${f.properties.navn}\n${fmt(f.properties.areal_ha)} ha`, {
      permanent: true, direction: "center", className: "marklabel strip" }),
  }).addTo(map);
  let splitting = null;

  function startSplit(f) {
    map.closePopup();
    mode = "del";
    splitting = { f, lines: [] };
    splitPanel.querySelector('[data-field="marknr"]').textContent = f.properties.marknr;
    splitList.replaceChildren();
    splitSave.disabled = true;
    splitPanel.hidden = false;
    message("");
    drawLine();
  }

  function drawLine() {
    map.pm.enableDraw("Line", { snappable: true, snapDistance: 25, finishOn: "dblclick" });
  }

  async function onSplitLine(layer) {
    splitting.lines.push(layer);
    const r = await send("POST", `/api/marker/${splitting.f.id}/del`, {
      saeson, linjer: splitting.lines.map((l) => l.toGeoJSON().geometry),
    });
    if (r.status !== 200) {
      map.removeLayer(layer);
      splitting.lines.pop();
      message(r.data.detail || "Linjen kunne ikke bruges.", "error");
      return;
    }
    message("");
    preview.clearLayers();
    r.data.omraader.forEach((d, i) => preview.addData({
      type: "Feature", geometry: d.geometry, properties: { navn: d.navn, areal_ha: d.areal_ha, i },
    }));
    splitList.replaceChildren(...r.data.omraader.map((d) => {
      const li = document.createElement("li");
      li.textContent = `${d.navn}: ${fmt(d.areal_ha)} ha`;
      return li;
    }));
    splitSave.disabled = false;
  }

  function stopSplit() {
    map.pm.disableDraw();
    if (splitting) splitting.lines.forEach((l) => map.removeLayer(l));
    preview.clearLayers();
    splitting = null;
    splitPanel.hidden = true;
    mode = null;
  }

  splitPanel.querySelector('[data-action="mere"]').addEventListener("click", drawLine);
  splitPanel.querySelector('[data-action="fortryd-del"]').addEventListener("click", stopSplit);
  splitSave.addEventListener("click", async () => {
    const { f, lines } = splitting;
    const r = await send("POST", `/api/marker/${f.id}/del`, {
      saeson, linjer: lines.map((l) => l.toGeoJSON().geometry), gem: true,
    });
    if (r.status !== 200) { message(r.data.detail || "Delingen kunne ikke gemmes.", "error"); return; }
    stopSplit();
    message(`Mark ${f.properties.marknr} er delt: ` + r.data.omraader.map((d) => `${d.navn} ${fmt(d.areal_ha)} ha`).join(", ") + ".");
    load(false);
  });

  // --- merge strips ---
  const mergePanel = $("flet-panel");
  const mergeSave = mergePanel.querySelector('[data-action="gem-flet"]');
  const choosable = L.geoJSON(null, {
    style: () => ({ color: "#ffffff", weight: 2, fillColor: "#2f80ed", fillOpacity: 0.1 }),
    onEachFeature: (f, layer) => {
      layer.bindTooltip(f.properties.navn, { permanent: true, direction: "center", className: "marklabel strip" });
      layer.on("click", () => {
        const on = merging.chosen.has(f.id);
        on ? merging.chosen.delete(f.id) : merging.chosen.add(f.id);
        layer.setStyle({ fillOpacity: on ? 0.1 : 0.55 });
        mergeSave.disabled = merging.chosen.size < 2;
        mergePanel.querySelector('[data-field="valgt"]').textContent = String(merging.chosen.size);
      });
    },
  });
  let merging = null;

  async function startMerge(f) {
    map.closePopup();
    mode = "flet";
    merging = { f, chosen: new Set() };
    const sc = await (await fetch(`/api/omraader?saeson=${saeson}`)).json();
    choosable.clearLayers();
    choosable.addData({ type: "FeatureCollection", features: sc.features.filter((s) => s.properties.mark_id === f.id) });
    choosable.addTo(map);
    mergePanel.querySelector('[data-field="marknr"]').textContent = f.properties.marknr;
    mergePanel.querySelector('[data-field="valgt"]').textContent = "0";
    mergeSave.disabled = true;
    mergePanel.hidden = false;
  }

  function stopMerge() {
    choosable.clearLayers();
    map.removeLayer(choosable);
    merging = null;
    mergePanel.hidden = true;
    mode = null;
  }

  mergePanel.querySelector('[data-action="fortryd-flet"]').addEventListener("click", stopMerge);
  mergeSave.addEventListener("click", async () => {
    const { f, chosen } = merging;
    const r = await send("POST", `/api/marker/${f.id}/flet`, { saeson, omraader: [...chosen] });
    if (r.status !== 200) { message(r.data.detail || "Områderne kunne ikke flettes.", "error"); return; }
    stopMerge();
    message(`Mark ${f.properties.marknr}: ` + r.data.omraader.map((d) => `${d.navn} ${fmt(d.areal_ha)} ha`).join(", ") + ".");
    load(false);
  });

  load(!restored);
})();
