// Fertiliser page: fill a new type from a standard type, and show % or kg per t. No inline scripts (CSP).
(() => {
  "use strict";
  const form = document.getElementById("nytype");
  if (!form) return;
  const presets = JSON.parse(form.dataset.presets);
  const f = form.elements;
  const q = (name) => form.querySelector(`[data-field="${name}"]`);
  function kind() {
    const manure = f.type.value === "husdyrgoedning";
    q("indhold-tekst").textContent = manure ? "Indhold i kg pr. t (eller m³)" : "Indhold i % (kg pr. 100 kg)";
    q("udnyttelse").hidden = !manure;
    q("husdyr_art").hidden = !manure;
  }
  f.type.addEventListener("change", () => {
    f.enhed.value = f.type.value === "husdyrgoedning" ? "t" : "kg";
    kind();
  });
  q("standard").addEventListener("change", (e) => {
    const p = presets[Number(e.target.value)];
    if (!p) return;
    f.navn.value = p.navn;
    f.type.value = p.type;
    f.enhed.value = p.enhed;
    for (const k of ["n", "p", "k", "s"]) f[k].value = p[k] ? String(p[k]).replace(".", ",") : "";
    f.udnyttelse.value = p.udnyttelse || "";
    if (p.art) f.husdyr_art.value = p.art;
    kind();
  });
  kind();
})();
