// Planning page: tap cultivation areas to select them, then set a crop, plan field work with a date,
// split one area with a drawn line, or join areas or fields. No inline scripts (CSP).
(() => {
  "use strict";
  const el = document.getElementById("plankort");
  if (!el || !window.L) return;
  const aar = el.dataset.aar;
  const colours = JSON.parse(el.dataset.colours);
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const fmt = (n) => Number(n).toLocaleString("da-DK", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const $ = (id) => document.getElementById(id);
  const msg = $("planbesked");
  const KEEP = "plankort-view";

  function say(text, kind = "") {
    msg.hidden = false;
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

  // Reload with the same map view and a message (the plan list is rendered by the server).
  function reload(text) {
    sessionStorage.setItem(KEEP, JSON.stringify({ text })); // the map view is kept by mrKortvisning
    location.reload();
  }

  // --- map ---
  const layersCfg = JSON.parse(el.dataset.layers);
  const view = JSON.parse(el.dataset.view || "null");
  const map = L.map(el);
  const kept = JSON.parse(sessionStorage.getItem(KEEP) || "null");
  sessionStorage.removeItem(KEEP);
  if (kept && kept.text) say(kept.text);
  const restored = window.mrKortvisning.restore(map);
  if (restored) { /* the view from the last map or year */ }
  else if (view && view.bounds) map.fitBounds(view.bounds, { padding: [20, 20] });
  else if (view && view.center) map.setView(view.center, view.zoom);
  else map.setView([56.0, 10.5], 7);
  window.mrKortvisning.remember(map);
  const bases = {};
  layersCfg.forEach((l, i) => {
    const t = L.tileLayer(l.url, { maxZoom: l.maxZoom, attribution: l.attribution, referrerPolicy: "strict-origin-when-cross-origin" });
    bases[l.navn] = t;
    if (i === 0) t.addTo(map);
  });
  if (layersCfg.length > 1) L.control.layers(bases, null, { collapsed: true }).addTo(map);
  try { map.pm.setLang("da"); } catch (e) { /* English */ }
  map.pm.setGlobalOptions({ snappable: true, snapDistance: 25 });
  const labels = () => el.classList.toggle("labels-off", map.getZoom() < 15);
  map.on("zoomend", labels);
  labels();

  const areas = new Map(); // id -> { layer, p }
  const selected = new Set();
  const style = (p) => {
    const on = selected.has(p.id);
    return {
      color: on ? "#1e5bb8" : "#ffffff", weight: on ? 4 : 1.5,
      fillColor: colours[p.gruppe] || "#f2c94c", fillOpacity: p.gruppe ? 0.6 : 0.25,
    };
  };
  const layer = L.geoJSON(null, {
    style: (f) => style({ ...f.properties, id: f.id }),
    onEachFeature: (f, l) => {
      const p = { ...f.properties, id: f.id };
      areas.set(p.id, { layer: l, p });
      l.bindTooltip(p.antal_i_mark > 1 ? p.navn : String(p.marknr), { permanent: true, direction: "center", className: "marklabel" });
      l.on("click", () => { if (!splitting) toggle(p.id); });
    },
  }).addTo(map);

  fetch(`/api/omraader?saeson=${aar}`).then((r) => r.json()).then((fc) => {
    layer.addData(fc);
    if (!restored && layer.getLayers().length) map.fitBounds(layer.getBounds(), { padding: [20, 20] });
    el.dataset.antal = String(areas.size);
    refresh();
  });

  function toggle(id) {
    if (selected.has(id)) selected.delete(id); else selected.add(id);
    refresh();
  }

  function chosen() { return [...selected].map((id) => areas.get(id).p); }

  function refresh() {
    areas.forEach(({ layer: l, p }) => l.setStyle(style(p)));
    const c = chosen();
    const fields = new Set(c.map((p) => p.mark_id));
    $("planvalg").textContent = c.length
      ? `${c.length} ${c.length === 1 ? "område" : "områder"} valgt i ${fields.size} ${fields.size === 1 ? "mark" : "marker"} · ${fmt(c.reduce((s, p) => s + p.areal_ha, 0))} ha`
      : "Tryk på områder på kortet for at vælge dem.";
    document.querySelectorAll(".planbar [data-min], .planbar [data-exactly]").forEach((b) => {
      let ok = c.length >= Number(b.dataset.min || 0);
      if (b.dataset.exactly) ok = c.length === Number(b.dataset.exactly);
      if (b.dataset.action === "saml-omraader") ok = ok && fields.size === 1;
      if (b.dataset.action === "saml-marker") ok = ok && fields.size > 1;
      b.disabled = !ok;
    });
    el.dataset.valgt = String(c.length);
  }

  // --- panels ---
  const panels = document.querySelectorAll(".planpanel");
  function closePanels() {
    document.querySelectorAll(".planpanel").forEach((p) => { p.hidden = true; });
    stopSplit();
  }
  document.querySelectorAll('[data-action="luk"]').forEach((b) => b.addEventListener("click", closePanels));
  document.querySelector('[data-action="ryd"]').addEventListener("click", () => { selected.clear(); closePanels(); refresh(); });

  const work = $("panel-arbejde");
  const typeSel = work.querySelector("select[name=type]");
  const inputSel = work.querySelector("select[name=input_id]");
  const NEEDS = { goedskning: ["goedning"], kalkning: ["kalk"], sproejtning: ["middel"] };
  const TITLES = { jordbearbejdning: "Planlæg jordbearbejdning", goedskning: "Planlæg gødning", sproejtning: "Planlæg sprøjtning", hoest: "Planlæg høst" };
  function showFor(type, fixed) {
    work.querySelectorAll("[data-for]").forEach((n) => {
      const f = n.dataset.for;
      n.hidden = !((f === "andet" && !fixed) || f === type || (f === "input" && NEEDS[type]));
    });
    [...inputSel.options].forEach((o) => {
      o.hidden = Boolean(o.value) && !(NEEDS[type] || []).includes(o.dataset.type);
    });
    if (inputSel.selectedOptions[0]?.hidden) inputSel.value = "";
    work.querySelector('[data-field="titel"]').textContent = TITLES[type] && fixed ? TITLES[type] : "Planlæg arbejde";
  }
  typeSel.addEventListener("change", () => showFor(typeSel.value, false));
  inputSel.addEventListener("change", () => {
    work.querySelector('[data-field="enhed"]').textContent = inputSel.selectedOptions[0]?.dataset.unit ? `(${inputSel.selectedOptions[0].dataset.unit})` : "";
  });

  document.querySelectorAll(".planbar [data-panel]").forEach((b) => b.addEventListener("click", () => {
    closePanels();
    const panel = $("panel-" + b.dataset.panel);
    panel.hidden = false;
    if (b.dataset.panel === "arbejde") {
      const fixed = Boolean(b.dataset.type);
      typeSel.value = b.dataset.type || "andet";
      showFor(typeSel.value, fixed);
    }
    if (b.dataset.panel === "del") startSplit();
    panel.scrollIntoView({ block: "nearest" });
  }));

  $("panel-afgroede").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    const r = await send(`/api/plan/${aar}/afgroede`, { omraader: [...selected], kode: f.get("kode"), sort: f.get("sort"), efterafgroede: f.get("efterafgroede") });
    if (r.status !== 200) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
    reload(`Afgrøden er sat på ${r.data.omraader.join(", ")}.`);
  });

  work.addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(work);
    const body = { omraader: [...selected] };
    for (const k of ["type", "dato", "redskab", "dybde_cm", "input_id", "dosis", "note"]) body[k] = f.get(k);
    const r = await send(`/api/plan/${aar}/arbejde`, body);
    if (r.status !== 200) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
    reload(`${typeSel.selectedOptions[0].textContent} er planlagt (${r.data.antal} ${r.data.antal === 1 ? "mark" : "marker"}).`);
  });

  for (const [action, label] of [["saml-omraader", "samlet til ét område"], ["saml-marker", "samlet til én mark"]]) {
    document.querySelector(`[data-action="${action}"]`).addEventListener("click", async () => {
      const r = await send(`/api/plan/${aar}/${action}`, { omraader: [...selected] });
      if (r.status !== 200) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
      reload(`Områderne er ${label}` + (r.data.mark ? ` (mark ${r.data.mark}).` : ` (${r.data.omraade}).`));
    });
  }

  document.querySelectorAll("[data-slet]").forEach((b) => b.addEventListener("click", async () => {
    const r = await send(`/api/plan/arbejde/${b.dataset.slet}/slet`);
    if (r.status !== 200) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
    reload("Den planlagte opgave er slettet.");
  }));

  // --- split one area with a drawn line ---
  let splitting = null; // { id, lines: [], preview }
  const delPanel = $("panel-del");
  const saveSplit = delPanel.querySelector('[data-action="gem-deling"]');
  function startSplit() {
    const [p] = chosen();
    splitting = { id: p.id, lines: [], preview: L.layerGroup().addTo(map) };
    delPanel.querySelector('[data-field="navn"]').textContent = p.navn;
    delPanel.querySelector('[data-field="stykker"]').replaceChildren();
    saveSplit.disabled = true;
    map.fitBounds(areas.get(p.id).layer.getBounds(), { padding: [30, 30] });
    map.pm.enableDraw("Line", { snappable: true, snapDistance: 25 });
  }
  function stopSplit() {
    if (!splitting) return;
    map.pm.disableDraw();
    splitting.preview.remove();
    splitting.lines.forEach((l) => l.remove());
    splitting = null;
  }
  map.on("pm:create", async (e) => {
    if (!splitting) { e.layer.remove(); return; }
    splitting.lines.push(e.layer);
    const r = await send(`/api/plan/${aar}/del`, { omraade: splitting.id, linjer: splitting.lines.map((l) => l.toGeoJSON().geometry) });
    if (r.status !== 200) {
      say(r.data.detail || "Linjen deler ikke området.", "error");
      splitting.lines.pop().remove();
      map.pm.enableDraw("Line", { snappable: true, snapDistance: 25 });
      return;
    }
    msg.hidden = true;
    splitting.preview.clearLayers();
    const list = delPanel.querySelector('[data-field="stykker"]');
    list.replaceChildren();
    r.data.omraader.forEach((o) => {
      L.geoJSON(o.geometry, { style: { color: "#1e5bb8", weight: 2, dashArray: "6 4", fillOpacity: 0.1 }, interactive: false }).addTo(splitting.preview);
      list.append(Object.assign(document.createElement("li"), { textContent: `${o.navn}: ${fmt(o.areal_ha)} ha` }));
    });
    saveSplit.disabled = false;
  });
  saveSplit.addEventListener("click", async () => {
    const r = await send(`/api/plan/${aar}/del`, { omraade: splitting.id, linjer: splitting.lines.map((l) => l.toGeoJSON().geometry), gem: true });
    if (r.status !== 200) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
    reload(`Området er delt i ${r.data.omraader.map((o) => o.navn).join(", ")}.`);
  });

  // --- edit planned work, carry it out, correct or cancel done work ---
  const ret = $("panel-ret");
  const MODES = {
    ret: { titel: "Ret plan", knap: "Gem", url: "ret" },
    udfoer: { titel: "Udfør", knap: "Gem som udført", url: "udfoer" },
    rettelse: { titel: "Ret udført arbejde", knap: "Gem rettelse", url: "ret" },
    annuller: { titel: "Annullér", knap: "Annullér registreringen", url: "annuller" },
  };
  let editing = null; // { id, mode }
  const today = () => new Date().toISOString().slice(0, 10);

  async function openEdit(id, mode) {
    const r = await fetch(`/api/plan/arbejde/${id}`);
    const a = await r.json();
    if (r.status !== 200) { say(a.detail || "Opgaven findes ikke.", "error"); return; }
    closePanels();
    editing = { id, mode };
    const m = MODES[mode];
    ret.querySelector('[data-field="titel"]').textContent = m.titel;
    ret.querySelector('[data-field="hvad"]').textContent = a.label;
    ret.querySelector('[data-field="hvor"]').textContent = a.omraader;
    ret.querySelector('[data-field="knap"]').textContent = m.knap;
    ret.querySelectorAll("[data-mode]").forEach((n) => { n.hidden = !n.dataset.mode.split(" ").includes(mode); });
    ret.querySelectorAll("[data-for-type]").forEach((n) => { if (!n.hidden) n.hidden = n.dataset.forType !== a.type; });
    ret.elements.dato.value = mode === "udfoer" && a.dato > today() ? today() : a.dato;
    ret.elements.redskab.value = a.redskab || "";
    ret.elements.dybde_cm.value = a.dybde_cm ?? "";
    ret.elements.note.value = a.note || "";
    ret.elements.grund.value = "";
    ret.elements.grund.required = mode === "annuller";
    const doses = ret.querySelector('[data-field="doser"]');
    doses.replaceChildren(...a.doser.map((d) => {
      const label = document.createElement("label");
      label.textContent = `${d.navn} (${d.enhed}/ha)`;
      const input = Object.assign(document.createElement("input"), { name: `dose-${d.input_id}`, value: String(d.dosis), inputMode: "decimal" });
      input.dataset.inputId = d.input_id;
      label.append(input);
      return label;
    }));
    const list = ret.querySelector('[data-field="versioner"]');
    list.replaceChildren(...(a.versioner.length > 1 && mode !== "ret" ? a.versioner.map((v, i) => Object.assign(document.createElement("li"), {
      textContent: `${i === 0 ? "Nu" : "Før"}: dato ${v.dato}` + (v.registreret ? `, registreret ${v.registreret.slice(0, 16).replace("T", " ")}` : "") + (v.grund ? ` – ${v.grund}` : ""),
    })) : []));
    ret.hidden = false;
    ret.scrollIntoView({ block: "nearest" });
  }

  for (const [attr, mode] of [["udfoer", "udfoer"], ["ret", "ret"], ["rettelse", "rettelse"], ["annuller", "annuller"]]) {
    document.querySelectorAll(`[data-${attr}]`).forEach((b) => b.addEventListener("click", () => openEdit(b.dataset[attr], mode)));
  }

  ret.addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = ret.elements;
    const body = { dato: f.dato.value, redskab: f.redskab.value, dybde_cm: f.dybde_cm.value, note: f.note.value, grund: f.grund.value, doser: {} };
    ret.querySelectorAll("[data-input-id]").forEach((i) => { body.doser[i.dataset.inputId] = i.value; });
    const r = await send(`/api/plan/arbejde/${editing.id}/${MODES[editing.mode].url}`, body);
    if (r.status !== 200) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
    const done = { ret: "Planen er rettet.", udfoer: "Arbejdet er registreret som udført.", rettelse: "Rettelsen er gemt som en ny version.", annuller: "Registreringen er annulleret." };
    reload(done[editing.mode]);
  });

  el.plan = { areas, toggle, map }; // for the screenshot script
})();
