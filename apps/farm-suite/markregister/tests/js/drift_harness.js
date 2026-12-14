// Runs static/drift.js in Node with stand-ins for Leaflet and the browser (no browser: light on memory).
// Plays a track (with a pause), checks runs, km, band width and upload; then a recording stopped
// with no network goes into the queue and is sent when the network is back. Used by test_drift_js.py.
const fs = require("fs");
const assert = require("assert");
const src = fs.readFileSync(process.argv[2], "utf8");

function elem(extra = {}) {
  const e = { hidden: false, textContent: "", className: "", dataset: {}, style: {}, value: "", listeners: {},
    classList: { add() {}, remove() {}, toggle() {} },
    addEventListener(t, f) { (this.listeners[t] ||= []).push(f); },
    click() { (this.listeners.click || []).forEach((f) => f({ preventDefault() {} })); },
    querySelector: (s) => fields[s] || (fields[s] = elem()), replaceChildren(...k) { this.children = k; }, append() {}, firstChild: { style: {} }, ...extra };
  return e;
}
const fields = {};
const start = elem({ dataset: { start: "7", label: "Harvning: Mark 3", bredde: "" } });
const kort = elem({ dataset: { layers: "[]", view: "null" } });
const venter = elem(); const offline = elem();
const ids = { venter, offline, driftkort: kort, driftbesked: elem(), optag: elem(), afslut: elem({ elements: { bredde: elem(), dato: elem(), note: elem() } }) };
const sent = [];
global.document = {
  getElementById: (id) => ids[id],
  // the machine chosen on the card: a 12 m harrow (the button itself has no width)
  querySelector: (sel) => (sel === '[data-maskine-for="7"]'
    ? { selectedOptions: [{ value: "3", textContent: "Stubharve 12 m · 12 m", dataset: { bredde: "12" } }] }
    : { content: "csrf" }),
  querySelectorAll: (s) => (s === "[data-start]" ? [start] : []),
  createElement: () => elem({ innerHTML: "" }), addEventListener() {}, body: { classList: { add() {}, remove() {} } }, visibilityState: "visible",
};
const store = {};
global.localStorage = { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: (k) => { delete store[k]; } };
global.sessionStorage = { getItem: () => null, setItem() {}, removeItem() {} };
global.crypto = { randomUUID: () => "uuid-test-1234" };
let watcher = null;
global.addEventListener = () => {};
Object.defineProperty(global, "navigator", { value: { onLine: true, userAgent: "test", geolocation: { watchPosition: (f) => { watcher = f; return 1; }, clearWatch() {} } } });
global.window = { L: null, confirm: () => true };
let net = true;
global.fetch = async (url, opts) => { if (!net) throw new TypeError("offline"); if (opts) sent.push({ url, body: JSON.parse(opts.body) }); return { status: 200, json: async () => ({ spor: 1 }) }; };
global.setInterval = () => 0;
const R = 6371000, rad = (d) => d * Math.PI / 180;
function poly() {
  return { lls: [], style: {}, addTo() { return this; }, setLatLngs(l) { this.lls = l; return this; }, getLatLngs() { return this.lls; },
    addLatLng(ll, arr) { arr.push(ll); return this; }, setStyle(s) { Object.assign(this.style, s); }, redraw() {} };
}
const layers = [];
const map = { on() {}, fitBounds() {}, setView() {}, invalidateSize() {}, getZoom: () => 18, getCenter: () => ({ lat: 56 }),
  distance([a, b], [c, d]) { const x = rad(d - b) * Math.cos(rad((a + c) / 2)), y = rad(c - a); return Math.sqrt(x * x + y * y) * R; } };
global.L = window.L = {
  map: () => map, tileLayer: () => ({ addTo() {} }), divIcon: () => ({}),
  geoJSON: () => ({ addTo() { return this; }, clearLayers() { return this; }, addData() {}, getBounds() {} }),
  polyline: () => { const p = poly(); layers.push(p); return p; },
  marker: () => ({ setLatLng() { return this; }, addTo() { return this; }, getElement: () => ({ firstChild: { style: {} } }) }),
  circle: () => ({ setLatLng() { return this; }, setRadius() { return this; }, addTo() { return this; } }),
  latLng: (x) => x,
};
window.addEventListener = () => {};
eval(src);
start.click();
const st = () => JSON.parse(store["mr-drift-optag"] || "null");
assert.ok(watcher, "GPS watch started");
// 100 s north at 2 m/s, a 2 minute pause, 50 s more
const t0 = Date.parse("2026-04-02T08:00:00Z");
let n = 0;
const fix = (sec, north) => watcher({ timestamp: t0 + sec * 1000, coords: { latitude: 56 + north / 111320, longitude: 10, accuracy: 4, speed: 2, heading: 0 } });
for (let i = 0; i <= 100; i++) fix(i, i * 2);
for (let i = 0; i <= 50; i++) fix(220 + i, 200 + i * 2);
const [band, line] = layers;
assert.strictEqual(band.lls.length, 2, "two runs (the pause breaks the track)");
assert.strictEqual(band.lls[0].length, 101); assert.strictEqual(band.lls[1].length, 51);
const s = kort.drift.state();
assert.strictEqual(s.redskabId, 3); assert.strictEqual(s.maskine, "Stubharve 12 m"); assert.strictEqual(s.bredde, "12");
assert.strictEqual(s.points.length, 152);
assert.ok(Math.abs(s.m - 300) < 1, "km counts within runs only: " + s.m);
assert.ok(Math.abs(band.style.weight - 35.9) < 0.5, "band width in pixels at zoom 18 for 12 m: " + band.style.weight);
kort.drift.upload(kort.drift.state()).then(() => {
  const posts = sent.filter((x) => x.url.includes("/punkter"));
  assert.strictEqual(posts.length, 1); assert.strictEqual(posts[0].body.punkter.length, 152);
  assert.strictEqual(kort.drift.state().sent, 152);
  console.log("ok:", band.lls.map((r) => r.length), "m =", s.m.toFixed(1), "band px =", band.style.weight.toFixed(0),
    "ha =", fields['[data-field="ha"]'] && fields['[data-field="ha"]'].textContent);
  offlineScenario();
});
async function offlineScenario() {
  for (let i = 0; i <= 30; i++) fix(300 + i, 300 + i * 2); // 31 more points, not sent yet
  net = false;
  const stop = fields['[data-action="stop"]'];
  await Promise.all(stop.listeners.click.map((f) => f()));
  const q = kort.drift.queue();
  assert.strictEqual(kort.drift.state(), null, "the phone is free for the next task");
  assert.strictEqual(q.length, 1); assert.strictEqual(q[0].points.length, 183); assert.strictEqual(q[0].sent, 152);
  assert.strictEqual(start.disabled, true); assert.strictEqual(start.textContent, "På telefonen");
  assert.ok(JSON.parse(store["mr-drift-koe"]).length === 1, "the queue is kept on the phone");
  net = true;
  await kort.drift.syncQueue();
  assert.strictEqual(kort.drift.queue()[0].sent, 183);
  const afslut = venter.children; // re-rendered list
  const card = fields['[data-field="liste"]'].children[0];
  assert.ok(card, "a card in the list");
  console.log("offline ok: queued", q[0].points.length, "points, all sent after reconnect");
}
