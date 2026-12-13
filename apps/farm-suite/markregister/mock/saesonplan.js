// UI MOCK: the season plan's table from made-up data. Changes only move the numbers on the page.
(function () {
  "use strict";
  var M = window.MOCK;
  function kr(n) { return Math.round(n).toLocaleString("da-DK"); }
  var body = document.getElementById("rader");
  M.marker.forEach(function (m) {
    var tr = document.createElement("tr");
    tr.dataset.marknr = m.nr;
    var opts = M.crops.map(function (c) { return "<option" + (c === m.afgroede ? " selected" : "") + ">" + c + "</option>"; }).join("");
    tr.innerHTML = "<td><strong>" + m.nr + "</strong> <span class='hint nowrap'>" + m.ha.toFixed(2).replace(".", ",") + " ha</span>" +
      (m.laast ? " <span class='badge'>låst</span>" : "") + "</td>" +
      "<td><select aria-label='Afgrøde, mark " + m.nr + "'>" + opts + "</select><div class='hint'>var " + m.forfrugt + "</div></td>" +
      "<td>" + (m.vandes ? "<input type='checkbox' checked aria-label='Vandes'>" : "<span class='hint'>kan ikke</span>") + "</td>" +
      "<td><input type='checkbox'" + (m.efterafgroede ? " checked" : "") + " aria-label='Efterafgrøde'></td>" +
      "<td class='num'><input type='number' value='" + m.n + "' class='mocktal' aria-label='kg N/ha'></td>" +
      "<td class='num'>" + m.udbytte.toFixed(1).replace(".", ",") + "</td>" +
      "<td class='num db'>" + kr(m.db) + "</td><td class='num'>" + m.udledning + "</td>";
    body.append(tr);
  });
  var sel = document.getElementById("valgt-afgroede");
  M.crops.forEach(function (c) { var o = document.createElement("option"); o.textContent = c; sel.append(o); });
  sel.addEventListener("change", function () {
    window.mockChosen.forEach(function (nr) { document.querySelector("tr[data-marknr='" + nr + "'] select").value = sel.value; });
    sel.value = "";
    window.mockSay("Afgrøde sat på de valgte marker (mock)");
  });
  document.addEventListener("mock:valg", function () {
    var n = window.mockChosen.size;
    document.getElementById("valgtal").textContent = n ? n + " valgt" : "Ingen marker valgt";
  });
  var sum = function (k) { return M.marker.reduce(function (s, m) { return s + m[k] * (k === "n" ? m.ha : 1); }, 0); };
  var tal = [["Dækningsbidrag", kr(sum("db")) + " kr."], ["Udgifter, maskiner", "53.083 kr."], ["Kvælstof", kr(sum("n")) + " kg"],
    ["N-udledning til kysten", kr(sum("udledning")) + " kg"], ["Sædskifte", "100 point"], ["Timer i alt", "105 t"]];
  var dl = document.getElementById("tal");
  tal.forEach(function (t) {
    var d = document.createElement("div");
    d.innerHTML = "<dt>" + t[0] + "</dt><dd>" + t[1] + "</dd>";
    dl.append(d);
  });
  document.getElementById("regn").addEventListener("click", function () { window.mockSay("Regnet igen (mock)"); });
})();
