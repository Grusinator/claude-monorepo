// UI MOCK: the app's frame (top bar, tabs, map panel) built in the browser, with fake saving.
(function () {
  "use strict";
  var M = window.MOCK, body = document.body;
  var GROUPS = {
    "I dag": [], Marker: ["Marker", "Kort"], Plan: ["Oversigt", "Sæsonplan", "Markplan"],
    Drift: ["Kør", "Behov", "Lager", "Maskiner", "Notater", "Vejr", "Vanding"], "Økonomi": ["Dækningsbidrag", "Priser"],
  };
  // Mock pages that exist, by tab name. Other tabs lead to the list of mock pages.
  var PAGES = { "Sæsonplan": "saesonplan.html", Markplan: "markplan.html" };
  var group = body.dataset.gruppe, tab = body.dataset.fane;

  function el(tag, attrs, text) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (text != null) e.textContent = text;
    return e;
  }

  var banner = el("div", { class: "mockbanner" });
  banner.append(el("strong", {}, "UI MOCK"), document.createTextNode(" Opdigtede data, intet gemmes. "));
  banner.append(el("a", { href: "/mock/" }, "Alle skitser"), document.createTextNode(" · "), el("a", { href: "/idag" }, "Tilbage til appen"));
  var top = el("header", { class: "topbar" });
  top.append(el("a", { class: "brand", href: "/mock/" }, "Markregister"));
  if (group) top.append(el("span", { class: "hersted" }, group));
  var nav = el("nav", { class: "mainnav", "aria-label": "Menu" });
  Object.keys(GROUPS).forEach(function (g) {
    var first = GROUPS[g][0];
    var a = el("a", { href: PAGES[first] || "index.html" }, g);
    if (g === group) a.setAttribute("aria-current", "page");
    nav.append(a);
  });
  top.append(nav);
  var user = el("nav", { class: "usernav" });
  user.append(el("span", {}, "Markår " + M.aar), el("a", { href: "/idag", class: "mocklink" }, "Til appen"));
  top.append(user);
  body.prepend(banner, top);
  if (group && GROUPS[group].length) {
    var faner = el("nav", { class: "faner", "aria-label": "Sider i " + group });
    GROUPS[group].forEach(function (t) {
      var a = el("a", { href: PAGES[t] || "index.html" }, t);
      if (t === tab) a.setAttribute("aria-current", "page");
      faner.append(a);
    });
    top.after(faner);
  }

  // Toast, like the real app's "Gemt".
  var toast = el("p", { id: "kvittering", role: "status" });
  toast.hidden = true;
  body.append(toast);
  window.mockSay = function (text) {
    toast.textContent = text;
    toast.hidden = false;
    clearTimeout(toast.t);
    toast.t = setTimeout(function () { toast.hidden = true; }, 2500);
  };
  document.addEventListener("submit", function (e) {
    e.preventDefault();
    window.mockSay("Gemt (mock: intet gemmes)");
  });

  // Map panel: shared choice between the map and rows with data-marknr.
  var flade = document.getElementById("kortflade");
  var chosen = new Set();
  window.mockChosen = chosen;
  function paint() {
    document.querySelectorAll("tr[data-marknr]").forEach(function (tr) {
      tr.classList.toggle("valgt", chosen.has(tr.dataset.marknr));
    });
    var info = document.getElementById("kortvalg");
    if (info) {
      var ha = M.marker.filter(function (m) { return chosen.has(m.nr); }).reduce(function (s, m) { return s + m.ha; }, 0);
      info.textContent = chosen.size ? chosen.size + " mark" + (chosen.size > 1 ? "er" : "") + " valgt · " + ha.toFixed(2).replace(".", ",") + " ha" : "Vælg marker på kortet eller i tabellen.";
    }
    if (window.mockLayers) window.mockLayers.forEach(function (p) {
      var on = chosen.has(p.nr);
      p.setStyle({ color: on ? "#1d4ed8" : "#555", weight: on ? 4 : 1 });
    });
    document.dispatchEvent(new CustomEvent("mock:valg"));
  }
  window.mockToggle = function (nr, only) {
    if (only) { chosen.clear(); chosen.add(nr); } else if (chosen.has(nr)) chosen.delete(nr); else chosen.add(nr);
    paint();
  };
  document.addEventListener("click", function (e) {
    var tr = e.target.closest("tr[data-marknr]");
    if (tr && !e.target.closest("select,input,button,a,details")) window.mockToggle(tr.dataset.marknr, false);
  });
  var ryd = document.getElementById("kortryd");
  if (ryd) ryd.addEventListener("click", function () { chosen.clear(); paint(); });
  if (flade && window.L) {
    var map = L.map(flade, { scrollWheelZoom: false });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(map);
    window.mockLayers = M.marker.map(function (m) {
      var p = L.polygon(m.poly, { color: "#555", weight: 1, fillColor: M.farver[m.gruppe], fillOpacity: 0.75 }).addTo(map);
      p.nr = m.nr;
      p.bindTooltip(m.nr, { permanent: true, direction: "center", className: "marklabel" });
      p.on("click", function () { window.mockToggle(m.nr, false); });
      return p;
    });
    map.fitBounds(L.featureGroup(window.mockLayers).getBounds(), { padding: [10, 10] });
    window.mockMap = map;
  }
  var knap = document.getElementById("kortknap");
  if (knap) knap.addEventListener("click", function () {
    var panel = document.getElementById("kortpanel");
    var hide = !panel.classList.contains("skjult");
    panel.classList.toggle("skjult", hide);
    document.querySelector("main").classList.toggle("kort-skjult", hide);
    knap.textContent = hide ? "Vis kort" : "Skjul kort";
    if (!hide && window.mockMap) setTimeout(function () { window.mockMap.invalidateSize(); }, 50);
  });
  paint();
})();
