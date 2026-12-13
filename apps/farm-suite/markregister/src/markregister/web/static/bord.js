// Season plan (the board): every change is worked out in the background (opdater.js), so the page
// keeps its place. Markgrænser chosen on the map (kortpanel.js) get a crop on all their areas
// together. Runs again after each replacement. No inline scripts (CSP).
(() => {
  "use strict";
  const form = document.getElementById("bord");
  if (!form) return;
  const work = () => window.mrOpdater.send(form, null, { handling: "regn" }, true);
  form.querySelectorAll("input[data-regn]").forEach((r) => r.addEventListener("change", work));
  // Own seed gives both the crop and the variety (as on Driftsplan before, PO 2026-12-13).
  form.querySelectorAll("select[name^=kode_]").forEach((s) => s.addEventListener("change", () => {
    const own = s.selectedOptions[0];
    if (!own || !own.dataset.kode) return;
    s.value = own.dataset.kode;
    const sort = form.elements[s.name.replace("kode_", "sort_")];
    if (sort) sort.value = own.dataset.sort || "";
  }, true));
  form.querySelectorAll("[name^=kode_], [name^=sort_], [name^=vandes_], [name^=efter_], [name^=kan_], [name^=mm_], [name^=laas_]")
    .forEach((el) => el.addEventListener("change", work));
  form.addEventListener("keydown", (e) => { // Enter in a field works it out; it must not save
    if (e.key === "Enter" && e.target.matches("input[name^=mm_], input[name^=sort_], input[name^=efter_], input[name^=n_]")) { e.preventDefault(); e.target.blur(); }
  });

  const bar = document.getElementById("valgbar");
  const crop = document.getElementById("valgt-afgroede");
  const map = document.getElementById("kortflade");
  const rows = () => [...form.querySelectorAll("tr[data-marknr]")].filter((tr) => map && map.kort && map.kort.chosen.has(tr.dataset.marknr));
  function show() {
    if (!document.contains(form)) { document.removeEventListener("mr:valg", show); return; }
    const c = rows();
    bar.hidden = !c.length;
    const n = new Set(c.map((tr) => tr.dataset.marknr)).size;
    bar.querySelector('[data-field="antal"]').textContent = `${n} ${n === 1 ? "markgrænse" : "markgrænser"} valgt (${c.length} ${c.length === 1 ? "område" : "områder"})`;
  }
  crop.addEventListener("change", () => {
    if (!crop.value) return;
    rows().forEach((tr) => { tr.querySelector("[name^=kode_]").value = crop.value; });
    work();
  });
  document.addEventListener("mr:valg", show);
  show();

  const costs = document.querySelector("#sidetal details"); // on a wide screen there is room
  if (costs && !costs.dataset.klar && !window.mrBordVist && matchMedia("(min-width: 1100px)").matches) costs.open = true;
  window.mrBordVist = true;
})();
