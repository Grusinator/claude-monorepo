// The map as a panel beside a page's table (P11). Fields are chosen on the map or by pressing a row
// (tr[data-marknr]); both show the same choice. "mr:valg" is sent on the document when it changes.
// The panel can be folded; the choice is remembered on this device. No inline scripts (CSP).
(() => {
  "use strict";
  const el = document.getElementById("kortflade");
  if (!el || !window.L) return;
  const $ = (id) => document.getElementById(id);
  const KEY = "mr-kort-skjult";
  const panel = $("kortpanel");
  const button = $("kortknap");
  const colours = JSON.parse(el.dataset.colours);
  const chosen = new Set(); // marknr
  const rows = () => document.querySelectorAll("#indhold tr[data-marknr]");
  const fmt = (n) => n.toLocaleString("da-DK", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  let map = null;
  let layer = null;
  let legend = null;

  const style = (f) => {
    const on = chosen.has(String(f.properties.marknr));
    return {
      color: on ? "#1e5bb8" : "#ffffff", weight: on ? 4 : 1.5,
      fillColor: colours[f.properties.gruppe] || "#f2c94c", fillOpacity: f.properties.gruppe ? 0.6 : 0.25,
    };
  };

  function refresh() {
    rows().forEach((tr) => tr.classList.toggle("valgt", chosen.has(tr.dataset.marknr)));
    let ha = 0;
    if (layer) layer.eachLayer((l) => {
      l.setStyle(style(l.feature));
      if (chosen.has(String(l.feature.properties.marknr))) { ha += l.feature.properties.areal_ha; l.bringToFront(); }
    });
    const n = chosen.size;
    $("kortvalg").textContent = n ? `${n} ${n === 1 ? "mark" : "marker"} valgt${ha ? ` · ${fmt(ha)} ha` : ""}` : "Vælg marker på kortet eller i tabellen.";
    $("kortryd").hidden = !n;
    el.dataset.valgt = String(n);
    document.dispatchEvent(new CustomEvent("mr:valg", { detail: [...chosen] }));
  }

  const showRow = (marknr) => window.mrVisRaekke([...rows()].find((r) => r.dataset.marknr === marknr));
  function toggle(marknr, fromMap) {
    if (chosen.has(marknr)) chosen.delete(marknr); else { chosen.add(marknr); if (fromMap) showRow(marknr); }
    refresh();
  }

  async function load(fit) {
    const r = await fetch(`/api/omraader?saeson=${el.dataset.aar}`);
    if (!r.ok) return;
    const areas = await r.json();
    layer.clearLayers();
    layer.addData(areas);
    if (!legend) legend = window.mrSignatur(map, []);
    legend.set([...window.mrSignatur.afgroeder(areas.features), { label: "Valgt", colour: "#1e5bb8", kind: "linje" }]);
    if (fit && layer.getLayers().length) map.fitBounds(layer.getBounds(), { padding: [15, 15] });
    el.dataset.antal = String(layer.getLayers().length);
    refresh();
  }

  function start() {
    if (map) { map.invalidateSize(); return; }
    map = L.map(el);
    map.setView([56.0, 10.5], 7);
    const bases = {};
    JSON.parse(el.dataset.layers).forEach((l, i) => {
      const t = L.tileLayer(l.url, { maxZoom: l.maxZoom, attribution: l.attribution, referrerPolicy: "strict-origin-when-cross-origin" });
      bases[l.navn] = t;
      if (i === 0) t.addTo(map);
    });
    if (Object.keys(bases).length > 1) L.control.layers(bases, null, { collapsed: true }).addTo(map);
    layer = L.geoJSON(null, {
      style,
      onEachFeature: (f, l) => {
        const p = f.properties;
        l.bindTooltip(p.antal_i_mark > 1 ? p.navn : String(p.marknr), { permanent: true, direction: "center", className: "marklabel" });
        l.on("click", () => toggle(String(p.marknr), true));
      },
    }).addTo(map);
    load(true).catch(() => { /* offline: the page works without the map */ });
  }

  function fold(hide) {
    panel.classList.toggle("skjult", hide);
    panel.closest(".medkort").classList.toggle("kort-skjult", hide);
    el.hidden = hide;
    button.textContent = hide ? "Vis kort" : "Skjul kort";
    button.setAttribute("aria-expanded", String(!hide));
    if (!hide) start();
  }
  button.addEventListener("click", () => {
    const hide = !el.hidden;
    try { localStorage.setItem(KEY, hide ? "1" : ""); } catch (e) { /* not remembered */ }
    fold(hide);
  });
  $("kortryd").addEventListener("click", () => { chosen.clear(); refresh(); });

  // Press a row anywhere but on its fields, buttons and links.
  document.addEventListener("click", (e) => {
    const tr = e.target instanceof Element ? e.target.closest("#indhold tr[data-marknr]") : null;
    if (!tr || e.target.closest("a, button, input, select, textarea, label, summary, .soegeliste")) return;
    toggle(tr.dataset.marknr);
  });
  document.addEventListener("mr:indhold", () => {
    refresh();
    if (map) load(false).catch(() => {});
  });

  let hidden = false;
  try { hidden = Boolean(localStorage.getItem(KEY)); } catch (e) { /* shown */ }
  fold(hidden);
  refresh();
  el.kort = { toggle, chosen, map: () => map }; // for tests and the screenshot script
})();
