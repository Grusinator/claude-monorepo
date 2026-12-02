// Register the service worker (needs HTTPS or localhost).
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch((err) => console.warn("SW:", err));
  });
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
