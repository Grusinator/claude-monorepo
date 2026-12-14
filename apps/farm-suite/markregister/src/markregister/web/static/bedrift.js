// Farm pages: address search, find the CVR by tapping a field, choose the property's parcels by
// tapping the map, and add reported fields to a season from candidates. No inline scripts (CSP).
(() => {
  "use strict";
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
  const fmt = (n) => Number(n).toLocaleString("da-DK", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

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

  // Results go to the shared notifications (app.js); a "… working" text stays in the page.
  function say(el, text, kind = "") {
    if (!el) return;
    if (window.mrBesked && text && !/…$/.test(text)) { el.hidden = true; window.mrBesked(text, kind); return; }
    el.hidden = !text;
    el.className = "mapmsg " + kind;
    el.replaceChildren(document.createTextNode(text));
  }

  // --- address search ---
  const search = document.getElementById("adressesoeg");
  if (search) {
    const list = document.getElementById("adresseforslag");
    const save = document.getElementById("gemadresse");
    let timer = null;
    search.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const q = search.value.trim();
        list.replaceChildren();
        save.disabled = true;
        if (q.length < 3) return;
        const r = await fetch(`/api/adresser?q=${encodeURIComponent(q)}`);
        const data = await r.json();
        if (r.status !== 200) { list.append(Object.assign(document.createElement("p"), { className: "error", textContent: data.detail })); return; }
        if (!data.adresser.length) { list.append(Object.assign(document.createElement("p"), { className: "hint", textContent: "Ingen adresser. Skriv vej og husnummer, fx Markvej 7." })); return; }
        data.adresser.forEach((a) => {
          const label = document.createElement("label");
          label.className = "check";
          const radio = Object.assign(document.createElement("input"), { type: "radio", name: "adresse_id", value: a.id });
          radio.addEventListener("change", () => { save.disabled = false; });
          label.append(radio, document.createTextNode(" " + a.betegnelse));
          list.append(label);
        });
      }, 300);
    });
  }

  if (!window.L) return;

  // A map that opens at the farm (its fields and parcels, else its address), or all of Denmark.
  function baseMap(el, keepKey) {
    const layers = JSON.parse(el.dataset.layers);
    const view = JSON.parse(el.dataset.view || "null");
    const map = L.map(el);
    const kept = keepKey && JSON.parse(sessionStorage.getItem(keepKey) || "null");
    if (kept) { map.setView(kept.center, kept.zoom); sessionStorage.removeItem(keepKey); }
    else if (view && view.bounds) map.fitBounds(view.bounds, { padding: [20, 20] });
    else if (view && view.center) map.setView(view.center, view.zoom);
    else map.setView([56.0, 10.5], 7);
    const bases = {};
    layers.forEach((l, i) => {
      const t = L.tileLayer(l.url, {
        maxZoom: l.maxZoom, attribution: l.attribution, referrerPolicy: "strict-origin-when-cross-origin",
      });
      bases[l.navn] = t;
      if (i === 0) t.addTo(map);
    });
    if (layers.length > 1) L.control.layers(bases, null, { collapsed: true }).addTo(map);
    return map;
  }

  // --- find CVR by tapping a field ---
  const cvrEl = document.getElementById("cvrkort");
  if (cvrEl) {
    const map = baseMap(cvrEl);
    const answer = document.getElementById("cvrsvar");
    const input = document.getElementById("cvr");
    let marker = null;
    map.on("click", async (e) => {
      if (marker) marker.remove();
      marker = L.circleMarker(e.latlng, { radius: 7, color: "#2f5d34" }).addTo(map);
      say(answer, "Slår op hos Landbrugsstyrelsen …");
      const r = await fetch(`/api/cvr-opslag?lat=${e.latlng.lat.toFixed(6)}&lon=${e.latlng.lng.toFixed(6)}`);
      const data = await r.json();
      if (r.status !== 200) { say(answer, data.detail || "Opslaget fejlede.", "error"); return; }
      if (!data.fundet.length) { say(answer, "Der er ingen indberettet mark lige der. Prøv midt i en mark.", "warn"); return; }
      answer.replaceChildren();
      answer.className = "mapmsg";
      data.fundet.forEach((c) => {
        const p = document.createElement("p");
        p.textContent = `CVR ${c.cvr}: mark ${c.marker.join(", ")} (${c.afgroeder.join(", ")}) i ${c.aar}. `;
        const b = Object.assign(document.createElement("button"), { type: "button", className: "secondary small", textContent: "Brug dette CVR" });
        b.addEventListener("click", () => { input.value = c.cvr; input.focus(); });
        p.append(b);
        answer.append(p);
      });
    });
  }

  // --- property: tap a parcel to add or remove it (saved at once) ---
  const propEl = document.getElementById("ejendomskort");
  if (propEl) {
    const KEEP = "ejendomskort-view";
    const map = baseMap(propEl, KEEP);
    const msg = document.getElementById("ejendomsbesked");
    const boxes = new Map();
    document.querySelectorAll("input[data-parcel]").forEach((b) => boxes.set(Number(b.dataset.parcel), b));
    const style = (on) => ({ color: on ? "#2f8f4e" : "#9e9e9e", weight: on ? 2 : 1, fillColor: on ? "#2f8f4e" : "#9e9e9e", fillOpacity: on ? 0.35 : 0.08 });
    const byId = new Map();
    const parcels = L.geoJSON(null, {
      style: (f) => style(f.properties.valgt),
      onEachFeature: (f, layer) => {
        byId.set(f.properties.id, layer);
        layer.bindTooltip(`${f.properties.matrikelnummer} · ${f.properties.ejerlavskode}`);
      },
    }).addTo(map);
    const fields = L.geoJSON(null, { style: () => ({ color: "#f2c94c", weight: 2, fill: false, interactive: false }) }).addTo(map);
    // Checkboxes in the list are for saving several at once; keep the map in step with them.
    boxes.forEach((b, id) => b.addEventListener("change", () => byId.get(id)?.setStyle(style(b.checked))));
    map.on("click", async (e) => {
      say(msg, "Henter matriklen …");
      const r = await send("/api/jordstykker/klik", { lat: e.latlng.lat, lon: e.latlng.lng });
      if (r.status !== 200) { say(msg, r.data.detail || "Det lykkedes ikke.", "error"); return; }
      sessionStorage.setItem(KEEP, JSON.stringify({ center: map.getCenter(), zoom: map.getZoom() }));
      location.replace(location.pathname + "?besked=" + encodeURIComponent(
        `${r.data.matrikelnummer} (${r.data.ejerlavskode}) er ${r.data.valgt ? "lagt til" : "fjernet fra"} ejendommen.`));
    });
    Promise.all([
      fetch("/api/jordstykker").then((r) => r.json()),
      fetch(`/api/marker?saeson=${propEl.dataset.saeson}`).then((r) => r.json()),
    ]).then(([p, m]) => {
      parcels.addData(p);
      fields.addData(m);
      propEl.dataset.antal = String(byId.size);
    });
  }

  // --- fields for a season, chosen from candidates ---
  const candEl = document.getElementById("kandidatkort");
  if (candEl) {
    const map = baseMap(candEl);
    const aar = candEl.dataset.aar;
    const msg = document.getElementById("kandidatbesked");
    const COLOURS = { egen: "#2f8f4e", paa_ejendom: "#2b6cb0", naerheden: "#9e9e9e" };
    const LABELS = { egen: "jeres CVR", paa_ejendom: "på ejendommen, andet CVR", naerheden: "i nærheden" };
    const style = (p) => ({
      color: p.lagt_ind ? "#f2c94c" : COLOURS[p.kategori], weight: p.lagt_ind ? 4 : 2,
      fillColor: COLOURS[p.kategori], fillOpacity: p.kategori === "naerheden" ? 0.15 : 0.5,
    });
    // Field numbers only when zoomed in enough to read them.
    const labels = () => candEl.classList.toggle("labels-off", map.getZoom() < 15);
    map.on("zoomend", labels);
    labels();
    const layer = L.geoJSON(null, {
      style: (f) => style(f.properties),
      onEachFeature: (f, l) => {
        const p = f.properties;
        l.bindTooltip(String(p.marknr), { permanent: p.kategori !== "naerheden", direction: "center", className: "marklabel" });
        l.on("click", () => {
          const box = document.createElement("div");
          const title = document.createElement("strong");
          title.textContent = `Mark ${p.marknr} · ${fmt(p.areal_ha)} ha`;
          const info = document.createElement("p");
          info.textContent = `${p.afgroede || "ingen afgrøde"} · ${LABELS[p.kategori]}`;
          box.append(title, info);
          if (p.lagt_ind) {
            box.append(Object.assign(document.createElement("p"), { textContent: `Lagt ind i ${aar}.` }));
          } else {
            const b = Object.assign(document.createElement("button"), { type: "button", className: "primary small", textContent: `Læg ind i ${aar}` });
            b.addEventListener("click", async () => {
              b.disabled = true;
              const r = await send(`/api/kandidatmarker/${p.id}/tilfoej`);
              map.closePopup();
              if (r.status !== 200) { say(msg, r.data.detail || "Det lykkedes ikke.", "error"); return; }
              const parts = r.data.dele.join(" og ");
              say(msg, r.data.status === "findes allerede"
                ? `Mark ${r.data.mark} findes allerede i ${aar}.`
                : `${parts} er lagt ind som mark ${r.data.mark} (${r.data.status}).` + (r.data.advarsler.length ? " " + r.data.advarsler.join(" ") : ""));
              load(false);
            });
            box.append(b);
          }
          L.popup().setLatLng(l.getBounds().getCenter()).setContent(box).openOn(map);
        });
      },
    }).addTo(map);
    async function load(fit) {
      const r = await fetch(`/api/kandidatmarker?aar=${aar}`);
      const data = await r.json();
      if (r.status !== 200) { say(msg, data.detail || "Markerne kunne ikke hentes.", "error"); return; }
      layer.clearLayers();
      layer.addData(data);
      const n = (k) => data.features.filter((f) => f.properties.kategori === k).length;
      const done = data.features.filter((f) => f.properties.lagt_ind).length;
      if (fit !== false) {
        say(msg, `${data.features.length} marker: ${n("egen")} med jeres CVR, ${n("paa_ejendom")} på ejendommen med andet CVR, ${n("naerheden")} i nærheden. ${done} er lagt ind i ${aar}.`);
        const mine = L.featureGroup(layer.getLayers().filter((l) => l.feature.properties.kategori !== "naerheden"));
        const b = mine.getLayers().length ? mine.getBounds() : layer.getBounds();
        if (b.isValid()) map.fitBounds(b, { padding: [20, 20] });
      }
      candEl.dataset.antal = String(data.features.length);
    }
    candEl.kandidater = layer; // for the screenshot script: find a field by number
    load(true);
  }
})();
