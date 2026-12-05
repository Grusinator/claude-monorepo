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

// <select data-autosubmit> and <input data-autosubmit>: submit the form when the value changes.
// (Inline onchange="" is blocked by our Content-Security-Policy.)
document.addEventListener("change", (event) => {
  const el = event.target;
  if (el instanceof HTMLElement && el.hasAttribute("data-autosubmit") && el.form) {
    el.form.requestSubmit();
  }
});

// Colour swatches: <span data-colour="#e2b54a">. Set via the DOM, since the CSP forbids style="".
document.querySelectorAll("[data-colour]").forEach((el) => {
  el.style.background = el.dataset.colour;
});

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
