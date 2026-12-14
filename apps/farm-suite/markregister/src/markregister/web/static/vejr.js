// The forecast line (V5): "I dag 2–6 °C, 1,2 mm · i morgen …". Silent offline. No inline scripts (CSP).
(() => {
  "use strict";
  const el = document.getElementById("vejrprognose");
  if (!el) return;
  const fmt = (n, d = 0) => Number(n).toLocaleString("da-DK", { maximumFractionDigits: d });
  const names = ["I dag", "I morgen"];
  fetch(el.dataset.src).then((r) => (r.ok ? r.json() : { dage: [] })).then((data) => {
    const days = (data.dage || []).filter((d) => d.dato >= new Date().toISOString().slice(0, 10)).slice(0, 3);
    if (!days.length) return;
    el.textContent = "DMI: " + days.map((d, i) => {
      const name = names[i] || new Date(d.dato).toLocaleDateString("da-DK", { weekday: "long" });
      return `${name} ${fmt(d.min)}–${fmt(d.max)} °C, ${fmt(d.mm, 1)} mm`;
    }).join(" · ");
  }).catch(() => { /* offline */ });
})();
