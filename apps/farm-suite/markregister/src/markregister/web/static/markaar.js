// The farm's overview map (fields of a season) and the field-year editor: tap reported fields to
// select or deselect them, select all from a CVR, save. No inline scripts (CSP).
(() => {
  "use strict";
  if (!window.L) return;
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
  const fmt = (n) => Number(n).toLocaleString("da-DK", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  // Results go to the shared notifications (app.js); a "… working" text stays in the page.
  function say(el, text, kind = "") {
    if (!el) return;
    if (window.mrBesked && text && !/…$/.test(text)) { el.hidden = true; window.mrBesked(text, kind); return; }
    el.hidden = !text;
    el.className = "mapmsg " + kind;
    el.replaceChildren(document.createTextNode(text));
  }

  // A map that opens at the farm (its fields and parcels, else its address), or all of Denmark.
  function baseMap(el) {
    const layers = JSON.parse(el.dataset.layers);
    const view = JSON.parse(el.dataset.view || "null");
    const map = L.map(el);
    map.restored = window.mrKortvisning.restore(map);
    if (map.restored) { /* the view from the last map or year */ }
    else if (view && view.bounds) map.fitBounds(view.bounds, { padding: [20, 20] });
    else if (view && view.center) map.setView(view.center, view.zoom);
    else map.setView([56.0, 10.5], 7);
    window.mrKortvisning.remember(map);
    const bases = {};
    layers.forEach((l, i) => {
      const t = L.tileLayer(l.url, { maxZoom: l.maxZoom, attribution: l.attribution, referrerPolicy: "strict-origin-when-cross-origin" });
      bases[l.navn] = t;
      if (i === 0) t.addTo(map);
    });
    if (layers.length > 1 || el.dataset.jordproever || el.dataset.lag) {
      map.layerControl = L.control.layers(layers.length > 1 ? bases : {}, null, { collapsed: true }).addTo(map);
    }
    // Field numbers only when zoomed in enough to read them.
    const labels = () => el.classList.toggle("labels-off", map.getZoom() < 15);
    map.on("zoomend", labels);
    labels();
    return map;
  }

  // --- overview: the season's fields, coloured by crop ---
  const overEl = document.getElementById("oversigtskort");
  if (overEl) {
    const map = baseMap(overEl);
    const colours = JSON.parse(overEl.dataset.colours);
    fetch(`/api/omraader?saeson=${overEl.dataset.aar}`).then((r) => r.json()).then((fc) => {
      const layer = L.geoJSON(fc, {
        style: (f) => {
          const c = colours[f.properties.gruppe] || "#f2c94c";
          return { color: "#ffffff", weight: 1.5, fillColor: c, fillOpacity: 0.6 };
        },
        // "Farv efter" (U9a) restyles the same layer below
        onEachFeature: (f, l) => {
          const p = f.properties;
          l.bindTooltip(p.antal_i_mark > 1 ? p.navn : String(p.marknr), { permanent: true, direction: "center", className: "marklabel" });
          l.bindPopup(`<strong></strong><br><span></span>`);
          l.on("popupopen", (e) => {
            const el = e.popup.getElement();
            el.querySelector("strong").textContent = `Mark ${p.marknr}${p.antal_i_mark > 1 ? " · " + p.navn : ""} · ${fmt(p.areal_ha)} ha`;
            const by = overEl.farver && overEl.farver.marker[String(p.mark_id)];
            el.querySelector("span").textContent = by ? `${overEl.farver.navn}: ${by.tekst}` : (p.afgroede || "ingen afgrøde");
          });
        },
      }).addTo(map);
      if (!map.restored && layer.getLayers().length) map.fitBounds(layer.getBounds(), { padding: [20, 20] });
      overEl.dataset.antal = String(layer.getLayers().length);
      overEl.kort = map; // for the check script
      overEl.lag = layer;
      paint();
    });

    // --- "Farv efter" (U9a): crop as before, or a field's value from /api/kort/farver ---
    const picker = document.getElementById("farvefter");
    const legend = document.getElementById("farveforklaring");
    const KEY = "mr-farv-efter";
    if (picker) {
      const kept = localStorage.getItem(KEY);
      if (kept && [...picker.options].some((o) => o.value === kept)) picker.value = kept;
      picker.addEventListener("change", () => { localStorage.setItem(KEY, picker.value); paint(); });
    }
    function swatch(colour, text) {
      const item = document.createElement("span");
      item.className = "noegle";
      const box = document.createElement("span");
      box.className = colour ? "farve" : "farve ingen-data-ikon";
      if (colour) box.style.background = colour;
      item.append(box, ` ${text}`);
      return item;
    }
    function paint() {
      const layer = overEl.lag;
      if (!layer || !picker) return;
      const efter = picker.value;
      if (efter === "afgroede") {
        overEl.farver = null;
        layer.eachLayer((l) => {
          const c = colours[l.feature.properties.gruppe] || "#f2c94c";
          l.setStyle({ fillColor: c, fillOpacity: 0.6, className: "" });
          l.getElement()?.classList.remove("ingen-data");
        });
        legend.replaceChildren();
        return;
      }
      fetch(`/api/kort/farver?saeson=${overEl.dataset.aar}&efter=${encodeURIComponent(efter)}`, { credentials: "same-origin" })
        .then((r) => r.json())
        .then((data) => {
          if (picker.value !== efter) return;  // a newer choice came first
          overEl.farver = data;
          layer.eachLayer((l) => {
            const v = data.marker[String(l.feature.properties.mark_id)];
            const none = !v || !v.farve;
            l.setStyle({ fillColor: none ? "#bdbdbd" : v.farve, fillOpacity: none ? 0.5 : 0.8 });
            l.getElement()?.classList.toggle("ingen-data", none);
          });
          const items = data.skala.map((s) => swatch(s.farve, data.type === "tal" && data.enhed !== "JB" ? `${s.tekst} ${data.enhed}` : s.tekst));
          items.push(swatch(null, "ingen data"));
          legend.replaceChildren(...items);
        });
    }
    // Soil samples as a layer, off to begin with; coloured by Rt (feedback 2026-12-09).
    const samples = JSON.parse(overEl.dataset.jordproever || "null");
    if (samples && map.layerControl) {
      const colour = (rt) => (rt == null ? "#888" : rt < 5.5 ? "#c0392b" : rt < 6.5 ? "#f1c40f" : "#27ae60");
      const num = (v) => (v == null ? "–" : Number(v).toLocaleString("da-DK", { maximumFractionDigits: 1 }));
      const soil = L.geoJSON(samples, {
        pointToLayer: (f, ll) => L.circleMarker(ll, {
          radius: 7, color: "#fff", weight: 1.5, fillColor: colour(f.properties.rt), fillOpacity: 0.95, className: "jordproeve",
        }),
        onEachFeature: (f, l) => {
          const p = f.properties;
          const tip = document.createElement("span");  // text only: the sample number comes from the lab's file
          tip.append(`${p.nr || "Prøve"}${p.dato ? " · " + p.dato : ""}`, document.createElement("br"),
            `Rt ${num(p.rt)} · Pt ${num(p.pt)} · Kt ${num(p.kt)} · Mgt ${num(p.mgt)}`);
          l.bindTooltip(tip);
        },
      });
      map.layerControl.addOverlay(soil, "Jordprøver");
    }
    // Hydrants (PO 2026-12-13), shown to begin with; placed on the Hydranter page under Data.
    const hydrants = JSON.parse(overEl.dataset.hydranter || "null");
    if (hydrants && hydrants.features.length && map.layerControl) {
      const water = L.geoJSON(hydrants, {
        pointToLayer: (f, ll) => L.circleMarker(ll, { radius: 7, color: "#fff", weight: 2, fillColor: "#1e6fd9", fillOpacity: 1 }),
        onEachFeature: (f, l) => {
          const tip = document.createElement("span"); // text only
          tip.append(f.properties.navn);
          if (f.properties.note) tip.append(document.createElement("br"), f.properties.note);
          l.bindTooltip(tip);
        },
      }).addTo(map);
      map.layerControl.addOverlay(water, "Hydranter");
    }

    // --- layers on and off (U9a): hillshade, regulation, driven tracks, live positions ---
    const extra = JSON.parse(overEl.dataset.lag || "[]");
    const layerLegend = document.getElementById("lagforklaring");
    const text = (t) => { const s = document.createElement("span"); s.textContent = t; return s; };
    const legends = new Map();
    function showLegends() {
      layerLegend.replaceChildren();
      legends.forEach((data, name) => {
        const row = document.createElement("div");
        row.append(text(`${name}: `));
        data.skala.forEach((st) => row.append(swatch(st.farve, st.tekst)));
        if (data.enhed !== "m") row.append(swatch(null, "ingen data"));  // the hollows picture has no gaps
        layerLegend.append(row);
      });
    }
    let liveTimer = null;
    map.createPane("regulering").style.zIndex = 350;  // below the fields (400), above the background
    const hollowPane = map.createPane("lavninger");  // above the fields: water stands in them
    hollowPane.style.zIndex = 450;
    hollowPane.style.pointerEvents = "none";
    extra.forEach((cfg) => {
      let layer;
      if (cfg.billede) {
        layer = L.layerGroup();
        layer.on("add", () => {
          fetch(cfg.url, { credentials: "same-origin" })
            .then((r) => r.ok ? r.json() : r.json().then((e) => Promise.reject(e.detail)))
            .then((data) => {
              if (!data.bounds || !map.hasLayer(layer)) return;
              layer.clearLayers();
              L.imageOverlay(data.billede, data.bounds, { opacity: 0.85, pane: "lavninger", className: "lavninger" }).addTo(layer);
              legends.set(cfg.navn, data);
              showLegends();
            })
            .catch((why) => layerLegend.append(text(`${cfg.navn} kunne ikke hentes. ${why || ""}`)));
        });
        layer.on("remove", () => { legends.delete(cfg.navn); showLegends(); });
      } else if (cfg.fliser) {
        layer = L.tileLayer(cfg.fliser, { maxZoom: 20, opacity: 0.5, referrerPolicy: "strict-origin-when-cross-origin" });
      } else if (cfg.key === "live") {
        layer = L.layerGroup();
        const refresh = () => fetch(cfg.url, { credentials: "same-origin" }).then((r) => r.json()).then((data) => {
          layer.clearLayers();
          data.positioner.forEach((p) => {
            const tid = new Date(p.tid).toLocaleTimeString("da-DK", { hour: "2-digit", minute: "2-digit" });
            L.circleMarker([p.lat, p.lon], {
              radius: 8, color: "#fff", weight: 2, fillColor: p.gammel ? "#9e9e9e" : "#1565c0", fillOpacity: 1, className: "liveposition",
            }).bindTooltip(text(p.gammel ? `${p.navn} · sidst set kl. ${tid}` : `${p.navn} · kl. ${tid}`), { permanent: true, direction: "top" })
              .addTo(layer);
          });
        });
        layer.on("add", () => { refresh(); liveTimer = setInterval(refresh, 10000); });
        layer.on("remove", () => { clearInterval(liveTimer); liveTimer = null; });
      } else {
        layer = L.geoJSON(null, {
          pane: cfg.key === "spor" ? "overlayPane" : "regulering",
          style: (f) => cfg.key === "spor"
            ? { color: "#1565c0", weight: 3, opacity: 0.9 }
            : { color: "#5c6bc0", weight: 0.5, fillColor: f.properties.farve || "#bdbdbd", fillOpacity: f.properties.farve ? 0.7 : 0.4 },
          onEachFeature: (f, l) => {
            const t = f.properties.tekst || f.properties.dato;
            if (t) l.bindTooltip(text(cfg.key === "spor" ? `Kørt ${t}` : `${cfg.navn}: ${t}`));
          },
        });
        let loaded = false;
        layer.on("add", () => {
          if (!loaded) {
            loaded = true;
            fetch(`${cfg.url}?saeson=${overEl.dataset.aar}`, { credentials: "same-origin" })
              .then((r) => r.ok ? r.json() : r.json().then((e) => Promise.reject(e.detail)))
              .then((data) => {
                layer.addData(data);
                if (data.skala) { legends.set(cfg.navn, data); showLegends(); }
                layer.eachLayer((l) => { if (!l.feature.properties.farve && cfg.key !== "spor") l.getElement()?.classList.add("ingen-data"); });
              })
              .catch((why) => { loaded = false; layerLegend.append(text(`${cfg.navn} kunne ikke hentes. ${why || ""}`)); });
          } else if (layer.data) { legends.set(cfg.navn, layer.data); showLegends(); }
        });
        layer.on("remove", () => { layer.data = legends.get(cfg.navn); legends.delete(cfg.navn); showLegends(); });
      }
      map.layerControl.addOverlay(layer, cfg.navn);
    });
  }

  // --- field-year editor ---
  const edEl = document.getElementById("markaarkort");
  if (!edEl) return;
  const aar = edEl.dataset.aar;
  const kilde = edEl.dataset.kilde;
  const map = baseMap(edEl);
  const info = document.getElementById("valgtinfo");
  const saveBtn = document.getElementById("gemmarkaar");
  const msg = document.getElementById("markaarbesked");
  const loaded = new Map(); // id -> { layer, p }
  let selected = new Set();
  let initial = new Set();

  const style = (on) => on
    ? { color: "#ffffff", weight: 2, fillColor: "#2f8f4e", fillOpacity: 0.55 }
    : { color: "#ffffff", weight: 1.5, fillColor: "#ffffff", fillOpacity: 0.06 };
  const layer = L.geoJSON(null).addTo(map);
  window.mrSignatur(map, [
    { label: "Valgt", colour: "#2f8f4e" },
    { label: "Ikke valgt", colour: "#ffffff" },
  ]);

  function refresh() {
    loaded.forEach(({ layer: l }, id) => l.setStyle(style(selected.has(id))));
    const chosen = [...selected].map((id) => loaded.get(id)?.p).filter(Boolean);
    const ha = chosen.reduce((s, p) => s + p.areal_ha, 0);
    const added = [...selected].filter((id) => !initial.has(id)).length;
    const removed = [...initial].filter((id) => !selected.has(id)).length;
    info.textContent = `${chosen.length} marker valgt · ${fmt(ha)} ha` + (added || removed ? ` (+${added} / −${removed} ikke gemt)` : "");
    saveBtn.disabled = !(added || removed);
    edEl.dataset.valgt = String(chosen.length);
  }

  function add(fc, selectAll = false) {
    fc.features.forEach((f) => {
      const p = f.properties;
      if (!loaded.has(p.id)) {
        const l = L.geoJSON(f, { style: () => style(false) }).getLayers()[0];
        l.bindTooltip(String(p.marknr), { permanent: true, direction: "center", className: "marklabel" });
        l.on("click", () => toggle(p));
        layer.addLayer(l);
        loaded.set(p.id, { layer: l, p });
        if (p.valgt) { selected.add(p.id); initial.add(p.id); }
      }
      if (selectAll) selected.add(p.id);
    });
    refresh();
  }

  function toggle(p) {
    // One reported field (strip) at a time; strips with the same main number end up in one field.
    if (selected.has(p.id)) selected.delete(p.id); else selected.add(p.id);
    refresh();
  }

  async function loadView() {
    if (map.getZoom() < 13) { info.textContent = "Zoom ind for at se markerne."; return; }
    const b = map.getBounds();
    const bbox = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].map((v) => v.toFixed(6)).join(",");
    const r = await fetch(`/api/markaar/${aar}/kandidater?kilde=${kilde}&bbox=${bbox}`);
    const data = await r.json();
    if (r.status !== 200) { info.textContent = data.detail || "Markerne kunne ikke hentes."; return; }
    add(data);
    edEl.dataset.antal = String(loaded.size);
  }
  let timer = null;
  map.on("moveend", () => { clearTimeout(timer); timer = setTimeout(loadView, 300); });
  loadView();

  document.getElementById("vaelgcvr").addEventListener("click", async () => {
    const cvr = document.getElementById("filtercvr").value.replace(/\s/g, "");
    const r = await fetch(`/api/markaar/${aar}/kandidater?kilde=${kilde}&cvr=${encodeURIComponent(cvr)}`);
    const data = await r.json();
    if (r.status !== 200) { say(msg, data.detail || "Det lykkedes ikke.", "error"); return; }
    if (!data.features.length) { say(msg, `Ingen marker under CVR ${cvr} i ${kilde}.`, "warn"); return; }
    add(data, true);
    msg.hidden = true;
    const group = L.featureGroup(data.features.map((f) => loaded.get(f.properties.id).layer));
    map.fitBounds(group.getBounds(), { padding: [20, 20] });
  });

  document.getElementById("fravaelgalle").addEventListener("click", () => { selected.clear(); refresh(); });

  saveBtn.addEventListener("click", async () => {
    saveBtn.disabled = true;
    const tilfoej = [...selected].filter((id) => !initial.has(id));
    const fjern = [...initial].filter((id) => !selected.has(id));
    const r = await fetch(`/api/markaar/${aar}/gem`, {
      method: "POST",
      headers: { "content-type": "application/json", "x-csrf-token": csrf },
      body: JSON.stringify({ tilfoej, fjern }),
    });
    const data = await r.json();
    if (r.status !== 200) { say(msg, data.detail || "Det lykkedes ikke at gemme.", "error"); refresh(); return; }
    const parts = [];
    if (data.tilfoejet.length) parts.push(`Lagt ind: ${data.tilfoejet.join(", ")}.`);
    if (data.fjernet.length) parts.push(`Fjernet: ${data.fjernet.join(", ")}.`);
    if (data.sprunget_over.length) parts.push(`Ikke lagt ind: ${data.sprunget_over.join("; ")}.`);
    parts.push(...data.fejl, ...data.advarsler);
    const warn = data.fejl.length || data.sprunget_over.length;
    say(msg, parts.join(" ") || "Intet blev ændret.", warn ? "warn" : "");
    // Start over from what is saved now.
    layer.clearLayers(); loaded.clear(); selected = new Set(); initial = new Set();
    loadView();
  });

  // --- go to an address (moves the map; nothing is saved) ---
  const search = document.getElementById("adressesoeg");
  const list = document.getElementById("adresseforslag");
  let atimer = null;
  search.addEventListener("input", () => {
    clearTimeout(atimer);
    atimer = setTimeout(async () => {
      list.replaceChildren();
      const q = search.value.trim();
      if (q.length < 3) return;
      const r = await fetch(`/api/adresser?q=${encodeURIComponent(q)}`);
      const data = await r.json();
      if (r.status !== 200) { list.append(Object.assign(document.createElement("p"), { className: "error", textContent: data.detail })); return; }
      data.adresser.forEach((a) => {
        const b = Object.assign(document.createElement("button"), { type: "button", className: "link", textContent: a.betegnelse });
        b.addEventListener("click", async () => {
          const p = await (await fetch(`/api/adresser/${a.id}`)).json();
          if (p.lat) { map.setView([p.lat, p.lon], 16); search.value = p.betegnelse; list.replaceChildren(); }
        });
        list.append(b);
      });
    }, 300);
  });
  edEl.kandidater = loaded; // for the screenshot script
})();
