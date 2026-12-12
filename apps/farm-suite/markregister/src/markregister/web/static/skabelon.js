// The template form (S2): add and remove steps. No inline scripts (CSP).
(() => {
  "use strict";
  const list = document.getElementById("trinliste");
  const crop = document.querySelector('#skabelonform select[name="afgroede"]');
  if (crop.dataset.valgt) crop.value = crop.dataset.valgt;
  document.getElementById("nyt-trin").addEventListener("click", () => {
    const step = document.getElementById("tomt-trin").content.firstElementChild.cloneNode(true);
    list.append(step);
    step.querySelectorAll("select[data-soeg]").forEach((s) => window.mrSoegeliste(s));
    step.querySelector("select").focus();
  });
  list.addEventListener("click", (e) => {
    const b = e.target.closest("[data-fjern-trin]");
    if (b) b.closest(".trin").remove();
  });
})();
