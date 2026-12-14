// Drawing on a map, the same way on every page (PO 2026-12-13). Needs Leaflet + Leaflet-Geoman.
//
//   mrTegn.setup(map)                      Danish texts, snapping to corners and edges
//   mrTegn.draw(map, "Polygon"|"Line", { hint, onDone(layer), onCancel() })
//   mrTegn.edit(map, layer, { hint, onSave(layer), onCancel() })
//
// Both show a bar on the map with the hint and the buttons:
//   draw: Fortryd punkt (also Backspace / Ctrl+Z), Færdig, Annuller (also Esc)
//   edit: Fortryd (also Ctrl+Z), Slet punkter (tap a point to remove it), Gem, Annuller (also Esc)
// Only one drawing at a time per map: starting a new one cancels the old. Returns { end() }:
// end() closes the bar without calling onCancel (use it after a successful save).
(() => {
  "use strict";
  const SNAP = { snappable: true, snapDistance: 25 };
  const active = new WeakMap(); // map -> session

  function setup(map) {
    try { map.pm.setLang("da"); } catch (e) { /* language not bundled: English */ }
    map.pm.setGlobalOptions({ ...SNAP, allowSelfIntersection: false });
  }

  function bar(map, hint) {
    const box = L.DomUtil.create("div", "tegnebar", map.getContainer());
    L.DomEvent.disableClickPropagation(box);
    L.DomEvent.disableScrollPropagation(box);
    const text = document.createElement("p");
    text.textContent = hint || "";
    const row = document.createElement("div");
    row.className = "tegnebar-knapper";
    box.append(text, row);
    const add = (label, cls, onClick, title) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = cls;
      b.textContent = label;
      if (title) b.title = title;
      b.addEventListener("click", (e) => { e.preventDefault(); onClick(); });
      row.append(b);
      return b;
    };
    return { box, text, add };
  }

  function session(map, keys, onEnd) {
    const old = active.get(map);
    if (old) old.cancel();
    const onKey = (e) => {
      if (e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
      const k = keys[e.key === "z" && (e.ctrlKey || e.metaKey) ? "undo" : e.key];
      if (k) { e.preventDefault(); k(); }
    };
    document.addEventListener("keydown", onKey);
    const s = {
      closed: false,
      close() {
        if (s.closed) return;
        s.closed = true;
        document.removeEventListener("keydown", onKey);
        if (active.get(map) === s) active.delete(map);
        onEnd();
      },
    };
    active.set(map, s);
    return s;
  }

  function draw(map, shape, opts = {}) {
    const tool = () => map.pm.Draw[shape];
    const points = () => {
      const l = tool() && tool()._layer;
      return l ? l.getLatLngs().length : 0;
    };
    const ui = bar(map, opts.hint || (shape === "Line"
      ? "Tryk for hvert knæk. Tryk Færdig (eller dobbelttryk) for at slutte."
      : "Tryk for hvert hjørne. Tryk på det første punkt eller Færdig for at slutte."));
    const undo = ui.add("Fortryd punkt", "secondary", () => { if (points()) tool()._removeLastVertex(); refresh(); }, "Backspace eller Ctrl+Z");
    const finish = ui.add("Færdig", "primary", () => { if (points() >= (shape === "Line" ? 2 : 3)) tool()._finishShape(); });
    ui.add("Annuller", "link", () => cancel(), "Esc");
    function refresh() {
      const n = points();
      undo.disabled = n === 0;
      finish.disabled = n < (shape === "Line" ? 2 : 3);
    }
    const onClick = () => setTimeout(refresh, 0);
    const onCreate = (e) => {
      if (e.shape !== shape || s.closed) return;
      s.close();
      if (opts.onDone) opts.onDone(e.layer);
    };
    const s = session(map, { Escape: () => cancel(), Backspace: () => undo.click(), undo: () => undo.click() }, () => {
      map.off("click", onClick);
      map.off("pm:create", onCreate);
      map.off("pm:vertexadded", onClick);
      map.pm.disableDraw();
      ui.box.remove();
    });
    function cancel() {
      if (s.closed) return;
      s.close();
      if (opts.onCancel) opts.onCancel();
    }
    s.cancel = cancel;
    map.on("pm:create", onCreate);
    map.on("click", onClick);
    map.pm.enableDraw(shape, { ...SNAP, finishOn: shape === "Line" ? "dblclick" : null });
    if (tool() && tool()._layer) tool()._layer.on("pm:vertexadded", onClick);
    map.on("pm:vertexadded", onClick);
    refresh();
    return { end: () => s.close(), cancel };
  }

  function edit(map, layer, opts = {}) {
    const copy = () => JSON.parse(JSON.stringify(layer.getLatLngs()));
    const first = copy();
    const history = [first];
    let removing = false;
    const options = () => ({ allowSelfIntersection: false, ...SNAP, removeVertexOn: removing ? "click" : "contextmenu" });
    const ui = bar(map, opts.hint || "Træk i punkterne. Tryk på et midtpunkt for at tilføje et punkt.");
    const hint = ui.text.textContent;
    const undo = ui.add("Fortryd", "secondary", () => back(), "Ctrl+Z");
    const del = ui.add("Slet punkter", "secondary", () => {
      removing = !removing;
      del.classList.toggle("valgt", removing);
      del.setAttribute("aria-pressed", String(removing));
      ui.text.textContent = removing ? "Tryk på de punkter, der skal væk. Tryk Slet punkter igen for at flytte punkter." : hint;
      layer.pm.disable();
      layer.pm.enable(options());
    });
    del.setAttribute("aria-pressed", "false");
    ui.add("Gem", "primary", () => { if (opts.onSave) opts.onSave(layer); });
    ui.add("Annuller", "link", () => cancel(), "Esc");
    const changed = () => { history.push(copy()); undo.disabled = history.length < 2; };
    function back() {
      if (history.length < 2) return;
      history.pop();
      layer.pm.disable();
      layer.setLatLngs(history[history.length - 1]);
      layer.pm.enable(options());
      undo.disabled = history.length < 2;
    }
    const s = session(map, { Escape: () => cancel(), undo: back }, () => {
      layer.off("pm:edit", changed);
      layer.pm.disable();
      ui.box.remove();
    });
    function cancel() {
      if (s.closed) return;
      layer.pm.disable();
      layer.setLatLngs(first);
      s.close();
      if (opts.onCancel) opts.onCancel();
    }
    s.cancel = cancel;
    layer.on("pm:edit", changed);
    layer.pm.enable(options());
    undo.disabled = true;
    return { end: () => s.close(), cancel };
  }

  window.mrTegn = { setup, draw, edit };
})();
