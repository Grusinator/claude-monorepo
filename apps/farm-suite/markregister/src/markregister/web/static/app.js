// Notifications (one look on every page): window.mrBesked(text, kind) shows a message in the corner
// that goes away by itself. kind: "" or "ok" (5 s), "warn" (8 s), "error" (12 s). Hovering keeps it;
// × closes it. Pages render server messages as <p data-besked="ok|warn|error"> (the besked() helper
// in the templates); they are moved here when the page loads or its content is replaced.
(() => {
  const TIME = { "": 5000, ok: 5000, warn: 8000, error: 12000 };
  function stack() {
    let s = document.getElementById("beskeder");
    if (!s) {
      s = document.createElement("div");
      s.id = "beskeder";
      s.setAttribute("aria-live", "polite");
      document.body.append(s);
    }
    return s;
  }
  function besked(text, kind = "") {
    text = String(text || "").trim();
    if (!text) return null;
    const s = stack();
    for (const old of s.children) if (old.dataset.tekst === text) old.remove(); // no doubles
    const box = document.createElement("div");
    box.className = `besked ${kind || "ok"}`;
    box.dataset.tekst = text;
    box.setAttribute("role", kind === "error" ? "alert" : "status");
    const p = document.createElement("span");
    p.textContent = text;
    const x = document.createElement("button");
    x.type = "button";
    x.className = "luk";
    x.setAttribute("aria-label", "Luk beskeden");
    x.textContent = "×";
    box.append(p, x);
    s.append(box);
    while (s.children.length > 4) s.firstElementChild.remove();
    let timer = 0;
    const close = () => { clearTimeout(timer); box.classList.add("vaek"); setTimeout(() => box.remove(), 250); };
    const start = () => { timer = setTimeout(close, TIME[kind] ?? 5000); };
    x.addEventListener("click", close);
    box.addEventListener("mouseenter", () => clearTimeout(timer));
    box.addEventListener("mouseleave", start);
    start();
    return box;
  }
  window.mrBesked = besked;
  const pickUp = () => document.querySelectorAll("[data-besked]").forEach((el) => {
    besked(el.textContent, el.dataset.besked);
    el.remove();
  });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", pickUp);
  else pickUp();
  document.addEventListener("mr:indhold", pickUp);
  // ?besked=... after a redirect (the page shows it): taken out of the address, so a reload is quiet
  const url = new URL(location.href);
  if (url.searchParams.has("besked")) {
    url.searchParams.delete("besked");
    history.replaceState(history.state, "", url);
  }
})();

// Register the service worker (needs HTTPS or localhost).
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch((err) => console.warn("SW:", err));
  });
}

// Logged out (or not logged in): the copy of the Drift page kept for offline use is deleted, so
// the farm's data does not stay on the phone. Recordings not yet sent (localStorage) are kept.
if (location.pathname === "/login" && "caches" in window) {
  caches.delete("markregister-drift-v1").catch(() => {});
}

// The tabs of a group (U8): on a phone the row scrolls, so bring the open page's tab into view.
for (const tab of document.querySelectorAll('.faner [aria-current="page"]')) {
  const row = tab.parentElement;
  row.scrollLeft = tab.offsetLeft - row.offsetLeft - (row.clientWidth - tab.offsetWidth) / 2;
}

// <select data-autosubmit> and <input data-autosubmit>: submit the form when the value changes.
// (Inline onchange="" is blocked by our Content-Security-Policy.)
document.addEventListener("change", (event) => {
  const el = event.target;
  if (el instanceof HTMLElement && el.hasAttribute("data-autosubmit") && el.form) {
    el.form.requestSubmit();
  }
});

// Colour swatches: <span data-colour="#e2b54a">. Set via the DOM, since the CSP forbids style="".
const mrColours = () => document.querySelectorAll("[data-colour]").forEach((el) => {
  el.style.background = el.dataset.colour;
});
mrColours();
document.addEventListener("mr:indhold", mrColours); // content replaced (opdater.js)

// The map view follows you: switching year or page keeps where you were looking (this tab only).
window.mrKortvisning = {
  key: "markregister-kortvisning",
  // Set the saved view on a new map. Returns true if there was one (then do not zoom to fit).
  restore(map) {
    try {
      const v = JSON.parse(sessionStorage.getItem(this.key) || "null");
      if (v && v.center && v.zoom) { map.setView(v.center, v.zoom); return true; }
    } catch (e) { /* nothing saved */ }
    return false;
  },
  // Save the view whenever the map stops moving.
  remember(map) {
    map.on("moveend", () => {
      sessionStorage.setItem(this.key, JSON.stringify({ center: map.getCenter(), zoom: map.getZoom() }));
    });
  },
};

// <button data-print>: open the print dialog (inline onclick is blocked by the CSP).
document.addEventListener("click", (event) => {
  const el = event.target;
  if (el instanceof HTMLElement && el.closest("[data-print]")) window.print();
});

