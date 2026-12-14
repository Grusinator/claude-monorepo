// The camera page (D9): the note being made (its photos are already safe on the phone), and what waits.
(() => {
  const noter = window.mrNoter;
  const box = document.getElementById("kamera");
  if (!box) return;
  const msg = document.getElementById("kamerabesked");
  if (!noter) {
    msg.hidden = false;
    msg.textContent = "Du har kun læseadgang, eller browseren kan ikke gemme billeder på telefonen.";
    return;
  }
  const $ = (sel) => box.querySelector(sel);
  const draft = $("#kladde");
  const start = $("#start");
  const text = draft.querySelector("textarea");
  const place = $("[data-sted]");
  const thumbs = $("[data-billeder]");
  const MAX_M = 100; // a less precise position could pick the neighbouring field
  const BETTER_MS = 30000; // after that you may have walked on
  let note = null;

  // Results go to the shared notifications (app.js); a "… working" text stays in the page.
  function say(text, kind = "") {
    if (window.mrBesked && text && !/…$/.test(text)) { msg.hidden = true; window.mrBesked(text, kind); return; }
    msg.hidden = !text;
    msg.className = "mapmsg " + kind;
    msg.textContent = text;
  }
  function save() {
    if (!note) return Promise.resolve();
    note.rettet = Date.now();
    return noter.gem(note).catch(() => say("Kunne ikke gemme på telefonen. Mangler den plads?", "error"));
  }

  // --- the position: the best one from the first half minute ---
  let watch = null;
  function stopWatch() {
    if (watch !== null) navigator.geolocation.clearWatch(watch);
    watch = null;
  }
  function showPlace(t) {
    if (note && note.lat !== null) place.textContent = `Position fundet (± ${Math.round(note.noejagtig)} m).`;
    else place.textContent = t;
  }
  function findPlace() {
    stopWatch();
    if (!("geolocation" in navigator)) { showPlace("Telefonen kan ikke give en position."); return; }
    if (Date.now() - note.taget > BETTER_MS) { showPlace("Uden position. Notatet kobles ikke til en mark."); return; }
    showPlace("Finder position …");
    watch = navigator.geolocation.watchPosition(
      ({ coords }) => {
        if (!note) { stopWatch(); return; }
        if (Date.now() - note.taget > BETTER_MS) {
          stopWatch();
          showPlace("Positionen er for upræcis. Notatet kobles ikke til en mark.");
          return;
        }
        if (coords.accuracy <= MAX_M && (note.noejagtig === null || coords.accuracy < note.noejagtig)) {
          note.lat = coords.latitude;
          note.lon = coords.longitude;
          note.noejagtig = coords.accuracy;
          save();
        }
        showPlace(`Positionen er upræcis (± ${Math.round(coords.accuracy)} m). Vent lidt …`);
      },
      (err) => showPlace(err.code === 1 ? "Position er ikke tilladt i browseren. Notatet kobles ikke til en mark."
        : "Ingen position lige nu."),
      { enableHighAccuracy: true, timeout: BETTER_MS, maximumAge: 5000 },
    );
  }

  // --- the note being made ---
  async function drawThumbs() {
    const made = await Promise.all(note.fotos.map(async ({ blob }) => {
      const img = await createImageBitmap(blob);
      const c = document.createElement("canvas"); // not <img src="blob:">: the CSP does not allow it
      const side = Math.min(img.width, img.height);
      c.width = c.height = 220;
      c.getContext("2d").drawImage(img, (img.width - side) / 2, (img.height - side) / 2, side, side, 0, 0, 220, 220);
      img.close();
      return c;
    }));
    made.forEach((c, i) => { c.setAttribute("role", "img"); c.setAttribute("aria-label", `Billede ${i + 1}`); });
    thumbs.replaceChildren(...made);
    const full = note.fotos.length >= noter.MAX_PHOTOS;
    const more = $("[data-flere]");
    more.querySelector("input").disabled = full;
    more.classList.toggle("disabled", full);
    more.querySelector("span").textContent = full ? `${noter.MAX_PHOTOS} billeder er det højeste` : "Et billede mere";
  }
  async function show(n) {
    const isNew = !note;
    note = n;
    noter.aaben = n.uuid; // not sent while it is open here
    start.hidden = true;
    draft.hidden = false;
    if (isNew) {
      text.value = n.tekst;
      draft.querySelectorAll("[name=emne]").forEach((r) => { r.checked = r.value === n.emne; });
      findPlace();
    }
    await drawThumbs();
  }
  function close() {
    stopWatch();
    note = null;
    noter.aaben = null;
    draft.hidden = true;
    start.hidden = false;
  }
  noter.tagFoto = async (file) => {
    say("");
    try {
      await show(await noter.foto(file, note));
    } catch (e) {
      say(e.message, "error");
    }
  };
  text.addEventListener("input", () => { if (note) { note.tekst = text.value; save(); } });
  draft.addEventListener("change", (e) => {
    if (note && e.target.name === "emne") { note.emne = e.target.value; save(); }
  });
  draft.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!note) return;
    note.tekst = text.value;
    note.klar = true;
    await save();
    close();
    say(navigator.onLine ? "Sender …" : "Gemt på telefonen. Sendes, når der er net.");
    noter.synk();
  });
  $("[data-kasser]").addEventListener("click", async () => {
    if (!note || !window.confirm("Kassér notatet og dets billeder?")) return;
    const { uuid } = note;
    close();
    await noter.slet(uuid);
    say("");
    list();
  });

  // --- what waits on the phone ---
  async function list() {
    const all = (await noter.alle()).filter((n) => !note || n.uuid !== note.uuid);
    const bad = all.filter((n) => noter.mine(n) && n.fejl);
    const wait = all.filter((n) => noter.mine(n) && !n.fejl).length;
    const other = all.filter((n) => !noter.mine(n)).length;
    const lines = [];
    if (wait) lines.push(`${wait} ${wait === 1 ? "notat" : "notater"} venter på at blive sendt.`);
    if (wait && noter.problem()) lines.push(noter.problem());
    if (other) lines.push(`${other} på telefonen er fra en anden bruger eller bedrift og sendes, når der skiftes tilbage.`);
    const p = $("[data-venter]");
    p.textContent = lines.join(" ");
    p.hidden = !lines.length;
    $("[data-fejlede]").replaceChildren(...bad.map((n) => {
      const li = document.createElement("li");
      li.className = "workcard";
      const why = document.createElement("div");
      why.textContent = `Ikke sendt (${n.dato}): ${n.fejl}`;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "secondary small";
      b.textContent = "Slet";
      b.addEventListener("click", async () => {
        if (window.confirm("Slet notatet og dets billeder fra telefonen?")) { await noter.slet(n.uuid); list(); }
      });
      li.append(why, b);
      return li;
    }));
  }
  document.addEventListener("mr-noter", list);
  document.addEventListener("mr-note-sendt", (e) => {
    const { sted } = e.detail;
    say(/^uden /.test(sted) ? `Gemt ${sted}.` : `Gemt i ${sted}.`);
  });
  const offline = () => { $("[data-offline]").hidden = navigator.onLine; };
  window.addEventListener("online", offline);
  window.addEventListener("offline", offline);
  offline();

  // Continue the note that was being made: from another page's camera button, or when Android closed
  // the browser while the camera was open.
  noter.alle().then((all) => {
    const open = all.filter((n) => noter.mine(n) && !n.klar && !n.fejl && Date.now() - n.rettet < noter.ALONE_MS).pop();
    return open && !note ? show(open) : null;
  }).then(list);
})();
