// Map page (T1.4): show the year's fields, draw new ones, edit boundaries.
// Talks to /api/marker with JSON and the session's CSRF token.
(() => {
  "use strict";
  const el = document.getElementById("kort");
  if (!el || !window.L) return;

  const aar = Number(el.dataset.aar);
  const layers = JSON.parse(el.dataset.layers);
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const fmt = (n) => Number(n).toLocaleString("da-DK", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  const map = L.map(el).setView([56.0, 10.5], 7);
  const bases = {};
  layers.forEach((l, i) => {
    // Tile servers (OpenStreetMap) want to know which site asks: send only our origin.
    const t = L.tileLayer(l.url, {
      maxZoom: l.maxZoom, attribution: l.attribution, referrerPolicy: "strict-origin-when-cross-origin",
    });
    bases[l.navn] = t;
    if (i === 0) t.addTo(map);
  });
  if (layers.length > 1) L.control.layers(bases, null, { collapsed: true }).addTo(map);

  try { map.pm.setLang("da"); } catch (e) { /* language not bundled: English */ }
  map.pm.addControls({
    position: "topleft", drawPolygon: true, drawMarker: false, drawCircleMarker: false,
    drawPolyline: false, drawRectangle: false, drawCircle: false, drawText: false,
    editMode: false, dragMode: false, cutPolygon: false, removalMode: false, rotateMode: false,
  });

  const style = { color: "#f2c94c", weight: 2, fillColor: "#f2c94c", fillOpacity: 0.15 };
  const fields = L.geoJSON(null, {
    style: () => style,
    onEachFeature: (f, layer) => {
      layer.bindTooltip(String(f.properties.marknr), { permanent: true, direction: "center", className: "marklabel" });
      layer.on("click", () => openField(f, layer));
    },
  }).addTo(map);

  const msgBox = document.getElementById("besked");
  function message(text, kind) {
    msgBox.textContent = text;
    msgBox.className = "mapmsg" + (kind ? " " + kind : "");
    msgBox.hidden = false;
  }

  async function load(fit) {
    const r = await fetch(`/api/marker?aar=${aar}`, { headers: { accept: "application/geo+json" } });
    const fc = await r.json();
    fields.clearLayers();
    fields.addData(fc);
    el.dataset.antal = String(fc.features.length);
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

  // --- draw a new field ---
  const newForm = document.getElementById("ny-mark");
  let drawn = null;
  map.on("pm:create", (e) => {
    if (drawn) map.removeLayer(drawn);
    drawn = e.layer;
    newForm.hidden = false;
    newForm.elements.marknr.focus();
  });
  newForm.addEventListener("submit", (ev) => { ev.preventDefault(); saveNew(false); });
  newForm.querySelector('[data-action="fortryd-ny"]').addEventListener("click", () => {
    if (drawn) map.removeLayer(drawn);
    drawn = null;
    newForm.reset();
    newForm.hidden = true;
  });

  async function saveNew(confirmOverlap) {
    const body = {
      aar, marknr: newForm.elements.marknr.value, navn: newForm.elements.navn.value,
      geometry: drawn.toGeoJSON().geometry, bekraeft_overlap: confirmOverlap,
    };
    const r = await send("POST", "/api/marker", body);
    if (r.status === 409 && r.data.overlap) {
      const list = r.data.overlap.map((o) => `mark ${o.marknr}: ${fmt(o.areal_ha)} ha (${o.procent} %)`).join("\n");
      if (window.confirm(`Den nye mark overlapper:\n${list}\n\nGem alligevel?`)) return saveNew(true);
      return;
    }
    if (r.status !== 201) { message(r.data.detail || "Marken kunne ikke gemmes.", "error"); return; }
    map.removeLayer(drawn);
    drawn = null;
    newForm.reset();
    newForm.hidden = true;
    message(`Mark ${body.marknr} er gemt: ${fmt(r.data.areal_ha)} ha.`);
    load(false);
  }

  // --- edit a boundary ---
  const editPanel = document.getElementById("ret-panel");
  let editing = null;

  function openField(f, layer) {
    if (editing || drawn) return;
    const box = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = `Mark ${f.properties.marknr}` + (f.properties.navn ? ` · ${f.properties.navn}` : "");
    const area = document.createElement("div");
    area.textContent = `${fmt(f.properties.areal_ha)} ha`;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "secondary small";
    btn.textContent = "Ret grænse";
    btn.addEventListener("click", () => startEdit(f, layer));
    box.append(title, area, btn);
    layer.bindPopup(box).openPopup();
  }

  function startEdit(f, layer) {
    map.closePopup();
    editing = { f, layer };
    layer.pm.enable({ allowSelfIntersection: false });
    editPanel.querySelector('[data-field="marknr"]').textContent = f.properties.marknr;
    editPanel.hidden = false;
  }

  function stopEdit() {
    if (editing) editing.layer.pm.disable();
    editing = null;
    editPanel.hidden = true;
  }

  editPanel.querySelector('[data-action="fortryd-ret"]').addEventListener("click", () => { stopEdit(); load(false); });
  editPanel.querySelector('[data-action="gem-graense"]').addEventListener("click", async () => {
    const { f, layer } = editing;
    const r = await send("PUT", `/api/marker/${f.id}/geometri`, { aar, geometry: layer.toGeoJSON().geometry });
    if (r.status !== 200) { message(r.data.detail || "Grænsen kunne ikke gemmes.", "error"); return; }
    stopEdit();
    const warnings = (r.data.advarsler || []).join(" ");
    message(`Mark ${f.properties.marknr}: ${fmt(r.data.areal_ha_foer)} ha → ${fmt(r.data.areal_ha)} ha. ${warnings}`.trim(),
            warnings ? "warn" : "");
    load(false);
  });

  load(true);
})();
