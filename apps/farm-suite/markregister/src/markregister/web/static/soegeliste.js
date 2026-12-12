// Searchable lists (U6): <select data-soeg> becomes a field to type in, with the matching options
// below. The select stays in the form (hidden) and holds the value, so other scripts read and set
// it as before; without this script it is an ordinary list. No inline scripts (CSP).
//
// data-soeg="kode": the options' values are crop codes. On an option: data-kode="1" gives the
// crop code when the value is something else, and data-ord="…" gives more words to search in.
// data-ny="<id>" on the select: a button on the page that creates a missing one; it is also offered
// in the list when nothing is found.
(() => {
  "use strict";
  const native = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value");
  const lower = (s) => s.toLocaleLowerCase("da");
  const el = (tag, className, text) => {
    const e = document.createElement(tag);
    if (className) e.className = className;
    if (text) e.textContent = text;
    return e;
  };
  let count = 0;

  function choices(select) {
    const seen = new Set(); // a crop in use is also in its own group: keep the first
    return [...select.options].filter((o) => !o.disabled && !seen.has(o.value) && seen.add(o.value)).map((o) => {
      const codes = (o.dataset.kode || (select.dataset.soeg === "kode" ? o.value : "")).split(" ").filter(Boolean);
      return {
        value: o.value,
        text: o.text,
        codes,
        group: o.parentNode.nodeName === "OPTGROUP" ? o.parentNode.label : "",
        words: lower([o.text, o.dataset.ord || "", ...codes].join(" ")),
      };
    });
  }

  function search(all, query) {
    const words = lower(query).split(/\s+/).filter(Boolean);
    if (!words.length) return all;
    const codes = new Set(all.flatMap((c) => c.codes));
    // a number that is a crop code finds that crop only (1 is not 10, 11 and 101)
    return all.filter((c) => c.value !== "" && words.every((w) => (codes.has(w) ? c.codes.includes(w) : c.words.includes(w))));
  }

  function enhance(select) {
    const id = `soegeliste-${++count}`;
    const box = el("span", "soegeliste");
    const input = el("input");
    input.type = "text";
    for (const [k, v] of Object.entries({
      role: "combobox", autocomplete: "off", autocapitalize: "off", spellcheck: "false",
      "aria-autocomplete": "list", "aria-expanded": "false", "aria-controls": id,
    })) input.setAttribute(k, v);
    if (select.getAttribute("aria-label")) input.setAttribute("aria-label", select.getAttribute("aria-label"));
    input.required = select.required; // a hidden select cannot show "must be filled in"
    select.required = false;
    select.before(box);
    box.append(input, select); // the field first: the label belongs to the first one
    select.hidden = true;

    let list = null;
    let found = [];
    let active = -1;

    function sync() {
      const o = select.options[select.selectedIndex];
      const empty = !o || o.value === "";
      input.value = empty ? "" : o.text;
      input.placeholder = empty && o ? o.text : "";
      input.title = input.value;
      input.disabled = select.disabled;
    }

    function place() {
      if (!list) return;
      const r = input.getBoundingClientRect();
      const view = window.visualViewport; // smaller than the window when the phone's keyboard is up
      const top = view ? view.offsetTop : 0;
      const bottom = top + (view ? view.height : window.innerHeight);
      const width = Math.min(Math.max(r.width, 260), document.documentElement.clientWidth - 16);
      const below = bottom - r.bottom - 8;
      const above = r.top - top - 8;
      const up = below < 200 && above > below;
      list.style.width = `${width}px`;
      list.style.left = `${Math.max(8, Math.min(r.left, document.documentElement.clientWidth - width - 8))}px`;
      list.style.maxHeight = `${Math.max(96, Math.min(360, up ? above : below))}px`;
      list.style.top = `${up ? r.top - list.offsetHeight - 2 : r.bottom + 2}px`;
    }

    function mark(i) {
      const rows = list.querySelectorAll("[role=option]");
      if (rows[active]) rows[active].classList.remove("active");
      active = i;
      if (!rows[i]) { input.removeAttribute("aria-activedescendant"); return; }
      rows[i].classList.add("active");
      input.setAttribute("aria-activedescendant", rows[i].id);
      // scrollIntoView would also move the page
      const row = rows[i];
      if (row.offsetTop < list.scrollTop) list.scrollTop = row.offsetTop;
      else if (row.offsetTop + row.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = row.offsetTop + row.offsetHeight - list.clientHeight;
    }

    function render(query) {
      found = search(choices(select), query);
      const parts = [];
      let group = "";
      found.forEach((c, i) => {
        if (c.group !== group) {
          group = c.group;
          if (group) {
            const g = el("div", "soegeliste-gruppe", group);
            g.setAttribute("role", "presentation");
            parts.push(g);
          }
        }
        const row = el("div", "soegeliste-valg", c.text);
        row.id = `${id}-${i}`;
        row.dataset.i = i;
        row.setAttribute("role", "option");
        row.setAttribute("aria-selected", String(c.value === select.value));
        parts.push(row);
      });
      if (!found.length) {
        const none = el("div", "soegeliste-ingen", "Ingen fundet");
        none.setAttribute("role", "status");
        parts.push(none);
        const create = document.getElementById(select.dataset.ny || "");
        if (create) {
          const b = el("button", "secondary soegeliste-ny", create.textContent);
          b.type = "button";
          b.addEventListener("click", () => { close(); create.click(); });
          parts.push(b);
        }
      }
      list.replaceChildren(...parts);
      active = -1;
      place();
      mark(query ? 0 : found.findIndex((c) => c.value === select.value));
    }

    function open(query) {
      if (input.disabled) return;
      if (!list) {
        list = el("div", "soegeliste-liste");
        list.id = id;
        list.setAttribute("role", "listbox");
        list.addEventListener("mousedown", (e) => e.preventDefault()); // the field keeps the focus
        list.addEventListener("click", (e) => {
          e.preventDefault(); // the list is inside the label: no click on the field
          e.stopPropagation();
          const row = e.target.closest("[role=option]");
          if (!row) return;
          choose(found[Number(row.dataset.i)]);
          if (e.pointerType === "touch") input.blur(); // puts the phone's keyboard away
        });
        box.append(list);
        input.setAttribute("aria-expanded", "true");
        window.addEventListener("scroll", place, true);
        window.addEventListener("resize", place);
        if (window.visualViewport) window.visualViewport.addEventListener("resize", place);
      }
      render(query);
    }

    function close() { // also puts the chosen option's text back
      if (list) {
        list.remove();
        list = null;
        input.setAttribute("aria-expanded", "false");
        input.removeAttribute("aria-activedescendant");
        window.removeEventListener("scroll", place, true);
        window.removeEventListener("resize", place);
        if (window.visualViewport) window.visualViewport.removeEventListener("resize", place);
      }
      sync();
    }

    function choose(c) {
      const changed = c.value !== select.value;
      if (changed) native.set.call(select, c.value);
      close();
      if (!changed) return;
      select.dispatchEvent(new Event("input", { bubbles: true }));
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }

    input.addEventListener("click", () => { if (!list) { input.select(); open(""); } });
    input.addEventListener("focus", () => input.select());
    input.addEventListener("blur", close);
    // the form hears about the select, not about what is being typed
    input.addEventListener("input", (e) => { e.stopPropagation(); open(input.value.trim()); });
    input.addEventListener("change", (e) => e.stopPropagation());
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (!list) { open(""); return; }
        if (!found.length) return;
        const step = e.key === "ArrowDown" ? 1 : -1;
        mark(active < 0 ? (step > 0 ? 0 : found.length - 1) : (active + step + found.length) % found.length);
      } else if (e.key === "Enter" && list) {
        e.preventDefault(); // chooses; does not send the form
        if (found[active]) choose(found[active]);
      } else if (e.key === "Escape" && list) {
        e.preventDefault(); // closes the list, not the pop-up around it
        e.stopPropagation();
        close();
      }
    });

    // Other scripts set select.value, replace the options, disable the select or reset the form.
    Object.defineProperty(select, "value", {
      configurable: true,
      get() { return native.get.call(this); },
      set(v) { native.set.call(this, v); sync(); },
    });
    new MutationObserver(() => { if (!list) sync(); })
      .observe(select, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });
    if (select.form) select.form.addEventListener("reset", () => setTimeout(sync));
    window.addEventListener("pageshow", sync); // Back: the browser may put an earlier choice back
    sync();
  }

  const all = () => document.querySelectorAll("select[data-soeg]").forEach((s) => { if (!s.closest(".soegeliste")) enhance(s); });
  all();
  document.addEventListener("mr:indhold", all); // content replaced (opdater.js)
  window.mrSoegeliste = enhance; // for a select added later
})();
