// Farm pages: find the CVR number by tapping a field (B6), and choose the property's parcels on a map (B1).
// No inline scripts (CSP).
(() => {
  "use strict";
  if (!window.L) return;

  function baseMap(el, center = [56.0, 10.5], zoom = 7) {
    const layers = JSON.parse(el.dataset.layers);
    const map = L.map(el).setView(center, zoom);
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
    const say = (text, kind = "") => {
      answer.hidden = false;
      answer.className = "mapmsg " + kind;
      answer.replaceChildren(document.createTextNode(text));
    };
    map.on("click", async (e) => {
      if (marker) marker.remove();
      marker = L.circleMarker(e.latlng, { radius: 7, color: "#2f5d34" }).addTo(map);
      say("Slår op hos Landbrugsstyrelsen …");
      const r = await fetch(`/api/cvr-opslag?lat=${e.latlng.lat.toFixed(6)}&lon=${e.latlng.lng.toFixed(6)}`);
      const data = await r.json();
      if (r.status !== 200) { say(data.detail || "Opslaget fejlede.", "error"); return; }
      if (!data.fundet.length) { say("Der er ingen indberettet mark lige der. Prøv midt i en mark.", "warn"); return; }
      answer.replaceChildren();
      answer.hidden = false;
      answer.className = "mapmsg";
      data.fundet.forEach((c) => {
        const p = document.createElement("p");
        p.textContent = `CVR ${c.cvr}: mark ${c.marker.join(", ")} (${c.afgroeder.join(", ")}) i ${c.aar}. `;
        const b = document.createElement("button");
        b.type = "button";
        b.className = "secondary small";
        b.textContent = "Brug dette CVR";
        b.addEventListener("click", () => { input.value = c.cvr; input.focus(); });
        p.append(b);
        answer.append(p);
      });
    });
  }

  // --- property: parcels on a map, synced with the checkboxes ---
  const propEl = document.getElementById("ejendomskort");
  if (propEl) {
    const map = baseMap(propEl);
    const boxes = new Map();
    document.querySelectorAll("input[data-parcel]").forEach((b) => boxes.set(Number(b.dataset.parcel), b));
    const style = (id) => {
      const on = boxes.get(id)?.checked;
      return { color: on ? "#2f8f4e" : "#9e9e9e", weight: on ? 2 : 1, fillColor: on ? "#2f8f4e" : "#9e9e9e", fillOpacity: on ? 0.35 : 0.08 };
    };
    const byId = new Map();
    const parcels = L.geoJSON(null, {
      style: (f) => style(f.properties.id),
      onEachFeature: (f, layer) => {
        byId.set(f.properties.id, layer);
        layer.bindTooltip(`${f.properties.matrikelnummer} · ${f.properties.ejerlavskode}`);
        layer.on("click", () => {
          const b = boxes.get(f.properties.id);
          if (!b) return;
          b.checked = !b.checked;
          layer.setStyle(style(f.properties.id));
        });
      },
    }).addTo(map);
    const fields = L.geoJSON(null, {
      style: () => ({ color: "#f2c94c", weight: 2, fill: false, interactive: false }),
    }).addTo(map);
    boxes.forEach((b, id) => b.addEventListener("change", () => byId.get(id)?.setStyle(style(id))));
    Promise.all([
      fetch("/api/jordstykker").then((r) => r.json()),
      fetch(`/api/marker?saeson=${propEl.dataset.saeson}`).then((r) => r.json()),
    ]).then(([p, m]) => {
      parcels.addData(p);
      fields.addData(m);
      const chosen = L.featureGroup([...byId].filter(([id]) => boxes.get(id)?.checked).map(([, l]) => l));
      const bounds = chosen.getLayers().length ? chosen.getBounds() : parcels.getBounds();
      if (bounds.isValid()) map.fitBounds(bounds, { padding: [20, 20] });
      propEl.dataset.antal = String(byId.size);
    });
  }
})();