// Fields that are each other's alternative (D5: t in all or t per ha): typing in one empties the others.
document.addEventListener("input", (e) => {
  const names = e.target.dataset ? e.target.dataset.clears : null;
  if (!names || !e.target.form || !e.target.value) return;
  for (const name of names.split(" ")) {
    const other = e.target.form.elements[name];
    if (other) other.value = "";
  }
});

// <button data-geo>: put the phone's position in the form's lat/lon fields (D7 notes, D8 "Her").
// A [data-geo-status] element in the form says what happened. data-geo-auto: ask when the page opens.
function mrPosition(form, done) {
  const status = form.querySelector("[data-geo-status]");
  const say = (t) => { if (status) status.textContent = t; };
  if (!("geolocation" in navigator)) { say("Telefonen kan ikke give en position."); return; }
  say("Finder position …");
  navigator.geolocation.getCurrentPosition(
    (p) => {
      form.elements.lat.value = p.coords.latitude.toFixed(6);
      form.elements.lon.value = p.coords.longitude.toFixed(6);
      say(`Position fundet (± ${Math.round(p.coords.accuracy)} m).`);
      if (done) done(p);
    },
    (err) => say(err.code === 1 ? "Position er ikke tilladt i browseren." : "Ingen position lige nu."),
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 },
  );
}
window.mrPosition = mrPosition;
document.addEventListener("click", (event) => {
  const b = event.target instanceof HTMLElement ? event.target.closest("[data-geo]") : null;
  if (b && b.form) { event.preventDefault(); mrPosition(b.form); }
});
const mrGeoAuto = () => document.querySelectorAll("[data-geo-auto]").forEach((b) => { if (b.form) mrPosition(b.form); });
mrGeoAuto();
document.addEventListener("mr:indhold", mrGeoAuto);

// <form data-confirm="Slet notatet?">: ask before sending.
document.addEventListener("submit", (event) => {
  const msg = event.target.dataset ? event.target.dataset.confirm : null;
  if (msg && !window.confirm(msg)) event.preventDefault();
});

// A field chosen on a map: bring its row into view inside the scrolling table (.rul). The page itself
// does not move, so the map stays under the finger.
window.mrVisRaekke = (tr) => {
  const box = tr && tr.closest(".rul");
  if (!box) return;
  const [b, r] = [box.getBoundingClientRect(), tr.getBoundingClientRect()];
  const head = box.querySelector("thead");
  const top = b.top + (head ? head.offsetHeight : 0);
  if (r.top < top) box.scrollTop -= top - r.top;
  else if (r.bottom > b.bottom) box.scrollTop += Math.min(r.bottom - b.bottom, r.top - top);
};

// The legend on every map (one look everywhere): window.mrSignatur(map, items) puts a box in the map's
// corner that can be folded away. items: [{ label, colour, kind }] with kind "flade" (filled area),
// "linje" (outline), "stiplet" (dashed outline) or "prik" (point). Returns { set(items) } for maps whose
// content changes. mrSignatur.afgroeder(features) gives the crop groups present (properties.gruppe).
window.mrSignatur = (map, items) => {
  const box = L.DomUtil.create("details", "signatur leaflet-bar");
  box.open = window.matchMedia("(min-width: 700px)").matches && sessionStorage.getItem("mr-signatur") !== "lukket";
  box.addEventListener("toggle", () => sessionStorage.setItem("mr-signatur", box.open ? "aaben" : "lukket"));
  const head = document.createElement("summary");
  head.textContent = "Signaturer";
  const list = document.createElement("ul");
  box.append(head, list);
  L.DomEvent.disableClickPropagation(box);
  L.DomEvent.disableScrollPropagation(box);
  const control = L.control({ position: "bottomleft" });
  control.onAdd = () => box;
  control.addTo(map);
  function set(next) {
    list.replaceChildren(...next.filter(Boolean).map((it) => {
      const li = document.createElement("li");
      const s = document.createElement("span");
      s.className = `tegn ${it.kind || "flade"}`;
      if (it.kind === "linje" || it.kind === "stiplet") s.style.borderColor = it.colour;
      else s.style.background = it.colour;
      li.append(s, document.createTextNode(it.label));
      return li;
    }));
  }
  set(items || []);
  return { set };
};
window.mrSignatur.afgroeder = (features) => {
  let groups = {};
  try { groups = JSON.parse(document.querySelector('meta[name="mr-afgroedegrupper"]').content); } catch (e) { /* none */ }
  const present = new Set(features.map((f) => f.properties.gruppe || ""));
  const out = Object.entries(groups).filter(([g]) => present.has(g)).map(([, [label, colour]]) => ({ label, colour }));
  if (present.has("")) out.push({ label: "Ingen afgrøde", colour: "#9ca3af" });
  return out;
};
