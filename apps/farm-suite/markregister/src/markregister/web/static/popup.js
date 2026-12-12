// Pop-up forms (U1): a button with data-dialog="<id>" opens <dialog id="<id>">; data-input="<id>"
// chooses that item in the form's input_id; [data-close] closes. A page that comes back with an
// error names its dialog in #aaben-dialog, which then opens again. No inline scripts (CSP).
(() => {
  "use strict";
  const open = (id, input) => {
    const d = document.getElementById(id);
    if (!d || typeof d.showModal !== "function") return;
    const select = d.querySelector('select[name="input_id"]');
    if (select && input) select.value = input;
    if (!d.open) d.showModal();
    const first = d.querySelector("input:not([type=hidden]), select, textarea");
    if (first && !input) first.focus();
  };
  document.querySelectorAll("[data-dialog]").forEach((b) =>
    b.addEventListener("click", () => open(b.dataset.dialog, b.dataset.input)));
  document.querySelectorAll("dialog [data-close]").forEach((b) =>
    b.addEventListener("click", () => b.closest("dialog").close()));
  // a click on the backdrop closes too
  document.querySelectorAll("dialog.popup").forEach((d) => d.addEventListener("click", (e) => {
    if (e.target === d) d.close();
  }));
  const again = document.getElementById("aaben-dialog");
  if (again && again.dataset.id) open(again.dataset.id);
})();
