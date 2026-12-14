// Hydrants (PO 2026-12-13): place them on the map or where you stand, name them, move or delete them.
// No inline scripts (CSP). Runs again after opdater.js replaces the content, so it binds to elements only.
(() => {
  "use strict";
  const el = document.getElementById("hydrantkort");
  if (!el || el.dataset.klar) return;
  el.dataset.klar = "1";
  const form = document.getElementById("hydrant-form");
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const BLUE = "#1e6fd9";

  // --- map: background, the season's markgrænser, the hydrants ---
  const layers = JSON.parse(el.dataset.layers);
  const view = JSON.parse(el.dataset.view || "null");
  const map = L.map(el);
  if (!window.mrKortvisning.restore(map)) {
    if (view && view.bounds) map.fitBounds(view.bounds, { padding: [20, 20] });
    else if (view && view.center) map.setView(view.center, view.zoom);
    else map.setView([56.0, 10.5], 7);
  }
  window.mrKortvisning.remember(map);
  const bases = {};
  layers.forEach((l, i) => {
    const t = L.tileLayer(l.url, { maxZoom: l.maxZoom, attribution: l.attribution, referrerPolicy: "strict-origin-when-cross-origin" });
    bases[l.navn] = t;
    if (i === 0) t.addTo(map);
  });
  if (layers.length > 1) L.control.layers(bases, null, { collapsed: true }).addTo(map);
  window.mrSignatur(map, [
    { label: "Hydrant", colour: BLUE, kind: "prik" },
    { label: "Markgrænse", colour: "#f5f5f5", kind: "linje" },
  ]);
  if (el.dataset.aar) {
    fetch(`/api/markgraenser?saeson=${el.dataset.aar}`).then((r) => r.json()).then((fc) => {
      L.geoJSON(fc, { interactive: false, style: { color: "#f5f5f5", weight: 2, fillOpacity: 0.05 } }).addTo(map).bringToBack();
    }).catch(() => {});
  }

  const rows = [...document.querySelectorAll("#hydranter tr[data-id]")];
  const markers = new Map();
  rows.forEach((tr) => {
    const m = L.circleMarker([Number(tr.dataset.lat), Number(tr.dataset.lon)], {
      radius: 8, color: "#fff", weight: 2, fillColor: BLUE, fillOpacity: 1,
    }).addTo(map);
    m.bindTooltip(tr.dataset.navn, { permanent: true, direction: "top", offset: [0, -8], className: "hydrantnavn" });
    m.on("click", () => open(tr));
    markers.set(tr.dataset.id, m);
  });

  // --- the form: new, edit, move ---
  let editing = null; // the row being edited, or null for a new hydrant
  let place = null; // [lat, lng] chosen for a new or moved hydrant
  let picking = false; // the next tap on the map sets the place
  const pin = L.circleMarker([0, 0], { radius: 10, color: BLUE, weight: 3, dashArray: "4 3", fillOpacity: 0.2 });
  const field = (name) => form.querySelector(`[data-field="${name}"]`);
  const button = (name) => form.querySelector(`[data-action="${name}"]`);

  function setPlace(ll) {
    place = [ll.lat, ll.lng];
    pin.setLatLng(ll).addTo(map);
    field("sted").textContent = "Placeret. Tryk på kortet igen for at flytte den.";
  }
  function pick(text) {
    picking = true;
    el.classList.add("vaelger");
    field("sted").textContent = text;
  }
  function close() {
    form.hidden = true;
    editing = null;
    place = null;
    picking = false;
    el.classList.remove("vaelger");
    pin.remove();
    rows.forEach((tr) => tr.classList.remove("valgt"));
  }
  function open(tr) {
    close();
    editing = tr || null;
    form.reset();
    field("titel").textContent = tr ? `Ret ${tr.dataset.navn}` : "Ny hydrant";
    button("flyt").hidden = button("slet").hidden = !tr;
    if (tr) {
      form.elements.navn.value = tr.dataset.navn;
      form.elements.note.value = tr.dataset.note;
      field("sted").textContent = 'Tryk "Flyt" for at flytte den.';
      tr.classList.add("valgt");
      map.panTo(markers.get(tr.dataset.id).getLatLng());
    } else {
      pick('Tryk på kortet, hvor hydranten står, eller tryk "Her".');
    }
    form.hidden = false;
    form.elements.navn.focus({ preventScroll: true });
    form.scrollIntoView({ block: "nearest" });
  }

  map.on("click", (e) => { if (picking && !form.hidden) setPlace(e.latlng); });
  document.querySelector('[data-action="ny"]').addEventListener("click", () => open(null));
  rows.forEach((tr) => tr.querySelector('[data-action="ret"]').addEventListener("click", () => open(tr)));
  button("annuller").addEventListener("click", close);
  button("flyt").addEventListener("click", () => pick("Tryk på kortet, hvor hydranten skal stå, eller tryk \"Her\"."));
  button("her").addEventListener("click", () => {
    if (!navigator.geolocation) { window.mrBesked("Telefonen kan ikke give en position.", "error"); return; }
    field("sted").textContent = "Finder din position …";
    navigator.geolocation.getCurrentPosition(
      (p) => { const ll = L.latLng(p.coords.latitude, p.coords.longitude); setPlace(ll); map.setView(ll, Math.max(map.getZoom(), 17)); },
      () => window.mrBesked("Positionen kunne ikke findes. Tryk på kortet i stedet.", "error"),
      { enableHighAccuracy: true, timeout: 15000 },
    );
  });

  async function send(method, url, body) {
    try {
      const r = await fetch(url, {
        method, headers: { "content-type": "application/json", "x-csrf-token": csrf },
        body: body ? JSON.stringify(body) : undefined,
      });
      const data = await r.json().catch(() => ({}));
      if (r.ok) return data;
      window.mrBesked(data.detail || "Det lykkedes ikke.", "error");
    } catch (e) { window.mrBesked("Ingen forbindelse.", "error"); }
    return null;
  }
  const done = (text) => location.assign(`/bedrift/hydranter?besked=${encodeURIComponent(text)}`);

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = { navn: form.elements.navn.value, note: form.elements.note.value };
    if (place) [body.lat, body.lon] = place;
    if (!editing && !place) { window.mrBesked("Sæt hydranten på kortet først.", "warn"); return; }
    const r = editing
      ? await send("PUT", `/api/hydranter/${editing.dataset.id}`, body)
      : await send("POST", "/api/hydranter", body);
    if (r) done(editing ? `${r.navn} er gemt.` : `${r.navn} er tilføjet.`);
  });
  button("slet").addEventListener("click", async () => {
    if (!editing || !window.confirm(`Slet ${editing.dataset.navn}?`)) return;
    const r = await send("DELETE", `/api/hydranter/${editing.dataset.id}`);
    if (r) done(`${r.navn} er slettet.`);
  });
})();
