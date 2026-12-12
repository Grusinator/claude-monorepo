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
