// Markgrænser and dyrkningsområder (PO 2026-12-13): one map page in two modes (data-tilstand).
// "graenser": the farm's physical fields; draw, adjust, rename, take from another year, remove,
//             or make one from a field block (clipped to the farm's own land).
// "omraader": the season's areas inside them; choose one or more, then split, join, delete or
//             rename; draw a new area on land that has none.
// Talks to the JSON API with the session's CSRF token. No inline scripts (CSP).
(() => {
  "use strict";
  const el = document.getElementById("kort");
  if (!el || !window.L) return;

  const G = el.dataset.tilstand === "graenser";
  const saeson = Number(el.dataset.saeson);
  const layersCfg = JSON.parse(el.dataset.layers);
  const colours = JSON.parse(el.dataset.colours || "{}"); // crop group -> colour
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const fmt = (n) => Number(n).toLocaleString("da-DK", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const $ = (id) => document.getElementById(id);

  // --- base map ---
  const view = JSON.parse(el.dataset.view || "null");
  const map = L.map(el);
  const restored = window.mrKortvisning.restore(map);
  if (restored) { /* the view from the last map or year */ }
  else if (view && view.bounds) map.fitBounds(view.bounds, { padding: [24, 24] });
  else if (view && view.center) map.setView(view.center, view.zoom);
  else map.setView([56.0, 10.5], 7);
  window.mrKortvisning.remember(map);
  const bases = {};
  layersCfg.forEach((l, i) => {
    // Tile servers (OpenStreetMap) want to know which site asks: send only our origin.
    const t = L.tileLayer(l.url, {
      maxZoom: l.maxZoom, attribution: l.attribution, referrerPolicy: "strict-origin-when-cross-origin",
    });
    bases[l.navn] = t;
    if (i === 0) t.addTo(map);
  });
  window.mrTegn.setup(map);

  // --- layers ---
  const BORDER = "#f2c94c";
  const CHOSEN = "#1d4ed8";
  // In the areas mode the markgrænser lie under the areas: a tap on free land picks the markgrænse.
  const boundaryStyle = () => ({ color: BORDER, weight: 2.5, fillColor: BORDER, fillOpacity: G ? 0.04 : 0.02 });
  const areaStyle = (f) => {
    const c = colours[f.properties.gruppe];
    return {
      color: "#ffffff", weight: 1, fillColor: c || "#9ca3af", fillOpacity: c ? (G ? 0.35 : 0.55) : 0.25,
      interactive: !G,
    };
  };

  map.createPane("blokke").style.zIndex = 350; // field blocks under everything else
  map.createPane("graenser").style.zIndex = G ? 410 : 390; // over the areas, or under them
  const top = map.createPane("valgt"); // the blue line round what is chosen: always on top
  top.style.zIndex = 450;
  top.style.pointerEvents = "none";
  const highlight = L.geoJSON(null, { pane: "valgt", interactive: false, style: () => ({ color: CHOSEN, weight: 4, fill: false }) }).addTo(map);
  const blocks = L.geoJSON(null, {
    pane: "blokke",
    interactive: G,
    style: () => ({ color: "#0e7490", weight: 1.5, fillOpacity: G ? 0.03 : 0, interactive: G }),
    onEachFeature: (f, layer) => { if (G) layer.on("click", (e) => { L.DomEvent.stopPropagation(e); pickBlock(f, layer); }); },
  });
  const areas = L.geoJSON(null, {
    interactive: !G,
    style: areaStyle,
    onEachFeature: (f, layer) => {
      if (G) return;
      layer.bindTooltip(f.properties.navn, { permanent: true, direction: "center", className: "marklabel strip" });
      layer.on("click", (e) => { L.DomEvent.stopPropagation(e); toggleArea(f, layer); });
    },
  }).addTo(map);
  const boundaries = L.geoJSON(null, {
    pane: "graenser",
    style: boundaryStyle,
    onEachFeature: (f, layer) => {
      if (!G) {
        layer.on("click", (e) => { L.DomEvent.stopPropagation(e); pickFree(f, layer); });
        return;
      }
      const p = f.properties;
      layer.bindTooltip(p.navn ? `${p.marknr} ${p.navn}` : String(p.marknr),
        { permanent: true, direction: "center", className: "marklabel" });
      layer.on("click", (e) => { L.DomEvent.stopPropagation(e); pickBoundary(f, layer); });
    },
  }).addTo(map);
  if (G) blocks.addTo(map);

  const parcels = L.geoJSON(null, {
    style: (f) => ({ color: f.properties.valgt ? "#c0392b" : "#999999", weight: 1, fill: false, interactive: false }),
  });
  const notes = L.geoJSON(null, {
    pointToLayer: (f, latlng) => L.circleMarker(latlng, { radius: 6, color: "#ffffff", weight: 2, fillColor: "#8e44ad", fillOpacity: 0.9 }),
    onEachFeature: (f, layer) => {
      const box = document.createElement("div");
      box.className = "popup";
      const head = document.createElement("strong");
      head.textContent = `${f.properties.dato.split("-").reverse().join(".")} · ${f.properties.sted}`;
      const text = document.createElement("div");
      text.textContent = f.properties.tekst;
      box.append(head, text);
      layer.bindPopup(box);
    },
  });
  fetch("/api/jordstykker").then((r) => r.json()).then((fc) => parcels.addData(fc));
  fetch(`/api/notater?saeson=${saeson}`).then((r) => r.json()).then((fc) => notes.addData(fc));
  fetch(`/api/markblokke?saeson=${saeson}`).then((r) => r.json()).then((fc) => {
    blocks.addData(fc);
    el.dataset.blokke = String(fc.features.length);
    if (fc.fejl && G) message(`Markblokke kunne ikke hentes: ${fc.fejl}`, "warn");
  });
  L.control.layers(layersCfg.length > 1 ? bases : {}, {
    Markgrænser: boundaries, "Dyrkningsområder": areas, Markblokke: blocks, Matrikler: parcels, Notater: notes,
  }, { collapsed: true }).addTo(map);

  // --- legend: what the colours mean, for the layers shown ---
  const legend = window.mrSignatur(map, []);
  let areaFeatures = [];
  function showLegend() {
    const on = (l) => map.hasLayer(l);
    legend.set([
      on(boundaries) && { label: "Markgrænse", colour: BORDER, kind: "linje" },
      { label: "Valgt", colour: CHOSEN, kind: "linje" },
      on(blocks) && { label: "Markblok (LBST)", colour: "#0e7490", kind: "linje" },
      ...(on(areas) ? window.mrSignatur.afgroeder(areaFeatures) : []),
      splitting && { label: "Forslag til deling", colour: previewColours[0] },
      on(parcels) && { label: "Jeres matrikel", colour: "#c0392b", kind: "linje" },
      on(parcels) && { label: "Anden matrikel", colour: "#999999", kind: "linje" },
      on(notes) && { label: "Notat", colour: "#8e44ad", kind: "prik" },
    ]);
  }
  map.on("overlayadd overlayremove", showLegend);

  // --- helpers ---
  const message = (text, kind) => window.mrBesked(text, kind); // the shared notifications (app.js)
  async function send(method, url, body) {
    const r = await fetch(url, {
      method, headers: { "content-type": "application/json", "x-csrf-token": csrf }, body: JSON.stringify(body),
    });
    return { status: r.status, data: await r.json().catch(() => ({})) };
  }
  function button(text, onClick, cls = "secondary") {
    const b = document.createElement("button");
    b.type = "button";
    b.className = cls;
    b.textContent = text;
    b.addEventListener("click", onClick);
    return b;
  }
  const warnings = (r) => (r.data.advarsler || []).join(" ");
  function done(r, text) {
    const w = warnings(r);
    message(`${text} ${w}`.trim(), w ? "warn" : "");
    load(false);
  }

  let mode = null; // null | "ny" | "blok" | "ret" | "del" | "navn"
  const panels = ["ny-panel", "navn-panel", "del-panel"].map($);
  let tool = null; // the drawing or editing in progress (tegn.js)
  // id: a panel, "tegner" (only the bar on the map) or null (the choice panel)
  function show(id) {
    panels.forEach((p) => { p.hidden = p.id !== id; });
    $("valg-panel").hidden = Boolean(id);
    if (id === "tegner") highlight.clearLayers(); // the bar's own handles show the shape
  }
  function idle() {
    mode = null;
    if (tool) tool.end();
    tool = null;
    show(null);
  }

  // --- choosing ---
  const info = $("valg-panel").querySelector("[data-field=valgt]");
  const actions = $("valg-panel").querySelector("[data-field=knapper]");
  let boundary = null; // { f, layer }: the one chosen markgrænse (or free land in "omraader")
  let block = null; // { f, layer } (graenser)
  const chosen = new Map(); // area id -> { f, layer } (omraader)
  const picked = new Map(); // markgrænse id -> { f, layer } (graenser: one or more)

  // the chosen things get a blue line in the top pane, so it is never hidden under a neighbour
  function mark() {
    highlight.clearLayers();
    const list = [...picked.values(), ...chosen.values(), boundary, block].filter(Boolean);
    new Set(list).forEach(({ f }) => highlight.addData(f));
  }
  function clearChoice() {
    if (block) blocks.resetStyle(block.layer);
    boundary = null;
    block = null;
    chosen.clear();
    picked.clear();
    render();
  }
  map.on("click", () => { if (!mode) clearChoice(); });

  function pickBoundary(f, layer) {
    if (mode) return;
    if (block) clearChoice();
    if (picked.has(f.id)) picked.delete(f.id); else picked.set(f.id, { f, layer });
    boundary = picked.size === 1 ? [...picked.values()][0] : null;
    render();
  }
  function pickBlock(f, layer) {
    if (mode) return;
    clearChoice();
    block = { f, layer };
    layer.setStyle({ weight: 3, fillOpacity: 0.15 });
    render();
  }
  function pickFree(f, layer) {
    if (mode) return;
    clearChoice();
    boundary = { f, layer };
    render();
  }
  function toggleArea(f, layer) {
    if (mode) return;
    if (boundary) clearChoice();
    if (chosen.has(f.id)) chosen.delete(f.id); else chosen.set(f.id, { f, layer });
    render();
  }

  function render() {
    mark();
    actions.replaceChildren();
    if (G && picked.size > 1) return renderBoundaries([...picked.values()].map((c) => c.f));
    if (G && boundary) return renderBoundary(boundary.f);
    if (G && block) return renderBlock(block.f);
    if (!G && boundary) return renderFree(boundary.f);
    if (!G && chosen.size) return renderAreas([...chosen.values()].map((c) => c.f));
    info.textContent = G
      ? "Tryk på en markgrænse for at rette den, eller på en markblok for at lave en markgrænse af den."
      : "Tryk på de dyrkningsområder, du vil arbejde med, eller på fri jord i en markgrænse for at oprette et område dér.";
  }

  function renderBoundary(f) {
    const p = f.properties;
    info.textContent = `Markgrænse ${p.marknr}` + (p.navn ? ` · ${p.navn}` : "") + ` · ${fmt(p.areal_ha)} ha`
      + ` · ${p.omraader} dyrkningsområde${p.omraader === 1 ? "" : "r"} (${fmt(p.dyrket_ha)} ha)`
      + (p.markblok ? ` · markblok ${p.markblok}` : "")
      + (p.siden < saeson ? ` · uændret siden ${p.siden}` : "");
    actions.append(button("Ret grænse", () => startEdit(boundary)), button("Del", startBoundarySplit),
      button("Omdøb", () => startRename()));
    // P16: can it be irrigated (water and equipment reach it); saved at once
    const water = document.createElement("label");
    water.className = "check";
    const tick = document.createElement("input");
    tick.type = "checkbox";
    tick.name = "kan_vandes";
    tick.checked = !!p.kan_vandes;
    water.append(tick, " Kan vandes");
    tick.addEventListener("change", async () => {
      const r = await send("PUT", `/api/marker/${f.id}/vanding`, { saeson, kan_vandes: tick.checked });
      if (r.status !== 200) { tick.checked = !tick.checked; return message(r.data.detail || "Det lykkedes ikke.", "error"); }
      p.kan_vandes = r.data.kan_vandes;
      message(`Markgrænse ${p.marknr} ${p.kan_vandes ? "kan vandes" : "kan ikke vandes"}.`);
    });
    actions.append(water);
    if (p.aar.length) {
      const pick = document.createElement("select");
      p.aar.forEach((y) => { const o = document.createElement("option"); o.value = y; o.textContent = y; pick.append(o); });
      const row = document.createElement("div");
      row.className = "actions";
      row.append(button("Brug grænsen fra", async () => {
        if (!confirm(`Sæt markgrænse ${p.marknr} til grænsen fra ${pick.value}?`)) return;
        const r = await send("POST", `/api/marker/${f.id}/fra-aar`, { saeson, fra: Number(pick.value) });
        if (r.status !== 200) return message(r.data.detail || "Det lykkedes ikke.", "error");
        done(r, `Markgrænse ${p.marknr} har grænsen fra ${pick.value}.`);
      }), pick);
      actions.append(row);
    }
    actions.append(button(`Fjern fra ${saeson}`, async () => {
      if (!confirm(`Fjern markgrænse ${p.marknr} fra ${saeson}? Dens dyrkningsområder og planlagte kørsler slettes. Andre år røres ikke.`)) return;
      const r = await send("POST", `/api/marker/${f.id}/fjern`, { saeson });
      if (r.status !== 200) return message(r.data.detail || "Markgrænsen kunne ikke fjernes.", "error");
      done(r, `Markgrænse ${p.marknr} er fjernet fra ${saeson}.`);
    }, "secondary danger"));
  }

  function renderBoundaries(list) {
    const ha = list.reduce((sum, f) => sum + f.properties.areal_ha, 0);
    info.textContent = `${list.length} markgrænser · ${fmt(ha)} ha: ` + list.map((f) => f.properties.marknr).join(", ")
      + ". Markgrænser, der rører hinanden, kan samles til én.";
    actions.append(button("Saml", async () => {
      const nrs = list.map((f) => f.properties.marknr).join(", ");
      if (!confirm(`Saml markgrænse ${nrs} til én? Den største beholder nummer og navn; de andre forlader ${saeson} (andre år røres ikke). Dyrkningsområderne flytter med.`)) return;
      const r = await send("POST", "/api/markgraenser/saml", { saeson, marker: list.map((f) => f.id) });
      if (r.status !== 200) return message(r.data.detail || "Markgrænserne kunne ikke samles.", "error");
      done(r, `${nrs} er samlet til markgrænse ${r.data.marknr} (${fmt(r.data.areal_ha)} ha).`);
    }, "primary"), button("Fravælg", clearChoice, "link"));
  }

  function renderBlock(f) {
    const p = f.properties;
    info.textContent = `Markblok ${p.markbloknr}` + (p.type ? ` · ${p.type}` : "") + ` · ${fmt(p.areal_ha)} ha`
      + (p.gb_areal_ha != null ? ` (støtteberettiget ${fmt(p.gb_areal_ha)} ha)` : "")
      + ". Blokken kan række ind over andres jord; en markgrænse af den får kun jeres del.";
    actions.append(button("Lav markgrænse af blokken", () => {
      mode = "blok";
      show("ny-panel");
      $("ny-panel").elements.marknr.focus();
    }));
  }

  function renderFree(f) {
    const p = f.properties;
    const free = Math.max(0, p.areal_ha - p.dyrket_ha);
    info.textContent = `Markgrænse ${p.marknr}` + (p.navn ? ` · ${p.navn}` : "") + ` · ${fmt(p.areal_ha)} ha`
      + (p.omraader ? ` · ${p.omraader} dyrkningsområde${p.omraader === 1 ? "" : "r"} · fri jord ${fmt(free)} ha`
        : " · intet dyrkningsområde endnu");
    actions.append(button(p.omraader ? "Opret dyrkningsområde på den fri jord" : "Opret dyrkningsområde (hele markgrænsen)", async () => {
      const r = await send("POST", `/api/marker/${f.id}/omraade`, { saeson });
      if (r.status !== 201) return message(r.data.detail || "Området kunne ikke oprettes.", "error");
      done(r, `${r.data.navn} er oprettet: ${fmt(r.data.areal_ha)} ha.`);
    }, "primary"), button("Fravælg", clearChoice, "link"));
  }

  function renderAreas(list) {
    const ha = list.reduce((s, f) => s + f.properties.areal_ha, 0);
    if (list.length === 1) {
      const p = list[0].properties;
      info.textContent = `${p.navn} · ${fmt(p.areal_ha)} ha` + (p.afgroede ? ` · ${p.afgroede}` : "")
        + ` · markgrænse ${p.marknr}` + (p.markgraense ? ` ${p.markgraense}` : "")
        + (p.indberetningsnr ? ` · fællesskema ${p.indberetningsnr}` : "");
    } else {
      info.textContent = `${list.length} dyrkningsområder · ${fmt(ha)} ha: ` + list.map((f) => f.properties.navn).join(", ");
    }
    actions.append(button("Del", startSplit));
    if (list.length > 1) actions.append(button("Saml", joinAreas));
    if (list.length === 1) actions.append(button("Ret område", () => startAreaEdit(list[0])), button("Omdøb", () => startRename()));
    actions.append(button("Slet", deleteAreas, "secondary danger"), button("Fravælg", clearChoice, "link"));
  }

  // --- load ---
  async function load(fit) {
    const [br, ar] = await Promise.all([
      fetch(`/api/markgraenser?saeson=${saeson}`), fetch(`/api/omraader?saeson=${saeson}`),
    ]);
    const bc = await br.json();
    const ac = await ar.json();
    boundary = null;
    block = null;
    chosen.clear();
    picked.clear();
    boundaries.clearLayers();
    boundaries.addData(bc);
    areas.clearLayers();
    areas.addData(ac);
    areaFeatures = ac.features;
    showLegend();
    if (G) boundaries.bringToFront();
    el.dataset.antal = String(bc.features.length);
    el.dataset.omraader = String(ac.features.length);
    render();
    if (fit && bc.features.length) map.fitBounds(boundaries.getBounds(), { padding: [24, 24] });
  }

  // --- draw something new ---
  const newForm = $("ny-panel");
  let drawn = null;
  $("valg-panel").querySelector('[data-action="tegn-ny"]').addEventListener("click", () => {
    if (mode) return;
    clearChoice();
    mode = "ny";
    show("tegner");
    tool = window.mrTegn.draw(map, "Polygon", {
      hint: G ? "Tegn markgrænsen: tryk for hvert hjørne, og tryk på det første punkt (eller Færdig) for at slutte."
        : "Tegn området inden for en markgrænse. Det skæres til, så det ikke overlapper andre områder.",
      onDone: (layer) => {
        tool = null;
        if (drawn) map.removeLayer(drawn);
        drawn = layer;
        show("ny-panel");
        newForm.elements[G ? "marknr" : "navn"].focus();
      },
      onCancel: () => { tool = null; idle(); },
    });
  });
  function cancelNew() {
    if (drawn) map.removeLayer(drawn);
    drawn = null;
    newForm.reset();
    idle();
  }
  newForm.querySelector('[data-action="fortryd"]').addEventListener("click", cancelNew);
  newForm.addEventListener("submit", (ev) => { ev.preventDefault(); saveNew(false); });

  async function saveNew(confirmOverlap) {
    const v = (n) => (newForm.elements[n] ? newForm.elements[n].value : "");
    let r;
    if (mode === "blok") {
      const b = block.f;
      r = await send("POST", `/api/markblokke/${b.id}/mark`, { saeson, marknr: v("marknr"), navn: v("navn") });
      if (r.status !== 201) return message(r.data.detail || "Markgrænsen kunne ikke laves.", "error");
      cancelNew();
      message(`Markgrænse ${v("marknr") || ""} er lavet af markblok ${b.properties.markbloknr}: ${fmt(r.data.areal_ha)} ha. ${r.data.besked || ""}`.trim());
      return load(false);
    }
    const geometry = drawn.toGeoJSON().geometry;
    if (G) {
      r = await send("POST", "/api/marker", { saeson, marknr: v("marknr"), navn: v("navn"), geometry, bekraeft_overlap: confirmOverlap });
      if (r.status === 409 && r.data.overlap) {
        const list = r.data.overlap.map((o) => `${o.marknr}: ${fmt(o.areal_ha)} ha (${o.procent} %)`).join("\n");
        if (confirm(`Den nye markgrænse overlapper:\n${list}\n\nGem alligevel?`)) return saveNew(true);
        return;
      }
      if (r.status !== 201) return message(r.data.detail || "Markgrænsen kunne ikke gemmes.", "error");
      const nr = v("marknr");
      cancelNew();
      message(`Markgrænse ${nr} er gemt: ${fmt(r.data.areal_ha)} ha.`);
    } else {
      r = await send("POST", "/api/omraader", { saeson, navn: v("navn"), geometry });
      if (r.status !== 201) return message(r.data.detail || "Området kunne ikke gemmes.", "error");
      cancelNew();
      message(`${r.data.navn} er gemt: ${fmt(r.data.areal_ha)} ha.`);
    }
    load(false);
  }

  // --- rename ---
  const nameForm = $("navn-panel");
  function startRename() {
    mode = "navn";
    if (G) {
      nameForm.elements.marknr.value = boundary.f.properties.marknr;
      nameForm.elements.navn.value = boundary.f.properties.navn || "";
    } else {
      const p = [...chosen.values()][0].f.properties;
      nameForm.elements.navn.value = p.navn;
      nameForm.elements.indberetningsnr.value = p.indberetningsnr || "";
    }
    show("navn-panel");
    nameForm.elements[G ? "marknr" : "navn"].focus();
  }
  nameForm.querySelector('[data-action="fortryd"]').addEventListener("click", idle);
  nameForm.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const el2 = nameForm.elements;
    const r = G
      ? await send("PUT", `/api/marker/${boundary.f.id}/navn`, { marknr: el2.marknr.value, navn: el2.navn.value })
      : await send("PUT", `/api/omraader/${[...chosen.keys()][0]}/navn`, { saeson, navn: el2.navn.value, indberetningsnr: el2.indberetningsnr.value });
    if (r.status !== 200) return message(r.data.detail || "Navnet kunne ikke gemmes.", "error");
    idle();
    message("Navnet er gemt.");
    load(false);
  });

  // --- adjust a boundary (the shared editing bar: undo, delete points, save, cancel) ---
  function startEdit(c) {
    const { f } = c;
    mode = "ret";
    show("tegner");
    tool = window.mrTegn.edit(map, c.layer, {
      hint: `Ret markgrænse ${f.properties.marknr}: træk i punkterne, og tryk på et midtpunkt for at tilføje et punkt.`,
      onSave: async (layer) => {
        const r = await send("PUT", `/api/marker/${f.id}/geometri`, { saeson, geometry: layer.toGeoJSON().geometry });
        if (r.status !== 200) return message(r.data.detail || "Grænsen kunne ikke gemmes.", "error");
        idle();
        done(r, `Markgrænse ${f.properties.marknr}: ${fmt(r.data.areal_ha_foer)} ha → ${fmt(r.data.areal_ha)} ha.`);
      },
      onCancel: () => { tool = null; idle(); load(false); },
    });
  }

  // --- areas: redraw one (the shared editing bar) ---
  function startAreaEdit(f) {
    const { layer } = chosen.get(f.id);
    mode = "ret";
    show("tegner");
    layer.unbindTooltip();
    tool = window.mrTegn.edit(map, layer, {
      hint: `Ret ${f.properties.navn}: træk i punkterne. Området holdes inden for markgrænsen og uden for de andre områder.`,
      onSave: async (l) => {
        const r = await send("PUT", `/api/omraader/${f.id}/geometri`, { saeson, geometry: l.toGeoJSON().geometry });
        if (r.status !== 200) return message(r.data.detail || "Området kunne ikke gemmes.", "error");
        idle();
        done(r, `${r.data.navn} er rettet: ${fmt(f.properties.areal_ha)} ha → ${fmt(r.data.areal_ha)} ha.`);
      },
      onCancel: () => { tool = null; idle(); load(false); },
    });
  }

  // --- areas: join, delete ---
  const chosenIds = () => [...chosen.keys()];
  const chosenNames = () => [...chosen.values()].map((c) => c.f.properties.navn).join(", ");
  async function joinAreas() {
    const names = chosenNames();
    const r = await send("POST", "/api/omraader/saml", { saeson, omraader: chosenIds() });
    if (r.status !== 200) return message(r.data.detail || "Områderne kunne ikke samles.", "error");
    done(r, `${names} er samlet til ${r.data.navn} (${fmt(r.data.areal_ha)} ha). Planlagte kørsler er bevaret.`);
  }
  async function deleteAreas() {
    const names = chosenNames();
    if (!confirm(`Slet ${names}? Jorden dyrkes så ikke i ${saeson}, og planlagte kørsler, der kun ligger dér, slettes. Markgrænsen bliver.`)) return;
    const r = await send("POST", "/api/omraader/slet", { saeson, omraader: chosenIds() });
    if (r.status !== 200) return message(r.data.detail || "Områderne kunne ikke slettes.", "error");
    done(r, `${names} er slettet.`);
  }

  // --- areas: split with drawn lines ---
  const splitPanel = $("del-panel");
  const splitList = splitPanel.querySelector('[data-field="striber"]');
  const splitSave = splitPanel.querySelector('[data-action="gem"]');
  const previewColours = ["#2f80ed", "#eb5757", "#27ae60", "#9b51e0", "#f2994a", "#56ccf2"];
  const preview = L.geoJSON(null, {
    interactive: false,
    style: (f) => ({ color: "#ffffff", weight: 2, fillColor: previewColours[f.properties.i % previewColours.length], fillOpacity: 0.5 }),
    onEachFeature: (f, layer) => layer.bindTooltip(`${f.properties.navn}\n${fmt(f.properties.areal_ha)} ha`,
      { permanent: true, direction: "center", className: "marklabel strip" }),
  }).addTo(map);
  let splitting = null;
  function startSplit() {
    mode = "del";
    splitting = { ids: chosenIds(), lines: [] };
    splitPanel.querySelector('[data-field="navn"]').textContent = chosenNames();
    openSplit();
  }
  // a markgrænse: the largest piece keeps the number, the others get new ones (1b, 1c …)
  function startBoundarySplit() {
    const p = boundary.f.properties;
    mode = "del";
    splitting = { mark: boundary.f.id, lines: [] };
    splitPanel.querySelector('[data-field="navn"]').textContent = `markgrænse ${p.marknr}` + (p.navn ? ` ${p.navn}` : "");
    openSplit();
  }
  function openSplit() {
    splitList.replaceChildren();
    splitSave.disabled = true;
    show("del-panel");
    showLegend();
    drawLine();
  }
  function drawLine() {
    if (tool) tool.end();
    tool = window.mrTegn.draw(map, "Line", {
      hint: "Tegn en linje fra kant til kant. Tryk for hvert knæk, og Færdig (eller dobbelttryk) for at slutte.",
      onDone: (layer) => { tool = null; onLine(layer); },
      onCancel: () => { tool = null; },
    });
  }
  const lineBody = (save) => ({
    saeson, linjer: splitting.lines.map((l) => l.toGeoJSON().geometry), gem: save,
    ...(splitting.mark ? { mark: splitting.mark } : { omraader: splitting.ids }),
  });
  const splitUrl = () => (splitting.mark ? "/api/markgraenser/del" : "/api/omraader/del");
  const pieces = (data) => (splitting.mark ? data.graenser : data.omraader);
  async function onLine(layer) {
    splitting.lines.push(layer);
    const r = await send("POST", splitUrl(), lineBody(false));
    if (r.status !== 200) {
      map.removeLayer(layer);
      splitting.lines.pop();
      return message(r.data.detail || "Linjen kunne ikke bruges.", "error");
    }
    preview.clearLayers();
    pieces(r.data).forEach((d, i) => preview.addData({ type: "Feature", geometry: d.geometry, properties: { navn: d.navn, areal_ha: d.areal_ha, i } }));
    splitList.replaceChildren(...pieces(r.data).map((d) => {
      const li = document.createElement("li");
      li.textContent = `${d.navn}: ${fmt(d.areal_ha)} ha`;
      return li;
    }));
    splitSave.disabled = false;
  }
  function stopSplit() {
    if (splitting) splitting.lines.forEach((l) => map.removeLayer(l));
    preview.clearLayers();
    splitting = null;
    idle();
    showLegend();
  }
  splitPanel.querySelector('[data-action="mere"]').addEventListener("click", drawLine);
  splitPanel.querySelector('[data-action="fortryd"]').addEventListener("click", stopSplit);
  splitSave.addEventListener("click", async () => {
    const r = await send("POST", splitUrl(), lineBody(true));
    if (r.status !== 200) return message(r.data.detail || "Delingen kunne ikke gemmes.", "error");
    const list = pieces(r.data);
    const what = splitting.mark ? "markgrænse " : "";
    stopSplit();
    done(r, "Delt: " + list.map((d) => `${what}${d.navn} ${fmt(d.areal_ha)} ha`).join(", ") + ".");
  });

  load(!restored);
})();
