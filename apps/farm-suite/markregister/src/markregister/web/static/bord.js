// Season plan (the board): every change is worked out in the background (opdater.js), so the page
// keeps its place. Fields chosen on the map (kortpanel.js) get a crop together, and two chosen
// fields are ready to swap. Runs again after each replacement. No inline scripts (CSP).
(() => {
  "use strict";
  const form = document.getElementById("bord");
  if (!form) return;
  const work = () => window.mrOpdater.send(form, null, { handling: "regn" }, true);
  form.querySelectorAll("input[data-regn]").forEach((r) => {
    const out = r.parentElement.querySelector("output");
    r.addEventListener("input", () => { if (out) out.textContent = r.value; });
    r.addEventListener("change", work);
  });
  form.querySelectorAll("[name^=kode_], [name^=vandes_], [name^=efter_], [name^=kan_], [name^=mm_], [name^=laas_]")
    .forEach((el) => el.addEventListener("change", work));
  form.addEventListener("keydown", (e) => { // Enter in a field works it out; it must not save
    if (e.key === "Enter" && e.target.matches("input[name^=mm_]")) { e.preventDefault(); e.target.blur(); }
  });

  const bar = document.getElementById("valgbar");
  const crop = document.getElementById("valgt-afgroede");
  const map = document.getElementById("kortflade");
  const rows = () => [...form.querySelectorAll("tr[data-marknr]")].filter((tr) => map && map.kort && map.kort.chosen.has(tr.dataset.marknr));
  function show() {
    if (!document.contains(form)) { document.removeEventListener("mr:valg", show); return; }
    const c = rows();
    bar.hidden = !c.length;
    bar.querySelector('[data-field="antal"]').textContent = `${c.length} ${c.length === 1 ? "mark" : "marker"} valgt`;
    if (c.length === 2) [form.elements.byt_a.value, form.elements.byt_b.value] = c.map((tr) => tr.dataset.mark);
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
