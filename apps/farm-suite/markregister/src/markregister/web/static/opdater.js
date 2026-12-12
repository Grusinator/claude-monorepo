// Saving without a page load (P11): a form in the page's content is sent in the background, and the
// content is replaced by the answer's. The scroll position, scrolled tables and open details stay.
// Without this script (or with data-fuld on the form) forms work as ordinary ones.
// After a replacement "mr:indhold" is sent on the document, and the page's own scripts run again.
// No inline scripts (CSP).
(() => {
  "use strict";
  const PARTS = ["sidetal", "indhold"]; // the ids replaced, when both pages have them
  const toast = document.getElementById("kvittering");
  let timer = 0;

  function say(text, error) {
    if (!toast || !text) return;
    clearTimeout(timer);
    toast.textContent = text;
    toast.classList.toggle("error", Boolean(error));
    toast.hidden = false;
    timer = setTimeout(() => { toast.hidden = true; }, error ? 9000 : 4000);
  }

  // Where the user is: the window, the scrolled boxes, open details and the field in use.
  const boxes = () => [...document.querySelectorAll(PARTS.map((id) => `#${id} .tablewrap`).join(","))];
  const details = () => [...document.querySelectorAll(PARTS.map((id) => `#${id} details`).join(","))];
  function place(form) {
    const a = document.activeElement;
    return {
      y: window.scrollY,
      boxes: boxes().map((b) => [b.scrollTop, b.scrollLeft]),
      open: details().map((d) => d.open && !(form && d.contains(form))),
      focus: a && a.name && a.form ? { name: a.name, type: a.type, value: a.value } : null,
    };
  }
  function putBack(p, sent) {
    const d = details();
    if (d.length === p.open.length) d.forEach((x, i) => { if (p.open[i]) x.open = true; });
    boxes().forEach((b, i) => { if (p.boxes[i]) [b.scrollTop, b.scrollLeft] = p.boxes[i]; });
    if (p.focus) {
      const again = document.querySelector(`#indhold [name="${CSS.escape(p.focus.name)}"]`);
      if (again && again.type === p.focus.type && again.type !== "hidden") {
        // typed after the form was sent: keep it
        if (sent && /^(text|number|date)$/.test(again.type) && sent.get(p.focus.name) !== p.focus.value) again.value = p.focus.value;
        again.focus({ preventScroll: true });
      }
    }
    window.scrollTo(window.scrollX, p.y);
  }

  function rerun(doc) {
    document.querySelectorAll("#sidescripts script[src]").forEach((s) => s.remove());
    doc.querySelectorAll("#sidescripts script[src]").forEach((s) => {
      const src = s.getAttribute("src");
      if (src.includes("/vendor/") && document.querySelector(`script[src="${src}"]`)) return;
      if (src.includes("/vendor/") && window.L) return;
      const again = document.createElement("script");
      again.src = src;
      again.async = false;
      document.getElementById("sidescripts").append(again);
    });
  }

  function replace(doc, form, sent) {
    const p = place(form);
    for (const id of PARTS) {
      const [now, next] = [document.getElementById(id), doc.getElementById(id)];
      if (now && next) now.replaceChildren(...next.childNodes);
    }
    document.title = doc.title || document.title;
    document.dispatchEvent(new CustomEvent("mr:indhold"));
    putBack(p, sent);
    rerun(doc);
    const error = document.querySelector("#indhold .error[role=alert]:not([hidden])");
    const done = document.querySelector("#indhold .mapmsg[role=status]:not([hidden])");
    if (error) say(error.textContent.trim(), true);
    else if (done) say(done.textContent.trim());
  }

  let last = 0; // a later request wins: its form holds the earlier change too
  let saving = false;
  // extra: fields added to the form; quiet: only recalculates, so a newer one may overtake it
  async function send(form, submitter, extra, quiet) {
    if (saving) return;
    const no = ++last;
    saving = !quiet;
    const data = new FormData(form, submitter && submitter.name ? submitter : undefined);
    for (const [k, v] of Object.entries(extra || {})) data.set(k, v);
    const post = form.method === "post";
    const url = new URL((submitter && submitter.getAttribute("formaction")) || form.getAttribute("action") || location.href, location.href);
    const content = document.getElementById("indhold");
    content.setAttribute("aria-busy", "true");
    try {
      let r;
      if (post) {
        const body = form.enctype === "multipart/form-data" ? data : new URLSearchParams(data);
        r = await fetch(url, { method: "POST", body });
      } else {
        url.search = new URLSearchParams(data).toString();
        r = await fetch(url);
      }
      const at = new URL(r.url || url, location.href);
      if (r.redirected && at.pathname !== location.pathname) { location.assign(at); return; }
      const html = (r.headers.get("content-type") || "").includes("text/html");
      const doc = html ? new DOMParser().parseFromString(await r.text(), "text/html") : null;
      if (no !== last) return;
      if (!doc || !doc.getElementById("indhold")) {
        const answer = html ? {} : await r.json().catch(() => ({}));
        const why = typeof answer.detail === "string" ? answer.detail : "Opdatér siden, og prøv igen.";
        say(`Det lykkedes ikke. ${why}`, true);
        return;
      }
      if (r.redirected || !post) {
        at.searchParams.delete("besked");
        history.replaceState(history.state, "", at);
      }
      replace(doc, form, data);
    } catch (e) {
      if (no === last) say(post ? "Ingen forbindelse. Intet er gemt." : "Ingen forbindelse.", true);
    } finally {
      if (!quiet) saving = false;
      if (no === last) content.removeAttribute("aria-busy");
    }
  }

  // Runs on window, after the page's own handlers (confirm, forms sent by a script).
  window.addEventListener("submit", (event) => {
    const form = event.target;
    if (event.defaultPrevented || !(form instanceof HTMLFormElement)) return;
    if (!form.closest("#indhold") || form.hasAttribute("data-fuld") || form.target) return;
    if (form.method === "dialog") return;
    const action = new URL(form.getAttribute("action") || location.href, location.href);
    if (action.origin !== location.origin) return;
    if (form.method !== "post" && action.pathname !== location.pathname) return;
    event.preventDefault();
    send(form, event.submitter);
  });

  window.mrOpdater = { send, say };
})();
