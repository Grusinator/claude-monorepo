// Planning page. Tap cultivation areas on the map to select them, then:
//  - "Kørsel": one form per kind of work (planned or done), on all of the areas or a drawn part
//  - "Afgrøde": set the crop
//  - "Opdeling": split one area with a line, join areas or fields (until the area is sown)
// The lists below have Udfør / Ret / Slet (planned) and Ret / Annullér (done).
// No inline scripts (CSP).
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
  const DETAIL_FIELDS = ["redskab", "dybde_cm", "vender_jord", "afgroede_kode", "sort", "udsaed_maengde",
    "udsaed_enhed", "parti", "raekkeafstand_cm", "formaal", "vand_l_ha", "maengde_t", "maengde_t_ha", "vand_pct", "metode",
    "halm_baller", "halm_t_balle", "halm_t", "halm_metode"];
  const LABELS = { jordbearbejdning: "Jordbearbejdning", goedskning: "Gødning", kalkning: "Kalk og andre midler", sproejtning: "Sprøjtning",
    saaning: "Såning", hoest: "Høst", andet: "Andet arbejde" };
  const FORM_OF = (type) => $(`form-${type}`) || $("form-andet");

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

  // Show the server's lists and areas after a change, without loading the page again (P11): the
  // scroll position, the map view and the chosen areas stay.
  // table: also the table of areas (not after an edit in it, which would take the field in use).
  let freshNo = 0;
  async function fresh(table) {
    const no = ++freshNo;
    const [page, fc] = await Promise.all([
      fetch(`/plan?aar=${aar}`).then((r) => r.text()),
      fetch(`/api/omraader?saeson=${aar}`).then((r) => r.json()),
    ]);
    if (no !== freshNo) return; // a later change is on its way
    const doc = new DOMParser().parseFromString(page, "text/html");
    if (!doc.getElementById("arbejde")) { location.reload(); return; } // logged out
    const y = window.scrollY;
    const box = document.querySelector("#omraader .tablewrap");
    const [top, left] = [box.scrollTop, box.scrollLeft];
    for (const id of ["arbejde", "afgroedetotal"]) $(id).replaceChildren(...doc.getElementById(id).childNodes);
    if (table) {
      $("saesonplan").tBodies[0].replaceWith(doc.getElementById("saesonplan").tBodies[0]);
      window.mrOmraadetabel($("saesonplan"), () => fresh(false));
    }
    document.querySelectorAll("#afgroedetotal [data-colour]").forEach((s) => { s.style.background = s.dataset.colour; });
    showAreas(fc);
    refresh();
    [box.scrollTop, box.scrollLeft] = [top, left];
    window.scrollTo(window.scrollX, y);
  }
  // The address loses ?gentag=, ?omraade= and the like, so a saved form does not open again.
  function reload(text) {
    history.replaceState(null, "", `/plan?aar=${aar}`);
    closePanels();
    say(text);
    window.mrOpdater.say(text);
    return fresh(true).catch(() => say(`${text} Listen kunne ikke opdateres; genindlæs siden.`, "error"));
  }

  // --- map ---
  const layersCfg = JSON.parse(el.dataset.layers);
  const view = JSON.parse(el.dataset.view || "null");
  const map = L.map(el);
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
  let drawing = null; // "del" (split an area) or "udsnit" (a part for a pass): taps on areas do nothing
  const layer = L.geoJSON(null, {
    style: (f) => style({ ...f.properties, id: f.id }),
    onEachFeature: (f, l) => {
      const p = { ...f.properties, id: f.id };
      areas.set(p.id, { layer: l, p });
      l.bindTooltip(p.antal_i_mark > 1 ? p.navn : String(p.marknr), { permanent: true, direction: "center", className: "marklabel" });
      l.on("click", () => { if (!drawing) toggle(p.id); });
    },
  }).addTo(map);

  function showAreas(fc) {
    layer.clearLayers();
    areas.clear();
    layer.addData(fc);
    [...selected].forEach((id) => { if (!areas.has(id)) selected.delete(id); }); // split or joined
    el.dataset.antal = String(areas.size);
  }

  fetch(`/api/omraader?saeson=${aar}`).then((r) => r.json()).then((fc) => {
    showAreas(fc);
    if (!restored && layer.getLayers().length) map.fitBounds(layer.getBounds(), { padding: [20, 20] });
    // "Ny kørsel her" from the map (O2): /plan?aar=…&omraade=<id> starts with that area chosen.
    // From the season plan (P5): several omraade=<id>, and koersel=<type> opens that form.
    const q = new URLSearchParams(location.search);
    const pre = q.getAll("omraade").map(Number).filter((id) => areas.has(id));
    pre.forEach((id) => selected.add(id));
    refresh();
    if (pre.length) {
      map.fitBounds(L.featureGroup(pre.map((id) => areas.get(id).layer)).getBounds(), { padding: [20, 20], maxZoom: 17 });
      const type = q.get("koersel");
      if (type && $(`form-${type}`)) openForm(type, "ny");
      else say(`${pre.map((id) => areas.get(id).p.navn).join(", ")} er valgt. Vælg arbejdet under Kørsel.`);
    }
    fromUrl();
  });

  function toggle(id) {
    if (selected.has(id)) selected.delete(id);
    else {
      selected.add(id);
      window.mrVisRaekke(document.querySelector(`#saesonplan tr[data-omraade="${id}"]`));
    }
    refresh();
  }

  // --- the table of areas: the same choice as on the map ---
  const tableRows = () => [...document.querySelectorAll("#saesonplan tr[data-omraade]")];
  const idOf = (tr) => Number(tr.dataset.omraade);
  $("omraader").addEventListener("change", (e) => {
    if (e.target.name !== "valgt") return;
    const id = idOf(e.target.closest("tr"));
    if (e.target.checked && areas.has(id)) selected.add(id); else selected.delete(id);
    refresh();
  });
  $("omraader").addEventListener("click", (e) => {
    const link = e.target.closest('a[href*="vis="]'); // a pass: open it here
    if (link && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
      e.preventDefault();
      const id = new URL(link.href).searchParams.get("vis");
      openEdit(id, "ret");
      return;
    }
    const tr = e.target.closest("tr[data-omraade]");
    if (!tr || drawing || !areas.has(idOf(tr)) || e.target.closest("a, button, input, select, label, .soegeliste")) return;
    if (selected.has(idOf(tr))) selected.delete(idOf(tr)); else selected.add(idOf(tr));
    refresh();
  });
  window.mrOmraadetabel($("saesonplan"), () => fresh(false));
  $("vaelgalle").addEventListener("click", () => {
    const all = selected.size === areas.size;
    selected.clear();
    if (!all) areas.forEach((_, id) => selected.add(id));
    refresh();
  });
  const query = () => new URLSearchParams([["aar", aar], ...[...selected].map((id) => ["omraade", id])]);
  $("skabelon").addEventListener("click", () => location.assign(`/plan/skabelon?${query()}`));
  $("kopier").addEventListener("click", () => location.assign(`/plan/kopier?${query()}`));

  // --- fold the map (the same choice as the map panel on the other pages) ---
  const FOLD = "mr-kort-skjult";
  function fold(hide) {
    el.closest(".split").classList.toggle("kort-skjult", hide);
    $("kortknap").textContent = hide ? "Vis kort" : "Skjul kort";
    $("kortknap").setAttribute("aria-expanded", String(!hide));
    if (!hide) map.invalidateSize();
  }
  $("kortknap").addEventListener("click", () => {
    const hide = !el.closest(".split").classList.contains("kort-skjult");
    try { localStorage.setItem(FOLD, hide ? "1" : ""); } catch (e) { /* not remembered */ }
    fold(hide);
  });
  try { if (localStorage.getItem(FOLD)) fold(true); } catch (e) { /* shown */ }
  const chosen = () => [...selected].map((id) => areas.get(id).p);
  const haOf = (ps) => ps.reduce((s, p) => s + p.areal_ha, 0);

  function refresh() {
    areas.forEach(({ layer: l, p }) => l.setStyle(style(p)));
    const c = chosen();
    const fields = new Set(c.map((p) => p.mark_id));
    tableRows().forEach((tr) => {
      const on = selected.has(idOf(tr));
      tr.classList.toggle("valgt", on);
      tr.querySelector('[name="valgt"]').checked = on;
    });
    $("vaelgalle").textContent = areas.size && selected.size === areas.size ? "Fravælg alle" : "Vælg alle";
    $("planvalg").textContent = c.length
      ? `${c.length} ${c.length === 1 ? "område" : "områder"} valgt i ${fields.size} ${fields.size === 1 ? "mark" : "marker"} · ${fmt(haOf(c))} ha`
      : "Vælg områder på kortet eller i tabellen.";
    document.querySelectorAll(".planbar [data-min], .planbar [data-exactly]").forEach((b) => {
      let ok = c.length >= Number(b.dataset.min || 0);
      if (b.dataset.exactly) ok = c.length === Number(b.dataset.exactly);
      if (b.dataset.action === "saml-omraader") ok = ok && fields.size === 1;
      if (b.dataset.action === "saml-marker") ok = ok && fields.size > 1;
      if (b.tagName === "DETAILS") { b.classList.toggle("disabled", !ok); if (!ok) b.open = false; }
      else b.disabled = !ok;
    });
    el.dataset.valgt = String(c.length);
  }

  // Dropdowns: only one open, closed after a choice, and not openable while disabled.
  const dropdowns = document.querySelectorAll(".planbar details.dropdown");
  dropdowns.forEach((d) => d.addEventListener("toggle", () => {
    if (d.open && d.classList.contains("disabled")) { d.open = false; return; }
    if (d.open) dropdowns.forEach((o) => { if (o !== d) o.open = false; });
  }));
  const closeDropdowns = () => dropdowns.forEach((d) => { d.open = false; });

  // --- panels ---
  let planned = null; // the planned part of a pass being edited, shown on the map
  let trackLine = null; // its GPS track, if it has one
  function closePanels() {
    document.querySelectorAll(".planpanel").forEach((p) => { p.hidden = true; });
    if (planned) { planned.remove(); planned = null; }
    if (trackLine) { trackLine.remove(); trackLine = null; }
    stopSlicer();
    stopSplit();
  }
  document.querySelectorAll('[data-action="luk"]').forEach((b) => b.addEventListener("click", closePanels));
  document.querySelector('[data-action="ryd"]').addEventListener("click", () => { selected.clear(); closePanels(); refresh(); });

  // "Her" (D8): select the area at the phone's position.
  document.querySelector('[data-action="her"]').addEventListener("click", () => {
    if (!("geolocation" in navigator)) { say("Telefonen kan ikke give en position.", "error"); return; }
    say("Finder position …");
    navigator.geolocation.getCurrentPosition(async (pos) => {
      const { latitude: lat, longitude: lon } = pos.coords;
      const r = await fetch(`/api/her?saeson=${aar}&lat=${lat}&lon=${lon}`);
      const data = await r.json().catch(() => ({}));
      if (!r.ok || !areas.has(data.omraade_id)) { say(data.fejl || "Ingen område her.", "error"); return; }
      selected.add(data.omraade_id);
      refresh();
      map.fitBounds(areas.get(data.omraade_id).layer.getBounds(), { padding: [20, 20], maxZoom: 17 });
      say(`Du står i ${data.navn} (± ${Math.round(pos.coords.accuracy)} m). Området er valgt.`);
    }, (err) => say(err.code === 1 ? "Position er ikke tilladt i browseren." : "Ingen position lige nu.", "error"),
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 });
  });

  // --- a pass: one form per kind of work ---
  let editing = null; // { form, mode: "ny" | "ret" | "udfoer" | "rettelse", id, areaIds, type }
  const today = () => new Date().toISOString().slice(0, 10);
  const field = (form, name) => form.querySelector(`[data-field="${name}"]`);

  function openForm(type, mode, data) {
    closePanels();
    closeDropdowns();
    const form = FORM_OF(type);
    form.reset();
    const areaIds = data ? data.omraade_ids : [...selected];
    editing = { form, mode, id: data && data.id, areaIds, type, areaHa: data ? data.areal_ha : null };
    const titles = { ny: LABELS[form.dataset.type], ret: `Ret plan: ${data && data.label}`, udfoer: `Udfør: ${data && data.label}`, rettelse: `Ret udført: ${data && data.label}` };
    field(form, "titel").textContent = titles[mode];
    field(form, "hvor-tekst").textContent = data ? data.omraader : `${chosen().length} områder · ${fmt(haOf(chosen()))} ha`;
    field(form, "status").hidden = mode !== "ny";
    form.querySelector('[data-hvor="behold"]').hidden = mode === "ny";
    form.querySelector(`input[name=hvor][value="${mode === "ny" ? "hele" : "behold"}"]`).checked = true;
    // A pass on a part: the planned part is shown, kept as it is, and is where slicing starts.
    const keep = form.querySelector('[data-hvor="behold"]');
    keep.lastChild.textContent = data && data.spor ? ` Som kørt (GPS-spor, ${fmt(data.areal_ha)} ha)`
      : data && data.del_af_omraade ? ` Som planlagt: kun en del (${fmt(data.areal_ha)} ha)` : " Som nu";
    if (data && data.spor) { // the GPS track behind the surface
      trackLine = L.geoJSON(data.spor, { interactive: false, style: { color: "#c0392b", weight: 2 } }).addTo(map);
    }
    if (data && data.del_af_omraade) {
      planned = L.geoJSON(data.flade, { interactive: false, style: { color: "#e67e22", weight: 3, fillColor: "#e67e22", fillOpacity: 0.35 } }).addTo(map);
      editing.flade = data.flade;
    }
    field(form, "hele-tekst").textContent = mode === "ny" ? "Hele de valgte områder" : "Hele områderne";
    field(form, "udsnit").hidden = true;
    field(form, "grund").hidden = mode !== "rettelse";
    field(form, "rettelse-tekst").hidden = mode !== "rettelse";
    field(form, "knap").textContent = { ny: "Gem", ret: "Gem", udfoer: "Gem som udført", rettelse: "Gem rettelse" }[mode];
    form.elements.dato.value = mode === "udfoer" ? (data.dato > today() ? today() : data.dato) : (data ? data.dato : "");
    form.elements.dato_til.value = mode === "ret" ? data.dato_til || "" : ""; // only planned work has a period
    field(form, "senest").hidden = mode === "udfoer" || mode === "rettelse";
    if (form.elements.type && data) form.elements.type.value = data.type;
    if (form.dataset.type === "saaning") seedCrop(form);
    if (data) fill(form, data);
    const versions = field(form, "versioner");
    versions.replaceChildren(...((data && data.versioner.length > 1 && mode !== "ret") ? data.versioner.map((v, i) => Object.assign(document.createElement("li"), {
      textContent: `${i === 0 ? "Nu" : "Før"}: dato ${v.dato}` + (v.registreret ? `, registreret ${v.registreret.slice(0, 16).replace("T", " ")}` : "") + (v.grund ? ` – ${v.grund}` : ""),
    })) : []));
    nutrients(form);
    form.hidden = false;
    form.scrollIntoView({ block: "nearest" });
  }

  // A sowing takes its crop from the seed (U7): only the seed's codes can be chosen, the default
  // first. An old sowing without seed keeps its own code.
  function seedCrop(form, oldCode) {
    const f = form.elements;
    const opt = f.input_id.selectedOptions[0];
    const seed = opt && opt.value ? opt.dataset : null;
    const own = seed ? seed.kode.split(" ").filter(Boolean) : [];
    const codes = own.length ? own : oldCode ? [String(oldCode)] : [];
    const all = [...$("panel-afgroede").elements.kode.options];
    const name = (code) => (all.find((o) => o.value === code) || { text: code }).text;
    f.afgroede_kode.replaceChildren(...(codes.length ? codes.map((c) => new Option(name(c), c)) : [new Option("– følger såsæden –", "")]));
    f.afgroede_kode.value = codes[0] || "";
    f.sort.value = (seed && seed.sort) || "";
    f.sort.readOnly = Boolean(seed && seed.sort);
    field(form, "saa-afgroede").textContent = seed && seed.efter
      ? "Såsæden er efterafgrøde eller udlæg: hovedafgrøden på områderne ændres ikke."
      : "Afgrøden sættes på områderne, når såningen gemmes. Når den er udført, ligger opdelingen fast.";
  }

  // The work of a pass (details, machine, dose, note) into a form.
  function fill(form, data) {
    form.elements.note.value = data.note || "";
    if (form.dataset.type === "saaning") { // the seed first: it decides the codes
      if (data.doser && data.doser.length) form.elements.input_id.value = String(data.doser[0].input_id);
      seedCrop(form, (data.felter || {}).afgroede_kode);
    }
    for (const [k, v] of Object.entries(data.felter || {})) {
      const input = form.elements[k];
      if (!input || v === null || v === undefined) continue;
      if (input.type === "checkbox") input.checked = Boolean(v); else input.value = String(v);
    }
    if (form.elements.redskab_id) form.elements.redskab_id.value = data.redskab_id ? String(data.redskab_id) : "";
    if (data.doser && data.doser.length && form.elements.input_id) {
      form.elements.input_id.value = String(data.doser[0].input_id);
      form.elements.dosis.value = String(data.doser[0].dosis);
      form.elements.maengde_type.value = "pr_ha";
    }
  }

  // "Gentag" (D6, from I dag): a new pass on the same areas (those still there) with the same
  // work, dated today and marked done; the surface is the whole areas, not the old track.
  function repeat(data) {
    selected.clear();
    data.omraade_ids.filter((id) => areas.has(id)).forEach((id) => selected.add(id));
    refresh();
    if (!selected.size) { say("Områderne findes ikke længere. Vælg dem på kortet.", "error"); return; }
    openForm(data.type, "ny");
    const form = editing.form;
    fill(form, data);
    field(form, "titel").textContent = `Gentag: ${data.label}`;
    form.elements.dato.value = today();
    form.querySelector('input[name=status][value="udfoert"]').checked = true;
    nutrients(form);
    const missing = data.omraade_ids.length - selected.size;
    if (missing) say(`${missing} af områderne findes ikke længere og er ikke valgt.`);
  }

  // Links from I dag: ?udfoer=<id> registers a planned pass as done, ?gentag=<id> repeats one.
  function fromUrl() {
    const q = new URLSearchParams(location.search);
    const [mode, id] = q.get("udfoer") ? ["udfoer", q.get("udfoer")] : q.get("gentag") ? ["gentag", q.get("gentag")] : [];
    if (!id) return;
    fetch(`/api/plan/arbejde/${id}`).then((r) => (r.ok ? r.json() : null)).then((data) => {
      if (!data || !data.id) { say("Kørslen findes ikke.", "error"); return; }
      if (mode === "gentag") repeat(data);
      else if (data.status === "planlagt") openForm(data.type, "udfoer", data);
      else say("Kørslen er allerede udført.");
    });
  }

  document.querySelectorAll("[data-koersel]").forEach((b) => b.addEventListener("click", () => openForm(b.dataset.koersel, "ny")));

  async function openEdit(id, mode) {
    const r = await fetch(`/api/plan/arbejde/${id}`);
    const data = await r.json();
    if (r.status !== 200) { say(data.detail || "Opgaven findes ikke.", "error"); return; }
    openForm(data.type, mode, data);
  }
  // ?vis=<id> (from Drift's log): open that pass, planned to edit, done to correct (its track shown)
  const shown = new URLSearchParams(location.search).get("vis");
  if (shown) {
    fetch(`/api/plan/arbejde/${shown}`).then((r) => r.json()).then((data) => {
      if (data && data.id) openForm(data.type, data.status === "planlagt" ? "ret" : "rettelse", data);
    });
  }
  // The lists are replaced after each change, so their buttons are handled here.
  $("arbejde").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.udfoer) openEdit(b.dataset.udfoer, "udfoer");
    else if (b.dataset.ret) openEdit(b.dataset.ret, "ret");
    else if (b.dataset.rettelse) openEdit(b.dataset.rettelse, "rettelse");
    else if (b.dataset.slet) remove(b.dataset.slet);
    else if (b.dataset.annuller) askCancel(b.dataset.annuller);
  });

  // The amount shown three ways while typing: per ha, in total and kg N/P/K per ha, from the area
  // the pass covers (the chosen areas, or the chosen pieces). The server works it out again.
  function currentArea() {
    if (slicer && slicer.chosen.size) return [...slicer.chosen].reduce((s, i) => s + slicer.pieces[i].areal_ha, 0);
    if (editing && editing.mode !== "ny") return editing.areaHa || 0;
    return haOf(chosen());
  }
  function nutrients(form) {
    const out = field(form, "naering");
    if (!out || !form.elements.input_id) return;
    const opt = form.elements.input_id.selectedOptions[0];
    const kind = form.elements.maengde_type ? form.elements.maengde_type.value : "pr_ha";
    const unit = (opt && opt.dataset.unit) || "";
    const seed = form.dataset.type === "saaning";
    const tkv = opt ? Number(opt.dataset.tkv || 0) : 0;
    if (seed) {
      // an old sowing without seed has the old fields (amount and unit)
      const withSeed = Boolean(opt && opt.value) || !editing || editing.mode === "ny";
      form.querySelectorAll('[data-field="udsaed-uden"]').forEach((x) => { x.hidden = withSeed; });
      field(form, "froe-maengde").hidden = field(form, "froe-dosis").hidden = !withSeed;
    }
    field(form, "maengde-tekst").textContent = { pr_ha: "Pr. ha", i_alt: "I alt", kg_n: "kg N pr. ha", froe_m2: "Frø pr. m²" }[kind];
    field(form, "enhed").textContent = kind === "kg_n" || kind === "froe_m2" ? "" : unit ? `(${unit}${kind === "pr_ha" ? "/ha" : ""})` : "";
    const value = Number(String(form.elements.dosis.value).replace(",", "."));
    const area = currentArea();
    if (!opt || !opt.value || !value) { out.textContent = ""; return; }
    const kgPerUnit = Number(opt.dataset.vaegt || 0) || Number(opt.dataset.kg);
    const perUnit = (pct) => kgPerUnit * Number(opt.dataset[pct]) / 100; // kg nutrient in one unit
    let dose = value;
    if (kind === "i_alt") dose = area ? value / area : 0;
    if (kind === "kg_n") dose = perUnit("n") ? value / perUnit("n") : 0;
    if (kind === "froe_m2") dose = tkv ? value * tkv / 100 : 0; // kg/ha = frø/m² × TKV / 100
    if (kind === "froe_m2" && !tkv) { out.textContent = "Såsæden har ingen tusindkornsvægt. Angiv den under Såsæd, eller brug kg pr. ha."; out.classList.add("warn"); return; }
    const total = dose * area;
    const parts = [`${fmt(dose)} ${unit}/ha`, `${fmt(total)} ${unit} i alt på ${fmt(area)} ha`];
    if (seed && tkv) parts.push(`${Math.round(dose * 100 / tkv)} frø/m²`);
    if (opt.dataset.konc && kgPerUnit) parts.push(`${fmt(dose * kgPerUnit * Number(opt.dataset.konc) / 100)} kg ${opt.dataset.af} pr. ha`);
    if (kgPerUnit && (perUnit("n") || perUnit("p") || perUnit("k"))) {
      parts.push(`${fmt(dose * perUnit("n"))} kg N, ${fmt(dose * perUnit("p"))} kg P, ${fmt(dose * perUnit("k"))} kg K pr. ha`);
    }
    const stock = Number(opt.dataset.lager);
    const left = stock - total;
    out.textContent = "= " + parts.join(" · ") + ` · lager ${fmt(stock)} ${unit}` + (left < 0 ? ` (mangler ${fmt(-left)} ${unit})` : "");
    out.classList.toggle("warn", left < 0);
  }
  document.querySelectorAll("form.koersel").forEach((form) => {
    form.addEventListener("input", () => nutrients(form));
    if (form.dataset.type === "saaning" && form.elements.input_id) {
      form.elements.input_id.addEventListener("change", () => seedCrop(form));
    }
    if (form.elements.redskab_id) {
      form.elements.redskab_id.addEventListener("change", () => {
        const opt = form.elements.redskab_id.selectedOptions[0];
        if (!opt || !opt.value) return;
        if (form.elements.dybde_cm && opt.dataset.dybde !== "") form.elements.dybde_cm.value = opt.dataset.dybde;
        if (form.elements.vender_jord && opt.dataset.vender) form.elements.vender_jord.checked = opt.dataset.vender === "ja";
      });
    }
    if (form.elements.redskab) {
      form.elements.redskab.addEventListener("change", () => {
        form.elements.vender_jord.checked = /plov/i.test(form.elements.redskab.value);
      });
    }
    form.querySelectorAll("input[name=hvor]").forEach((radio) => radio.addEventListener("change", () => {
      if (form.elements.hvor.value === "del") startSlicer(form); else { stopSlicer(); field(form, "udsnit").hidden = true; }
    }));
    form.querySelector('[data-action="ny-linje"]').addEventListener("click", () => map.pm.enableDraw("Line", { snappable: true, snapDistance: 25 }));
    form.addEventListener("submit", (e) => { e.preventDefault(); submitPass(form); });
  });

  // --- "Kun en del": a temporary copy of the areas, cut with lines; tap the pieces to use ---
  let slicer = null; // { form, lines: [], pieces: [{ geometry, areal_ha, layer }], chosen: Set, group }
  async function startSlicer(form) {
    stopSlicer();
    drawing = "udsnit";
    slicer = { form, lines: [], pieces: [], chosen: new Set(), group: L.layerGroup().addTo(map) };
    field(form, "udsnit").hidden = false;
    await loadPieces();
    if (slicer && slicer.group.getLayers().length) map.fitBounds(L.featureGroup(slicer.group.getLayers()).getBounds(), { padding: [30, 30] });
    map.pm.enableDraw("Line", { snappable: true, snapDistance: 25 });
  }
  function stopSlicer() {
    if (!slicer) return;
    map.pm.disableDraw();
    slicer.group.remove();
    slicer.lines.forEach((l) => l.remove());
    slicer = null;
    drawing = null;
  }
  async function loadPieces() {
    const r = await send(`/api/plan/${aar}/udsnit`, {
      omraader: editing.areaIds, linjer: slicer.lines.map((l) => l.toGeoJSON().geometry), flade: editing.flade || null,
    });
    if (r.status !== 200) {
      say(r.data.detail || "Linjen deler ikke området.", "error");
      if (slicer.lines.length) slicer.lines.pop().remove();
      return;
    }
    msg.hidden = true;
    slicer.group.clearLayers();
    slicer.chosen.clear();
    slicer.pieces = r.data.stykker.map((s, i) => {
      const l = L.geoJSON(s.geometry, { style: { color: "#e67e22", weight: 2, dashArray: "6 4", fillColor: "#e67e22", fillOpacity: 0.08 } });
      l.on("click", () => {
        if (slicer.chosen.has(i)) slicer.chosen.delete(i); else slicer.chosen.add(i);
        showPieces();
      });
      l.addTo(slicer.group);
      if (s.planlagt) slicer.chosen.add(i);
      return { ...s, layer: l };
    });
    if (planned) { planned.remove(); planned = null; }
    showPieces();
  }
  function showPieces() {
    slicer.pieces.forEach((s, i) => s.layer.setStyle({ fillOpacity: slicer.chosen.has(i) ? 0.55 : 0.08, weight: slicer.chosen.has(i) ? 3 : 2 }));
    const ha = [...slicer.chosen].reduce((sum, i) => sum + slicer.pieces[i].areal_ha, 0);
    nutrients(slicer.form);
    field(slicer.form, "udsnit-valgt").textContent = slicer.chosen.size
      ? `${slicer.chosen.size} af ${slicer.pieces.length} stykker valgt · ${fmt(ha)} ha`
      : (slicer.pieces.length > 1 ? `Tryk de stykker, der kom med (${slicer.pieces.length} stykker).` : "Tegn en linje hen over området.");
  }

  // --- new seed from the sowing form; it need not be in stock ---
  const seedDialog = $("ny-saasaed");
  seedDialog.querySelector("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.target;
    const error = field(form, "fejl");
    const d = new FormData(form);
    const body = { andre: d.getAll("andre"), efterafgroede: d.has("efterafgroede") };
    for (const k of ["afgroede", "sort", "navn", "tkv", "spireevne"]) body[k] = d.get(k);
    const r = await send("/api/saasaed", body);
    error.hidden = r.status === 200;
    if (r.status !== 200) { error.textContent = r.data.detail || "Det lykkedes ikke."; return; }
    const s = r.data;
    const opt = new Option(`${s.navn} · 0 kg på lager`, s.id);
    Object.assign(opt.dataset, {
      unit: "kg", kg: 1, n: 0, p: 0, k: 0, lager: 0, tkv: s.tkv || "", sort: s.sort || "",
      kode: s.koder.join(" "), efter: s.efterafgroede ? "1" : "", ord: s.navn,
    });
    const select = $("form-saaning").elements.input_id;
    select.options[0].after(opt);
    select.value = String(s.id);
    select.dispatchEvent(new Event("input", { bubbles: true }));
    select.dispatchEvent(new Event("change", { bubbles: true }));
    form.reset();
    seedDialog.close();
  });

  // --- save a pass ---
  async function submitPass(form) {
    const f = form.elements;
    if (form.dataset.type === "saaning" && editing.mode === "ny") {
      if (!f.input_id.value) { say('Vælg såsæden. Mangler den, så tryk "Ny såsæd".', "error"); return; }
      if (!f.afgroede_kode.value) { say("Såsæden har ingen fælleslistekode. Opret den igen med en afgrøde.", "error"); return; }
    }
    const body = { dato: f.dato.value, dato_til: f.dato_til.value, note: f.note.value, detaljer: {} };
    for (const name of DETAIL_FIELDS) {
      const input = f[name];
      if (!input) continue;
      body.detaljer[name] = input.type === "checkbox" ? input.checked : input.value;
    }
    if (f.redskab_id) body.redskab_id = f.redskab_id.value;
    if (f.input_id) {
      body.input_id = f.input_id.value;
      body.dosis = f.dosis.value;
      body.maengde_type = f.maengde_type ? f.maengde_type.value : "pr_ha";
    }
    const where = f.hvor.value;
    if (where === "del") {
      if (!slicer || !slicer.chosen.size) { say("Tegn en linje og tryk de stykker, der kom med.", "error"); return; }
      body.dele = [...slicer.chosen].map((i) => slicer.pieces[i].geometry);
    }
    let url;
    if (editing.mode === "ny") {
      body.omraader = [...selected];
      body.type = f.type ? f.type.value : form.dataset.type;
      body.status = f.status.value;
      url = `/api/plan/${aar}/arbejde`;
    } else {
      if (where === "hele") body.hele = true;
      body.grund = f.grund.value;
      url = `/api/plan/arbejde/${editing.id}/${editing.mode === "udfoer" ? "udfoer" : "ret"}`;
    }
    const r = await send(url, body);
    if (r.status !== 200) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
    const done = {
      ny: body.status === "udfoert" ? "Kørslen er registreret som udført." : "Kørslen er planlagt.",
      ret: "Planen er rettet.", udfoer: "Arbejdet er registreret som udført.", rettelse: "Rettelsen er gemt som en ny version.",
    };
    reload(done[editing.mode]);
  }

  // --- crop, join, delete, cancel ---
  document.querySelectorAll('.planbar [data-panel="afgroede"]').forEach((b) => b.addEventListener("click", () => {
    closePanels();
    $("panel-afgroede").hidden = false;
    $("panel-afgroede").scrollIntoView({ block: "nearest" });
  }));
  $("panel-afgroede").elements.kode.addEventListener("change", (e) => {
    const own = e.target.selectedOptions[0]; // own seed gives both code and variety
    if (!own || !own.dataset.kode) return;
    $("panel-afgroede").elements.sort.value = own.dataset.sort;
    e.target.value = own.dataset.kode;
  });
  $("panel-afgroede").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    const r = await send(`/api/plan/${aar}/afgroede`, { omraader: [...selected], kode: f.get("kode"), sort: f.get("sort"), efterafgroede: f.get("efterafgroede") });
    if (r.status !== 200) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
    reload(`Afgrøden er sat på ${r.data.omraader.join(", ")}.`);
  });
  for (const [action, label] of [["saml-omraader", "samlet til ét område"], ["saml-marker", "samlet til én mark"]]) {
    document.querySelector(`[data-action="${action}"]`).addEventListener("click", async () => {
      closeDropdowns();
      const r = await send(`/api/plan/${aar}/${action}`, { omraader: [...selected] });
      if (r.status !== 200) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
      reload(`Områderne er ${label}` + (r.data.mark ? ` (mark ${r.data.mark}).` : ` (${r.data.omraade}).`));
    });
  }
  async function remove(id) {
    const r = await send(`/api/plan/arbejde/${id}/slet`);
    if (r.status !== 200) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
    reload("Den planlagte opgave er slettet.");
  }
  const cancelForm = $("panel-annuller");
  let cancelling = null;
  async function askCancel(id) {
    const r = await fetch(`/api/plan/arbejde/${id}`);
    const data = await r.json();
    closePanels();
    cancelling = id;
    cancelForm.reset();
    field(cancelForm, "hvad").textContent = `${data.label}, ${data.dato}`;
    cancelForm.hidden = false;
    cancelForm.scrollIntoView({ block: "nearest" });
  }
  cancelForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const r = await send(`/api/plan/arbejde/${cancelling}/annuller`, { grund: cancelForm.elements.grund.value });
    if (r.status !== 200) { say(r.data.detail || "Det lykkedes ikke.", "error"); return; }
    reload("Registreringen er annulleret.");
  });

  // --- split one area with a drawn line (until it is sown) ---
  let splitting = null; // { id, lines: [], preview }
  const delPanel = $("panel-del");
  const saveSplit = delPanel.querySelector('[data-action="gem-deling"]');
  document.querySelectorAll('.planbar [data-panel="del"]').forEach((b) => b.addEventListener("click", () => {
    closePanels();
    closeDropdowns();
    const [p] = chosen();
    drawing = "del";
    splitting = { id: p.id, lines: [], preview: L.layerGroup().addTo(map) };
    delPanel.querySelector('[data-field="navn"]').textContent = p.navn;
    delPanel.querySelector('[data-field="stykker"]').replaceChildren();
    saveSplit.disabled = true;
    delPanel.hidden = false;
    map.fitBounds(areas.get(p.id).layer.getBounds(), { padding: [30, 30] });
    map.pm.enableDraw("Line", { snappable: true, snapDistance: 25 });
  }));
  function stopSplit() {
    if (!splitting) return;
    map.pm.disableDraw();
    splitting.preview.remove();
    splitting.lines.forEach((l) => l.remove());
    splitting = null;
    if (drawing === "del") drawing = null;
  }
  map.on("pm:create", async (e) => {
    if (slicer) { slicer.lines.push(e.layer); await loadPieces(); return; }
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

  el.plan = { areas, toggle, map, slicer: () => slicer }; // for the screenshot script
})();
