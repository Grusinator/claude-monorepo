// Soil samples on the map, coloured by Rt. No inline scripts (CSP).
(() => {
  "use strict";
  const el = document.getElementById("jordkort");
  if (!el || !window.L) return;
  const points = JSON.parse(el.dataset.points);
  const view = JSON.parse(el.dataset.view || "null");
  const map = L.map(el);
  const layers = JSON.parse(el.dataset.layers);
  layers.forEach((l, i) => { if (i === layers.length - 1) L.tileLayer(l.url, { maxZoom: l.maxZoom, attribution: l.attribution }).addTo(map); });
  const colour = (rt) => (rt == null ? "#888" : rt < 5.5 ? "#c0392b" : rt < 6.5 ? "#f1c40f" : "#27ae60");
  const fmt = (v) => (v == null ? "–" : Number(v).toLocaleString("da-DK", { maximumFractionDigits: 1 }));
  const layer = L.geoJSON(points, {
    pointToLayer: (f, ll) => L.circleMarker(ll, { radius: 7, color: "#fff", weight: 1.5, fillColor: colour(f.properties.rt), fillOpacity: 0.95 }),
    onEachFeature: (f, l) => {
      const p = f.properties;
      l.bindTooltip(`${p.nr || "Prøve"}${p.dato ? " · " + p.dato : ""}<br>Rt ${fmt(p.rt)} · Pt ${fmt(p.pt)} · Kt ${fmt(p.kt)} · Mgt ${fmt(p.mgt)}`);
    },
  }).addTo(map);
  if (layer.getLayers().length) map.fitBounds(layer.getBounds(), { padding: [20, 20], maxZoom: 17 });
  else if (view && view.bounds) map.fitBounds(view.bounds);
  else map.setView([56, 10.5], 7);
})();
