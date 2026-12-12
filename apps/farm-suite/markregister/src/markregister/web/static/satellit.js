// Satellite page (V7): the field's picture per day on the map, turned with ‹ ›; a click on the map
// shows that point's time series as a small SVG graph. No inline scripts (CSP).
(() => {
  "use strict";
  // The field's page (#satkort) and the whole farm (#bedriftsatkort, V7b) share the day map.
  const el = document.getElementById("satkort") || document.getElementById("bedriftsatkort");
  if (!el || !window.L) return;
  const farm = el.id === "bedriftsatkort";
  const SVG = "http://www.w3.org/2000/svg";
  const lo = Number(el.dataset.lo);
  const hi = Number(el.dataset.hi);
  const saeson = Number(el.dataset.saeson);
  const map = L.map(el);
  const layers = JSON.parse(el.dataset.layers);
  const base = layers[0];
  L.tileLayer(base.url, { maxZoom: base.maxZoom, maxNativeZoom: Math.min(base.maxZoom, 19), attribution: base.attribution, referrerPolicy: "strict-origin-when-cross-origin" }).addTo(map);
  const outline = JSON.parse(el.dataset.outline || "null");
  const edge = outline ? L.geoJSON(outline, {
    style: { color: "#fff", weight: 2, fill: farm, fillOpacity: 0 },
    onEachFeature: (f, layer) => {
      if (!farm || !f.properties) return;
      layer.bindTooltip(f.properties.navn);
      layer.on("click", () => { window.location.href = f.properties.url; });
    },
  }).addTo(map) : null;
  if (edge && edge.getLayers().length) map.fitBounds(edge.getBounds(), { padding: [20, 20], maxZoom: 18 });
  else map.setView([56, 10.5], 7);

  const dayLabel = document.getElementById("satdag");
  const cover = document.getElementById("satdaekning");
  const picker = document.getElementById("satlag");
  const opacityInput = document.getElementById("satgennemsigtig");
  const opacityText = document.getElementById("satsynlig");
  const fmt = (v, d = 2) => Number(v).toLocaleString("da-DK", { minimumFractionDigits: d, maximumFractionDigits: d });
  const dk = (iso) => iso.split("-").reverse().join(".");
  let lag = el.dataset.lag || "ndvi";
  let opacity = opacityInput ? Number(opacityInput.value) / 100 : 0.85;
  let days = [];
  let at = -1;
  let overlay = null;
  let bounds = null;

  function show(i) {
    if (!days.length) return;
    at = (i + days.length) % days.length;  // the days go round: after the last comes the first
    const d = days[at];
    const url = el.dataset.billede.replace("DATO", d.dato).replace("INDEKS", lag);
    if (overlay) { overlay.setUrl(url); overlay.setBounds(L.latLngBounds(bounds)); }
    else overlay = L.imageOverlay(url, bounds, { opacity, className: "satbillede" }).addTo(map);
    if (edge) edge.bringToFront();
    dayLabel.textContent = `${dk(d.dato)} (${at + 1} af ${days.length})`;
    if (d.middel != null) cover.textContent = `middel ${fmt(d.middel)} · ${Math.round(d.daekning * 100)} % af marken set`;
    else if (d.daekning != null) cover.textContent = d.daekning ? `${Math.round(d.daekning * 100)} % af marken set` : "for lidt af marken set til et middel";
    else cover.textContent = "";
  }

  function load(keep) {
    fetch(el.dataset.dage.replace("INDEKS", lag), { credentials: "same-origin" })
      .then((r) => r.json())
      .then((data) => {
        days = data.dage || [];
        bounds = data.bounds;
        if (!days.length) {
          dayLabel.textContent = "ingen dage endnu";
          cover.textContent = "";
          if (overlay) { overlay.remove(); overlay = null; }
          return;
        }
        const same = keep ? days.findIndex((d) => d.dato === keep) : -1;
        show(same >= 0 ? same : days.length - 1);  // the same day in the new layer, else the newest
      });
  }
  load(null);
  document.querySelector("[data-forrige]").addEventListener("click", () => show(at - 1));
  document.querySelector("[data-naeste]").addEventListener("click", () => show(at + 1));
  if (picker) picker.addEventListener("change", () => {
    lag = picker.value;
    load(days[at] ? days[at].dato : null);
  });
  if (opacityInput) opacityInput.addEventListener("input", () => {
    opacity = Number(opacityInput.value) / 100;
    if (overlay) overlay.setOpacity(opacity);
    if (opacityText) opacityText.textContent = `${opacityInput.value} %`;
  });
  if (farm) return;

  // --- a point's time series ---
  const box = document.getElementById("satpunkt");
  const graph = box.querySelector("svg.satgraf");
  const pointText = document.getElementById("satpunkttekst");
  const legend = document.getElementById("satpunktnoegle");
  let marker = null;
  const W = 640, H = 200, L0 = 40, R0 = 10, T0 = 10, B0 = 24;
  const start = Date.UTC(saeson, 0, 1), stop = Date.UTC(saeson, 11, 31);
  const x = (iso) => L0 + ((W - L0 - R0) * (Date.parse(iso) - start)) / (stop - start);
  const y = (v) => T0 + (H - T0 - B0) * (1 - (Math.min(Math.max(v, lo), hi) - lo) / (hi - lo));
  const node = (name, attrs, text) => {
    const n = document.createElementNS(SVG, name);
    Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v));
    if (text != null) n.textContent = text;
    graph.appendChild(n);
    return n;
  };

  function draw(serie) {
    graph.replaceChildren();
    node("line", { class: "axis", x1: L0, x2: W - R0, y1: H - B0, y2: H - B0 });
    [lo, (lo + hi) / 2, hi].forEach((v) => {
      node("line", { class: "grid", x1: L0, x2: W - R0, y1: y(v), y2: y(v) });
      node("text", { x: L0 - 6, y: y(v) + 4, "text-anchor": "end" }, fmt(v, Math.abs(hi - lo) > 5 ? 0 : 1));
    });
    ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"].forEach((m, i) => {
      node("text", { x: x(`${saeson}-${String(i + 1).padStart(2, "0")}-01`), y: H - 6 }, m);
    });
    const sameDay = (iso) => `${saeson}${iso.slice(4).replace("-02-29", "-02-28")}`;
    const years = [...new Set(serie.map((p) => Number(p.dato.slice(0, 4))))].filter((y) => y < saeson).sort((a, b) => b - a).slice(0, 2);
    years.forEach((year, i) => {
      const pts = serie.filter((p) => p.dato.startsWith(String(year)));
      node("polyline", { class: `tidligere aar${i + 1}`, points: pts.map((p) => `${x(sameDay(p.dato)).toFixed(1)},${y(p.v).toFixed(1)}`).join(" ") });
    });
    legend.replaceChildren();
    if (years.length) {
      [["nu", saeson], ...years.map((yr, i) => [String(i + 1), yr])].forEach(([key, yr]) => {
        const k = document.createElement("span");
        k.className = "noegle";
        k.dataset.farve = key;
        legend.append(k, ` ${yr} `);
      });
    }
    legend.hidden = !years.length;
    const own = serie.filter((p) => p.dato.startsWith(String(saeson)));
    if (!own.length) { node("text", { x: W / 2, y: H / 2, "text-anchor": "middle" }, "Ingen skyfri dage her i " + saeson); return; }
    node("polyline", { class: "line", points: own.map((p) => `${x(p.dato).toFixed(1)},${y(p.v).toFixed(1)}`).join(" ") });
    own.forEach((p) => {
      const c = node("circle", { class: "dot", cx: x(p.dato).toFixed(1), cy: y(p.v).toFixed(1), r: 4 });
      const t = document.createElementNS(SVG, "title");
      t.textContent = `${dk(p.dato)}: ${fmt(p.v)}`;
      c.appendChild(t);
    });
  }

  function pick(lat, lng) {
    if (marker) marker.setLatLng([lat, lng]);
    else marker = L.circleMarker([lat, lng], { radius: 7, color: "#fff", weight: 2, fillColor: "#1d4ed8", fillOpacity: 1 }).addTo(map);
    document.getElementById("satlat").value = lat;
    document.getElementById("satlon").value = lng;
    box.hidden = false;
    pointText.textContent = `${fmt(lat, 5)}, ${fmt(lng, 5)}`;
    fetch(`${el.dataset.punkt}&lat=${lat}&lon=${lng}`, { credentials: "same-origin" })
      .then((r) => r.json())
      .then((data) => draw(data.serie || []));
  }

  map.on("click", (e) => pick(e.latlng.lat, e.latlng.lng));
  JSON.parse(el.dataset.points || "[]").forEach((p) => {
    L.circleMarker([p.lat, p.lon], { radius: 6, color: "#fff", weight: 2, fillColor: "#7c3aed", fillOpacity: 1 })
      .bindTooltip(p.navn).on("click", (e) => { L.DomEvent.stopPropagation(e); pick(p.lat, p.lon); }).addTo(map);
  });
  document.querySelectorAll("[data-punkt-lat]").forEach((b) => {
    b.addEventListener("click", () => pick(Number(b.dataset.punktLat), Number(b.dataset.punktLon)));
  });
})();
