// UI MOCK: made-up data only. Nothing here comes from or goes to the database.
(function () {
  "use strict";
  // A made-up farm on open land (not the real farm): strips of 120 m wide side by side.
  var LAT = 55.9, LNG = 9.2, dLat = 0.0011, dLng = 0.0019;
  var crops = [
    ["Vinterhvede", "korn", 11, 7.8, 185, 15200],
    ["Vårbyg", "korn", 1, 5.9, 125, 11800],
    ["Græs med kløver", "graes", 252, 8.5, 0, 9100],
    ["Vinterraps", "olie", 22, 3.9, 190, 14300],
    ["Hestebønner", "baelg", 31, 4.2, 0, 10400],
    ["Majshelsæd", "graes", 216, 12.0, 160, 8800],
    ["Havre", "korn", 3, 5.2, 100, 8900],
    ["Brak", "brak", 310, 0, 0, 0],
  ];
  var marker = [];
  for (var i = 0; i < 14; i++) {
    var c = crops[i % crops.length];
    var ha = Math.round((2 + ((i * 37) % 50) / 10) * 100) / 100;
    var row = Math.floor(i / 7), col = i % 7;
    var s = LAT - row * dLat * 4, w = LNG + col * dLng * 1.15;
    marker.push({
      nr: String(i + 1),
      navn: ["Bakken", "Engen", "Mosen", "Toften", "Lunden", "Vejstykket", "Hjørnet"][i % 7],
      ha: ha,
      afgroede: c[0], gruppe: c[1], kode: c[2], udbytte: c[3], n: c[4], db: Math.round(c[5] * ha),
      forfrugt: crops[(i + 3) % crops.length][0],
      laast: c[1] === "graes" && i % 2 === 0,
      vandes: i % 4 === 0,
      efterafgroede: i % 3 === 0,
      udledning: Math.round(ha * (8 + (i % 5) * 3)),
      kørsler: [
        { dato: "20.03", type: "Harvning", status: i % 2 ? "udført" : "planlagt" },
        { dato: "02.04", type: "Såning", status: "planlagt" },
        { dato: "15.04", type: "Gødning 80 kg N", status: "planlagt" },
      ],
      poly: [[s, w], [s, w + dLng], [s - dLat * 3.2, w + dLng], [s - dLat * 3.2, w]],
    });
  }
  window.MOCK = {
    aar: 2027,
    marker: marker,
    farver: { korn: "#e3b23c", graes: "#6aa84f", olie: "#f1d54b", baelg: "#8e7cc3", brak: "#bdbdbd" },
    crops: crops.map(function (c) { return c[0]; }),
  };
})();
