// Season plan: each change of crop, variety or catch crop is saved at once; ticked areas go on to
// the planning page (a new pass) or the copy page. No inline scripts (CSP).
(() => {
  "use strict";
  const table = document.getElementById("saesonplan");
  if (!table) return;
  const aar = table.dataset.aar;
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const rows = [...table.querySelectorAll("tr[data-omraade]")];
  const options = document.getElementById("afgroeder").content;

  // --- crops ---
  let refreshNo = 0;
  async function refreshTotals() {
    const no = ++refreshNo;
    const r = await fetch(`/plan/saeson?saeson=${aar}`);
    const page = new DOMParser().parseFromString(await r.text(), "text/html");
    const fresh = page.getElementById("afgroedetotal");
    if (!fresh || no !== refreshNo) return; // a later change is on its way
    fresh.querySelectorAll("[data-colour]").forEach((s) => { s.style.backgroundColor = s.dataset.colour; });
    document.getElementById("afgroedetotal").replaceWith(document.adoptNode(fresh));
  }

  rows.forEach((tr) => {
    const input = (name) => tr.querySelector(`[name="${name}"]`);
    const [crop, variety, catchCrop] = ["kode", "sort", "efterafgroede"].map(input);
    const note = tr.querySelector('[data-field="besked"]');
    crop.replaceChildren(options.cloneNode(true));
    crop.value = crop.dataset.valgt;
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
      if (!error) await refreshTotals().catch(() => {});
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

  // --- choosing areas ---
  const menu = document.getElementById("planlaeg");
  const copy = document.getElementById("kopier");
  const template = document.getElementById("skabelon");
  const all = document.getElementById("vaelgalle");
  const box = (tr) => tr.querySelector('[name="valgt"]');
  const chosen = () => rows.filter((tr) => box(tr).checked);
  function refresh() {
    const c = chosen();
    const ha = c.reduce((s, tr) => s + Number(tr.dataset.ha), 0);
    document.getElementById("saesonvalg").textContent = c.length
      ? `${c.length} ${c.length === 1 ? "område" : "områder"} valgt · ${ha.toLocaleString("da-DK", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ha`
      : "Ingen områder valgt.";
    menu.classList.toggle("disabled", !c.length);
    if (!c.length) menu.open = false;
    copy.disabled = template.disabled = !c.length;
    all.textContent = c.length === rows.length ? "Ryd valg" : "Vælg alle";
  }
  const query = () => new URLSearchParams([["aar", aar], ...chosen().map((tr) => ["omraade", tr.dataset.omraade])]);
  rows.forEach((tr) => box(tr).addEventListener("change", refresh));
  all.addEventListener("click", () => {
    const on = chosen().length !== rows.length;
    rows.forEach((tr) => { box(tr).checked = on; });
    refresh();
  });
  menu.addEventListener("toggle", () => { if (menu.open && menu.classList.contains("disabled")) menu.open = false; });
  menu.querySelectorAll("[data-koersel]").forEach((b) => b.addEventListener("click", () => {
    const q = query();
    q.set("koersel", b.dataset.koersel);
    location.assign(`/plan?${q}`);
  }));
  template.addEventListener("click", () => location.assign(`/plan/skabelon?${query()}`));
  copy.addEventListener("click", () => location.assign(`/plan/kopier?${query()}`));
  window.addEventListener("pageshow", refresh); // Back: the browser may keep the ticks
  refresh();
})();
