// UI MOCK: Markplan's table of areas and passes from made-up data.
(function () {
  "use strict";
  var body = document.getElementById("rader");
  window.MOCK.marker.forEach(function (m) {
    var tr = document.createElement("tr");
    tr.dataset.marknr = m.nr;
    tr.innerHTML = "<td><strong>" + m.nr + "-0</strong> <span class='hint'>" + m.ha.toFixed(2).replace(".", ",") + " ha</span></td>" +
      "<td>" + m.afgroede + "</td><td><input placeholder='Sort' aria-label='Sort'></td><td>" +
      m.kørsler.map(function (k) { return "<div>" + k.dato + " " + k.type + (k.status === "udført" ? " <span class='badge ok'>udført</span>" : "") + "</div>"; }).join("") + "</td>";
    body.append(tr);
  });
  document.getElementById("koersel").addEventListener("click", function () {
    window.mockSay(window.mockChosen.size ? "Her ville kørselsformularen åbne (mock)" : "Vælg først marker");
  });
})();
