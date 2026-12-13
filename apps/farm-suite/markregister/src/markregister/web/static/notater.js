// Notes (PO 2026-12-13): the photo is the first step of "Nyt notat"; show what was taken.
(() => {
  "use strict";
  const input = document.querySelector("#nytnotat [data-foto]");
  if (!input) return;
  const text = document.querySelector("#nytnotat [data-foto-tekst]");
  const img = document.querySelector("#nytnotat [data-foto-vis]");
  input.addEventListener("change", () => {
    const f = input.files && input.files[0];
    if (img.src) URL.revokeObjectURL(img.src);
    img.hidden = !f;
    if (f) img.src = URL.createObjectURL(f);
    text.textContent = f ? "Tag et andet billede" : "Tag billede";
  });
})();
