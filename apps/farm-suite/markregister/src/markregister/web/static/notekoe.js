// Photos for notes, waiting on the phone (D9). Loaded on every page, so any page sends what waits.
// A note lives in IndexedDB from the moment its first photo is taken until the server has it:
// { uuid, bruger, bedrift, aar, dato, taget, rettet, klar, lat, lon, noejagtig, emne, tekst,
//   fotos: [{ uuid, blob }], fejl }
// It is sent when it is finished (klar), or when nobody has touched it for ten minutes.
(() => {
  const me = document.querySelector('meta[name="mr-noter"]');
  if (!me || !("indexedDB" in window)) return;
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const MAX_PX = 2000;
  const MAX_PHOTOS = 5;
  const ALONE_MS = 10 * 60 * 1000;
  const KAMERA = ["/kamera", "/static/kamera.js", "/static/notekoe.js", "/static/app.js", "/static/soegeliste.js", "/static/opdater.js"];
  const mine = (n) => n.bruger === me.dataset.bruger && n.bedrift === me.dataset.bedrift;
  const tell = (name, detail) => document.dispatchEvent(new CustomEvent(name, { detail }));

  // --- the store ---
  let opened = null;
  function store(mode, work) {
    opened ||= new Promise((ok, no) => {
      const r = indexedDB.open("markregister-noter", 1);
      r.onupgradeneeded = () => r.result.createObjectStore("noter", { keyPath: "uuid" });
      r.onsuccess = () => ok(r.result);
      r.onerror = () => no(r.error);
    });
    return opened.then((db) => new Promise((ok, no) => {
      const t = db.transaction("noter", mode);
      const r = work(t.objectStore("noter"));
      t.oncomplete = () => ok(r.result);
      t.onabort = t.onerror = () => no(t.error || r.error);
    }));
  }
  const alle = () => store("readonly", (s) => s.getAll()).then((l) => l.sort((a, b) => a.taget - b.taget));
  const gem = (note) => store("readwrite", (s) => s.put(note));
  const slet = (uuid) => store("readwrite", (s) => s.delete(uuid));

  // --- taking a photo ---
  // Scaled down on the phone: a camera file can be larger than the server accepts, and it has GPS in it.
  async function shrink(file) {
    const img = await createImageBitmap(file);
    const scale = Math.min(1, MAX_PX / Math.max(img.width, img.height));
    const c = document.createElement("canvas");
    c.width = Math.round(img.width * scale);
    c.height = Math.round(img.height * scale);
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    img.close();
    const blob = await new Promise((ok) => c.toBlob(ok, "image/jpeg", 0.85));
    if (!blob) throw new Error("toBlob");
    return blob;
  }
  function today() {
    const d = new Date();
    return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, "0")).join("-");
  }
  // Adds the photo to the note, or starts a new one. Throws an Error with a text for the user.
  async function foto(file, note) {
    if (note && note.fotos.length >= MAX_PHOTOS) throw new Error(`Et notat kan have højst ${MAX_PHOTOS} billeder.`);
    let blob;
    try { blob = await shrink(file); } catch (e) { throw new Error("Filen kan ikke læses som et billede. Prøv igen."); }
    const now = Date.now();
    const next = note || {
      uuid: crypto.randomUUID(), bruger: me.dataset.bruger, bedrift: me.dataset.bedrift, aar: me.dataset.aar,
      dato: today(), taget: now, klar: false, lat: null, lon: null, noejagtig: null, emne: "", tekst: "", fotos: [],
    };
    const photo = { uuid: crypto.randomUUID(), blob };
    next.fotos.push(photo);
    next.rettet = now;
    try {
      await gem(next);
    } catch (e) {
      next.fotos.pop();
      throw new Error("Billedet kunne ikke gemmes. Telefonen mangler måske plads.");
    }
    if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});
    return next;
  }

  // --- sending ---
  let problem = ""; // why nothing is sent right now, for the camera page
  async function send(note) {
    const f = new FormData();
    f.set("klient_uuid", note.uuid);
    f.set("bedrift_id", note.bedrift);
    for (const k of ["aar", "dato", "emne", "tekst"]) f.set(k, note[k]);
    if (note.lat !== null) { f.set("lat", note.lat); f.set("lon", note.lon); }
    for (const p of note.fotos) f.append("fotos", p.blob, p.uuid);
    const r = await fetch("/api/notater", { method: "POST", headers: { "x-csrf-token": csrf }, body: f });
    if (r.ok) {
      const { id, sted } = await r.json();
      await slet(note.uuid);
      tell("mr-note-sendt", { id, sted });
      return true;
    }
    if (r.status === 422 || r.status === 413) { // sending it again would not help
      let why = "";
      try { why = (await r.json()).detail; } catch (e) { /* not JSON */ }
      await gem({ ...note, fejl: typeof why === "string" && why ? why : "Serveren kan ikke tage imod notatet." });
      return true;
    }
    problem = r.status === 401 || r.status === 403
      ? "Log ind igen for at sende. Billederne bliver på telefonen."
      : "Serveren svarer ikke rigtigt. Der prøves igen om lidt.";
    return false;
  }
  async function sendAll() {
    problem = "";
    const ready = (n) => mine(n) && !n.fejl && n.uuid !== api.aaben && (n.klar || Date.now() - n.rettet > ALONE_MS);
    try {
      for (const n of (await alle()).filter(ready)) if (!(await send(n))) break;
    } catch (e) { /* no connection: they wait */ }
    tell("mr-noter");
  }
  let running = null;
  function synk() {
    if (!navigator.onLine) { tell("mr-noter"); return Promise.resolve(); }
    // one page at a time, also when the app is open in two tabs
    const once = () => (navigator.locks ? navigator.locks.request("mr-noter", sendAll) : sendAll());
    running = (running || Promise.resolve()).then(once).catch(() => {});
    return running;
  }

  const api = { alle, gem, slet, foto, synk, mine, aaben: null, problem: () => problem, MAX_PHOTOS, ALONE_MS };
  window.mrNoter = api;

  // <input type="file" data-kamera>: outside the camera page the photo starts a note, which the camera page shows.
  document.addEventListener("change", async (event) => {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !("kamera" in input.dataset) || !input.files.length) return;
    const file = input.files[0];
    if (api.tagFoto) { await api.tagFoto(file, input); input.value = ""; return; }
    try {
      await foto(file, null);
      location.href = "/kamera";
    } catch (e) {
      input.value = "";
      window.alert(e.message);
    }
  });

  // Keep a copy of the camera page for the field, also when it has never been opened.
  async function keepCamera() {
    if (!("caches" in window) || !navigator.onLine) return;
    const c = await caches.open("markregister-drift-v1");
    await Promise.all(KAMERA.map(async (path) => {
      const r = await fetch(path, { headers: path === "/kamera" ? { accept: "text/html" } : {} });
      if (r.ok && !r.redirected) await c.put(path, r);
    }));
  }
  window.addEventListener("load", () => { synk(); keepCamera().catch(() => {}); });
  window.addEventListener("online", synk);
  setInterval(synk, 30000);
})();
