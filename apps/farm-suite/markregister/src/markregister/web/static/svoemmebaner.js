// Swimlanes (S3): place the bands and marks, and show a pass when its mark is pressed, focused or
// pointed at. Without this script the marks are plain links to the pass. No inline scripts (CSP).
(() => {
  "use strict";
  const BAND = 22, MARK = 28, GAP = 4; // px, as in app.css
  document.querySelectorAll(".baner [data-left]").forEach((e) => {
    e.style.left = `${e.dataset.left}%`;
    if (e.dataset.width) e.style.width = `${e.dataset.width}%`;
  });
  document.querySelectorAll(".bane-tid[data-baner]").forEach((t) => {
    const top = GAP + Number(t.dataset.baand) * (BAND + 2);
    t.style.minHeight = `${Math.max(top + Number(t.dataset.baner) * (MARK + GAP), 48)}px`;
    t.querySelectorAll(".bane-baand").forEach((b) => { b.style.top = `${GAP + Number(b.dataset.bane) * (BAND + 2)}px`; });
    t.querySelectorAll(".bane-maerke").forEach((m) => { m.style.top = `${top + Number(m.dataset.bane) * (MARK + GAP)}px`; });
  });
  document.querySelector(".baner")?.classList.add("klar");

  const info = document.getElementById("bane-info");
  if (!info) return;
  const show = (mark) => {
    document.querySelectorAll(".bane-maerke.valgt").forEach((m) => m.classList.remove("valgt"));
    mark.classList.add("valgt");
    const link = document.createElement("a");
    link.href = mark.getAttribute("href");
    link.textContent = "Åbn i Plan";
    info.replaceChildren(`${mark.getAttribute("aria-label")} `, link);
  };
  document.querySelectorAll(".bane-maerke").forEach((m) => {
    m.addEventListener("focus", () => show(m));
    m.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") show(m); });
    m.addEventListener("click", (e) => {
      if (e.detail === 0 || e.ctrlKey || e.metaKey) return; // Enter opens the pass, as a link does
      e.preventDefault();
      show(m);
    });
  });
})();
