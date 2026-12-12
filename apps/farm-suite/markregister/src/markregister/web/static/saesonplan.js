// The table of areas on Markplan (P4, P11): each change of crop, variety or catch crop is saved at
// once. plan.js holds the choice of areas and calls mrOmraadetabel for a fresh table.
// No inline scripts (CSP).
window.mrOmraadetabel = (table, saved) => {
  "use strict";
  const aar = table.dataset.aar;
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const options = document.getElementById("afgroeder").content;
  table.querySelectorAll("tr[data-omraade]").forEach((tr) => {
    const input = (name) => tr.querySelector(`[name="${name}"]`);
    const [crop, variety, catchCrop] = ["kode", "sort", "efterafgroede"].map(input);
    const note = tr.querySelector('[data-field="besked"]');
    crop.replaceChildren(options.cloneNode(true));
    crop.value = crop.dataset.valgt;
    if (!crop.closest(".soegeliste")) window.mrSoegeliste(crop);
    let queue = Promise.resolve(); // one save at a time per area, in order

    async function save(body) {
      let error = "Ingen forbindelse.";
      try {
        const r = await fetch(`/api/plan/${aar}/afgroede`, {
          method: "POST",
          headers: { "content-type": "application/json", "x-csrf-token": csrf },
          body: JSON.stringify(body),
        });
        const data = await r.json().catch(() => ({}));
        error = r.ok && data.omraader ? "" : (data.detail || "Opdatér siden, og prøv igen.");
      } catch (e) { /* offline */ }
      note.textContent = error ? `Ikke gemt. ${error}` : "Gemt";
      note.classList.toggle("error", Boolean(error));
      if (!error) await saved().catch(() => {});
    }

    const changed = () => {
      const on = Boolean(crop.value);
      variety.disabled = catchCrop.disabled = !on;
      if (!on) variety.value = catchCrop.value = "";
      tr.querySelector('[data-field="kode"]').textContent = crop.value || "–";
      note.classList.remove("error");
      note.textContent = "Gemmer …";
      const body = { omraader: [Number(tr.dataset.omraade)], kode: crop.value, sort: variety.value, efterafgroede: catchCrop.value };
      queue = queue.then(() => save(body));
    };
    crop.addEventListener("change", () => {
      const own = crop.selectedOptions[0]; // own seed gives both code and variety
      variety.value = (own && own.dataset.sort) || ""; // a variety belongs to its crop
      if (own && own.dataset.kode) crop.value = own.dataset.kode;
      changed();
    });
    variety.addEventListener("change", changed);
    catchCrop.addEventListener("change", changed);
  });
};
