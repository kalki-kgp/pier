// Draws the pier: sky, sea, planks, and the experiment at each stop. It draws in world pixels (x runs along the pier),
// so the same code paints the walk, where one canvas follows you, and the plain page, where each stop has its own.
(() => {
const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
const css = (c, a = 1) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const lerp = (a, b, t) => a + (b - a) * t;
const smooth = (a, b, v) => { const t = clamp((v - a) / (b - a)); return t * t * (3 - 2 * t); };
const TAU = Math.PI * 2;

// The colours of the day. sky runs from the top to the horizon, sea from the horizon to the pier; n is how dark it is.
const DAY = {
  first:  { sky: ["#0d1a38", "#112347", "#172f59", "#1f3d6a", "#2c4f7b"], sea: ["#1d4a5f", "#163c52", "#102f44"], deep: ["#0f3347", "#0a1b30"], wood: ["#6d6470", "#2a2738"], land: "#132342", n: 1 },
  deep:   { sky: ["#091229", "#0d1a38", "#122549", "#18325a", "#22456c"], sea: ["#184256", "#12354a", "#0c293d"], deep: ["#0d2e42", "#08172a"], wood: ["#655e6d", "#252336"], land: "#101e3a", n: 1 },
  before: { sky: ["#0e1d3c", "#152b50", "#1e3e62", "#2d5674", "#4d7687"], sea: ["#2b6273", "#1d4e61", "#143f53"], deep: ["#124054", "#0b2338"], wood: ["#7a7078", "#2c2a3b"], land: "#1a3150", n: 0.85 },
  under:  { sky: ["#1f4160", "#3f6478", "#7f9896", "#d3b795", "#f0ae7c"], sea: ["#4a8a8c", "#2a6d76", "#1c5766"], deep: ["#1a5968", "#0e3349"], wood: ["#8a7c7c", "#33303f"], land: "#2b4a63", n: 0.4 },
  lunch:  { sky: ["#8ec6c9", "#add6cd", "#cfe4d0", "#ecebcd", "#ffdfaa"], sea: ["#5fb0ab", "#3d9793", "#2a7f83"], deep: ["#237880", "#124459"], wood: ["#f3dfb8", "#4a3f4a"], land: "#5f9a9a", n: 0 },
  after:  { sky: ["#a3d0c9", "#c3dcc9", "#e2e3c3", "#f7e2b2", "#ffd295"], sea: ["#64aca3", "#43938c", "#2d7b7c"], deep: ["#24737a", "#134258"], wood: ["#f0d8ad", "#4a3f4a"], land: "#6d9d95", n: 0 },
  late:   { sky: ["#eed3a2", "#f5cb90", "#fbbe7b", "#ffad66", "#ff9a53"], sea: ["#8f9f86", "#5d8a80", "#367074"], deep: ["#286670", "#143c53"], wood: ["#eac592", "#463947"], land: "#b98a6c", n: 0.1 },
  sunset: { sky: ["#f3b277", "#f8a263", "#fc9152", "#ff7f43", "#ff6d35"], sea: ["#b67a5c", "#6d6a69", "#3a5866"], deep: ["#29505f", "#122f47"], wood: ["#d9a578", "#3b3042"], land: "#8f5548", n: 0.35 },
  dusk:   { sky: ["#122546", "#193354", "#264862", "#3a5b6e", "#7a5a5e"], sea: ["#5f6d72", "#2f5566", "#1c4256"], deep: ["#173d50", "#0c2238"], wood: ["#7d7078", "#2c2a3b"], land: "#25304c", n: 0.8 },
  night:  { sky: ["#0a1530", "#0f1f40", "#152c52", "#1e3d64", "#335a78"], sea: ["#23536a", "#184257", "#113348"], deep: ["#0f3448", "#091a2f"], wood: ["#6d6470", "#2a2738"], land: "#142645", n: 1 },
};
const HOURS = { start: "first", weight: "first", fleet: "deep", guess: "deep", both: "before", sank: "under", app: "lunch", tide: "after", watch: "late", writes: "sunset", yours: "dusk", end: "night" };
for (const d of Object.values(DAY)) for (const k in d) if (k !== "n") d[k] = Array.isArray(d[k]) ? d[k].map(rgb) : rgb(d[k]);
const INK = { navy: "#0e1a35", night: "#080f22", cream: "#f8e9c9", cream2: "#dcc9a4", orange: "#ff6a2b", lamp: "#ffdf9a", steel: "#c7ccd0", steel2: "#87909c", screen: "#111c36", floor: "#2c4068", cold: "#4f7fb5", bad: "#3b4664" };
const DISPLAY = '"Hammersmith One","Gill Sans",sans-serif', BODY = 'Commissioner,"Gill Sans",sans-serif';

const Scene = { sections: [], state: null, u: 1 };
let c, W, H, cam, now, only, M, u, S;   // the canvas in use and what it shows

// ------------------------------------------------------------------ colours along the way
function stops() {
  // Each stop keeps its own light for the part with words in it, then the next one's light comes in.
  const out = [];
  // On a phone the words fill the stop, so its light stays nearly to the end.
  for (const s of Scene.sections) { const d = DAY[HOURS[s.id]], full = Scene.phone && s.w < innerWidth * 1.5; out.push([s.x + s.w * (Scene.phone ? 0.03 : -0.04), d], [s.x + s.w * (s.id === "sank" ? 0.8 : full ? 0.88 : 0.62), d]); }
  return out;
}
let TRACK = [];
function light(x) {
  if (only) return [DAY[HOURS[only.id]], DAY[HOURS[only.id]], 0];
  let i = 0; while (i < TRACK.length - 1 && TRACK[i + 1][0] < x) i++;
  const a = TRACK[i], b = TRACK[Math.min(i + 1, TRACK.length - 1)];
  return [a[1], b[1], a === b ? 0 : smooth(a[0], b[0], x)];
}
const hue = (x, key, i) => { const [a, b, t] = light(x); return i === undefined ? mix(a[key], b[key], t) : mix(a[key][i], b[key][i], t); };
const dark = (x) => { const [a, b, t] = light(x); return lerp(a.n, b.n, t); };
let fills = {};
function along(key, i, alpha = 1) {
  const id = key + i + alpha; if (fills[id]) return fills[id];
  const [a, b, t] = light(cam), [, , t2] = light(cam + W);
  if (only || (a === b && t2 === 0 && light(cam + W)[0] === a)) return (fills[id] = css(hue(cam, key, i), alpha));
  const g = c.createLinearGradient(cam, 0, cam + W, 0), n = Math.max(8, Math.ceil(W / 70));
  for (let k = 0; k <= n; k++) g.addColorStop(k / n, css(hue(cam + (W * k) / n, key, i), alpha));
  return (fills[id] = g);
}

// ------------------------------------------------------------------ small shapes
const rr = (x, y, w, h, r) => { c.beginPath(); c.roundRect(x, y, w, h, r); };
const box = (x, y, w, h, r, f) => { c.fillStyle = f; if (r) { rr(x, y, w, h, r); c.fill(); } else c.fillRect(x, y, w, h); };
const dot = (x, y, r, f) => { c.fillStyle = f; c.beginPath(); c.arc(x, y, r, 0, TAU); c.fill(); };
const line = (pts, w, f) => { c.strokeStyle = f; c.lineWidth = w; c.lineJoin = c.lineCap = "round"; c.beginPath(); pts.forEach((p, i) => (i ? c.lineTo(p[0], p[1]) : c.moveTo(p[0], p[1]))); c.stroke(); };
const poly = (pts, f) => { c.fillStyle = f; c.beginPath(); pts.forEach((p, i) => (i ? c.lineTo(p[0], p[1]) : c.moveTo(p[0], p[1]))); c.closePath(); c.fill(); };
const widths = new Map();
function wide(text, font) { const k = font + text; let w = widths.get(k); if (w === undefined) { c.font = font; w = c.measureText(text).width; widths.set(k, w); } return w; }
function words(text, x, y, size, f, align = "center", face = DISPLAY, weight = 400) { c.font = `${weight} ${size}px ${face}`; c.textAlign = align; c.textBaseline = "alphabetic"; c.fillStyle = f; c.fillText(text, x, y); }
const rnd = (n) => { const v = Math.sin(n * 127.1 + 311.7) * 43758.5453; return v - Math.floor(v); };
/// A printed ripple: a flat lens.
function ripple(x, y, w, h, f) { c.fillStyle = f; c.beginPath(); c.moveTo(x - w / 2, y); c.quadraticCurveTo(x, y - h, x + w / 2, y); c.quadraticCurveTo(x, y + h, x - w / 2, y); c.fill(); }

// ------------------------------------------------------------------ sky and far sea
function sky() {
  const top = -20, edge = [0, 0.2, 0.42, 0.65, 0.86].map((f) => top + (M.horizon - top) * f);
  c.fillStyle = along("sky", 0); c.fillRect(cam, top, W, M.horizon - top + 4);
  for (let i = 1; i < 5; i++) {
    c.fillStyle = along("sky", i); c.beginPath(); c.moveTo(cam, M.horizon + 4);
    for (let x = cam; x <= cam + W + 24; x += 24) c.lineTo(x, edge[i] + Math.sin(x * 0.0021 / u + i * 2.1) * 15 * u + Math.sin(x * 0.0057 / u + i) * 6 * u);
    c.lineTo(cam + W + 24, M.horizon + 4); c.fill();
  }
  // stars
  const step = 74 * u;
  for (let k = Math.floor(cam / step) - 1; k * step < cam + W + step; k++) for (let j = 0; j < 3; j++) {
    const x = (k + rnd(k * 3 + j)) * step, n = dark(x); if (n < 0.6) continue;
    const y = rnd(k * 7.3 + j * 1.9) * M.horizon * 0.86, r = (0.7 + rnd(k + j * 5.5) * 1.1) * u;
    dot(x, y, r, css(rgb(INK.cream), (n - 0.5) * (0.5 + 0.4 * Math.sin(now * 0.8 + k * 2 + j)) * 0.9));
  }
  // clouds, by day
  const cs = 620 * u;
  for (let k = Math.floor(cam / cs) - 1; k * cs < cam + W + cs; k++) {
    const x = (k + 0.4 * rnd(k)) * cs + now * 3, n = dark(x); if (n > 0.3) continue;
    const y = M.horizon * (0.87 + 0.08 * rnd(k * 2.7)), w = (150 + 120 * rnd(k * 1.3)) * u, f = css(rgb("#fff6e0"), 0.75 * (1 - n * 3));
    for (const [dx, dy, s] of [[0, 0, 1], [w * 0.3, -9 * u, 0.62], [-w * 0.24, 8 * u, 0.7]]) box(x + dx - (w * s) / 2, y + dy, w * s, 8 * u, 4 * u, f);
  }
}
/// Sun and moon sit low, where the words aren't, and move slower than the pier.
function lights() {
  const at = (id) => Scene.sections.find((s) => s.id === id), put = (id, screen, f, r, kind) => {
    const s = at(id); if (!s) return;
    if (only) { if (only.id === id) disc(only.x + W * Math.max(screen, 0.7), r * 0.8, kind); return; }
    const x = cam + W * screen + (s.x - cam) * f; if (x > cam - r * 2 && x < cam + W + r * 2) disc(x, r, kind);
  };
  const m = clamp((dark(cam + W * 0.5) - 0.8) * 5);
  if (m > 0 && !(cam > (at("sank")?.x ?? 0))) { c.globalAlpha = m; put("start", M.phone ? 0.86 : 0.525, 0.008, 62 * u, "moon"); c.globalAlpha = 1; }
  put("app", 0.36, 0.4, 84 * u, "sun"); put("writes", 0.42, 0.5, 120 * u, "low");
}
function disc(x, r, kind) {
  const y = M.horizon - r * (kind === "sun" ? 0.35 : kind === "low" ? 0.18 : 0.75), f = kind === "moon" ? INK.cream : kind === "sun" ? "#fff3cf" : "#ffe3a1";
  c.save(); c.beginPath(); c.rect(cam, -999, W, M.horizon + 999); c.clip();
  if (kind !== "moon") { dot(x, y, r * 1.5, css(rgb(f), 0.16)); dot(x, y, r * 1.24, css(rgb(f), 0.24)); } else dot(x, y, r * 1.3, css(rgb(f), 0.08));
  dot(x, y, r, f); c.restore();
  reflections.push([x, r, f]);
}
let reflections = [];
function farSea() {
  // land on the horizon, a quarter as fast as the pier
  const off = cam * 0.75;
  c.fillStyle = along("land", undefined); c.beginPath(); c.moveTo(cam, M.horizon + 2);
  for (let x = cam; x <= cam + W + 16; x += 16) { const v = (x - off) / u; c.lineTo(x, M.horizon - Math.max(0, Math.sin(v * 0.0031 + 1.2) * 17 + Math.sin(v * 0.0089) * 6 - 9) * u); }
  c.lineTo(cam + W + 16, M.horizon + 2); c.fill();
  const h = M.sea - M.horizon;
  [0, 0.26, 0.6].forEach((f, i) => { c.fillStyle = along("sea", i); const y = M.horizon + h * f; c.beginPath(); c.moveTo(cam, H + M.dip + 4); for (let x = cam; x <= cam + W + 20; x += 20) c.lineTo(x, y + (i ? Math.sin(x * 0.012 / u + now * 0.5 + i) * 2.4 * u * i : 0)); c.lineTo(cam + W + 20, H + M.dip + 4); c.fill(); });
  for (const [x, r, f] of reflections) for (let k = 0; k < 9; k++) {
    const y = M.horizon + 6 * u + (h * k) / 8.5, w = r * (1.7 - k * 0.11) * (0.6 + 0.4 * rnd(k)) * (1 + 0.14 * Math.sin(now * 1.3 + k * 1.7));
    ripple(x + Math.sin(now * 0.7 + k * 2.3) * 6 * u, y, w, 2.6 * u, css(rgb(f), 0.75 - k * 0.045));
  }
  const step = 118 * u;
  for (let k = Math.floor(cam / step) - 1; k * step < cam + W + step; k++) {
    const p = rnd(k * 1.7), x = (k + p) * step + Math.sin(now * 0.4 + k) * 7 * u, y = M.horizon + h * (0.12 + 0.8 * rnd(k * 3.1));
    ripple(x, y, (24 + 44 * p) * u, 2.1 * u, css(mix(hue(x, "sea", 0), [255, 244, 214], 0.28), 0.6));
  }
}

// ------------------------------------------------------------------ the pier
const LAMP = 330;
const cableY = (x) => { const s = LAMP * u, t = (((x - M.x0) / s) % 1 + 1) % 1; return M.deck - 116 * u + 26 * u * 4 * t * (1 - t); };
function piles(from, to) {
  const s = (LAMP / 2) * u, bottom = M.bed + 30;
  for (let k = Math.ceil((Math.max(from, cam - s) - M.x0) / s); M.x0 + k * s <= Math.min(to, cam + W + s); k++) {
    const x = M.x0 + k * s, a = css(hue(x, "wood", 1)), b = css(mix(hue(x, "wood", 1), hue(x, "wood", 0), 0.28));
    box(x + 26 * u, M.deck, 11 * u, bottom - M.deck, 0, a);
    if (x + s < to) { line([[x, M.deck + 26 * u], [x + s, M.sea - 12 * u]], 4.5 * u, a); line([[x + s, M.deck + 26 * u], [x, M.sea - 12 * u]], 4.5 * u, a); }
    box(x - 8 * u, M.deck, 16 * u, bottom - M.deck, 0, a); box(x - 8 * u, M.deck, 5 * u, bottom - M.deck, 0, b);
  }
}
function rail(from, to) {
  const s = (LAMP / 5) * u, a = Math.max(from, cam - s), b = Math.min(to, cam + W + s); if (b <= a) return;
  for (let k = Math.ceil((a - M.x0) / s); M.x0 + k * s <= b; k++) { const x = M.x0 + k * s; box(x - 2 * u, M.deck - 38 * u, 4 * u, 38 * u, 0, css(hue(x, "wood", 1))); }
  c.fillStyle = along("wood", 1); c.fillRect(a, M.deck - 40 * u, b - a, 4.5 * u); c.fillRect(a, M.deck - 21 * u, b - a, 3 * u);
}
function deck(from, to) {
  const a = Math.max(from, cam - 10), b = Math.min(to, cam + W + 10); if (b <= a) return;
  c.fillStyle = along("wood", 1); c.fillRect(a, M.deck, b - a, 24 * u);
  c.fillStyle = along("wood", 0); c.fillRect(a, M.deck, b - a, 8 * u);
  const s = 19 * u; c.fillStyle = along("wood", 1);
  for (let k = Math.ceil((a - M.x0) / s); M.x0 + k * s < b; k++) c.fillRect(M.x0 + k * s, M.deck, 1.6 * u, 8 * u);
}
function lamps(from, to) {
  const s = LAMP * u;
  for (let k = Math.ceil((Math.max(from, cam - s) - M.x0) / s); M.x0 + k * s <= Math.min(to, cam + W + s); k++) {
    const x = M.x0 + k * s, n = dark(x), y = M.deck - 134 * u, post = css(hue(x, "wood", 1));
    box(x - 3 * u, y, 6 * u, M.deck - y, 0, post); box(x - 8 * u, M.deck - 9 * u, 16 * u, 9 * u, 0, post); box(x - 9 * u, y + 10 * u, 18 * u, 4 * u, 0, post);
    if (n > 0.25) { dot(x, y, 52 * u, css(rgb(INK.lamp), 0.07 * n)); dot(x, y, 28 * u, css(rgb(INK.lamp), 0.14 * n)); }
    dot(x, y, 10 * u, n > 0.25 ? INK.lamp : "#fff8e6");
    if (n > 0.25) for (let j = 0; j < 4; j++) ripple(x + Math.sin(now + j * 2 + k) * 3 * u, M.sea - 30 * u + j * 9 * u, (22 - j * 3) * u, 2.4 * u, css(rgb(INK.lamp), 0.42 * n));
  }
  // the cable from lamp to lamp
  const a = Math.max(from, cam - 20), b = Math.min(to, cam + W + 20); if (b <= a) return;
  c.strokeStyle = INK.orange; c.lineWidth = 5 * u; c.lineCap = "round"; c.lineJoin = "round"; c.beginPath();
  for (let x = a; x < b; x += 9) x === a ? c.moveTo(x, cableY(x)) : c.lineTo(x, cableY(x));
  c.lineTo(b, cableY(b)); c.stroke();
}
/// A tram with words in it. o: bad (a wrong guess), turn, drop (pixels below the deck), flip (0 to 1, the words change)
function tram(x, text, o = {}) {
  const size = 17 * u, w = Math.max(58 * u, wide(text, `400 ${size}px ${DISPLAY}`) + 28 * u), h = 34 * u, y = M.deck + (o.drop || 0);
  if (x + w < cam || x - w > cam + W) return;
  const top = y - 10 * u - h;
  if (!o.drop) { const cy = cableY(x); line([[x - 5 * u, top - 4 * u], [x, cy + 3 * u]], 2.4 * u, INK.navy); dot(x, cy + 2 * u, 4 * u, INK.lamp); }
  c.save(); c.translate(x, y - 22 * u); c.rotate(o.turn || 0); if (o.flip) c.scale(1, Math.abs(Math.cos(o.flip * Math.PI))); c.translate(-x, -(y - 22 * u));
  dot(x - w * 0.28, y - 5 * u, 5.5 * u, INK.night); dot(x + w * 0.28, y - 5 * u, 5.5 * u, INK.night);
  box(x - w / 2, top, w, h, 6 * u, o.bad ? INK.bad : INK.cream); box(x - w / 2, top + h - 6 * u, w, 6 * u, [0, 0, 5 * u, 5 * u], o.bad ? INK.floor : INK.cream2); box(x - w / 2 + 5 * u, top - 4.5 * u, w - 10 * u, 5 * u, 2 * u, o.bad ? INK.cold : INK.orange);
  words(text, x, top + h * 0.62, size, o.bad ? INK.cream : INK.navy); c.restore();
}
/// An open MacBook, big enough to be a building. rows are its layers; lit(i) says how bright each one is.
function mac(x, s, o) {
  const w = 214 * s, h = 138 * s, foot = 9 * s, top = M.deck - foot - h + (o.drop || 0), y = M.deck + (o.drop || 0);
  if (x + w < cam || x - w > cam + W) return { w, h, top };
  if (o.glow) box(x - w * 0.7, y - 3 * s, w * 1.4, 11 * s, 5 * s, css(rgb(INK.lamp), 0.22 * o.glow));
  box(x - w / 2, top, w, h + 4 * s, [10 * s, 10 * s, 2 * s, 2 * s], INK.steel2); box(x - w / 2 + 2 * s, top + 2 * s, w - 4 * s, h, [8 * s, 8 * s, 0, 0], INK.night);
  box(x - w / 2 + 7 * s, top + 7 * s, w - 14 * s, h - 13 * s, 3 * s, INK.screen); box(x - 13 * s, top + 5 * s, 26 * s, 6 * s, 2 * s, INK.night);
  if (o.rows) {
    const ih = h - 34 * s, gap = ih / o.rows, bar = Math.max(1.6, Math.min(gap * 0.62, 6 * s));
    for (let i = 0; i < o.rows; i++) { const v = o.lit ? clamp(o.lit(i)) : 0; box(x - w / 2 + 18 * s, top + 18 * s + gap * (i + 0.5) - bar / 2, w - 36 * s, bar, bar / 2, v > 0.02 ? css(mix(rgb(o.cold ? INK.cold : INK.floor), rgb(INK.orange), v)) : o.cold ? "#22355c" : INK.floor); }
  }
  box(x - w * 0.56, y - foot, w * 1.12, foot, [2 * s, 2 * s, 7 * s, 7 * s], INK.steel); box(x - w * 0.56, y - foot * 0.42, w * 1.12, foot * 0.42, [0, 0, 7 * s, 7 * s], INK.steel2); box(x - 19 * s, y - foot, 38 * s, 3.4 * s, [0, 0, 3 * s, 3 * s], INK.steel2);
  return { w, h, top };
}
/// A name board hung on the side of the deck.
function sign(x, text, y = M.deck + 17 * u) {
  const size = 14.5 * u, w = wide(text, `400 ${size}px ${DISPLAY}`) + 24 * u, h = 27 * u;
  box(x - w / 2, y, w, h, 4 * u, INK.cream); c.strokeStyle = INK.navy; c.lineWidth = 1.4 * u; rr(x - w / 2 + 3 * u, y + 3 * u, w - 6 * u, h - 6 * u, 2 * u); c.stroke();
  words(text, x, y + h * 0.66, size, INK.navy);
}

// ------------------------------------------------------------------ the water in front, and what is under it
const sway = (x) => Math.sin(x * 0.011 / u + now * 0.9) * 4 * u + Math.sin(x * 0.027 / u - now * 1.2) * 2 * u;
function water() {
  const y0 = M.sea - M.rise, end = H + M.dip + 60, edge = (dy, amp, sp) => { c.beginPath(); c.moveTo(cam, end); for (let x = cam; x <= cam + W + 14; x += 14) c.lineTo(x, y0 + dy + sway(x + sp) * amp); c.lineTo(cam + W + 14, end); };
  c.fillStyle = along("sea", 1, 0.62); edge(-9 * u, 1.1, 130); c.fill();
  c.fillStyle = along("deep", 0, 0.86); edge(0, 1, 0); c.fill();
  const g = c.createLinearGradient(0, y0, 0, M.bed + 40), d = hue(cam + W / 2, "deep", 1); g.addColorStop(0, css(d, 0)); g.addColorStop(1, css(d, 0.9)); c.fillStyle = g; c.fillRect(cam, y0 + 8 * u, W, end - y0);
  const step = 96 * u;
  for (let k = Math.floor(cam / step) - 1; k * step < cam + W + step; k++) { const p = rnd(k * 5.1), x = (k + p) * step; ripple(x + Math.sin(now * 0.6 + k) * 8 * u, y0 + (14 + 34 * rnd(k * 2.2)) * u, (30 + 50 * p) * u, 2.4 * u, css(mix(hue(x, "sea", 0), [255, 244, 214], 0.2), 0.5)); }
}
function bed() {
  if (M.bed > H + M.dip + 40) return;
  const y = (x) => M.bed + Math.sin(x * 0.004 / u) * 9 * u + Math.sin(x * 0.013 / u) * 4 * u;
  c.fillStyle = css(mix(hue(cam + W / 2, "deep", 1), rgb(INK.cream2), 0.17)); c.beginPath(); c.moveTo(cam, H + M.dip + 60); for (let x = cam; x <= cam + W + 20; x += 20) c.lineTo(x, y(x)); c.lineTo(cam + W + 20, H + M.dip + 60); c.fill();
  const s = 210 * u;
  for (let k = Math.floor(cam / s); k * s < cam + W + s; k++) { if (rnd(k * 9.1) < 0.35) continue; const x = (k + rnd(k)) * s, n = 5 + ((rnd(k * 4) * 4) | 0); for (let j = 0; j < 3; j++) { const pts = []; for (let i = 0; i <= n; i++) pts.push([x + j * 13 * u + Math.sin(now * 0.7 + i * 0.6 + k + j) * i * 2 * u, y(x) - i * (11 + j * 3) * u]); line(pts, 5 * u, css(rgb("#2f8a78"), 0.75)); } }
  for (let k = 0; k < 7; k++) { // fish
    const s0 = Scene.sections.find((s) => s.id === "sank"); if (!s0) return;
    const span = s0.w + 400, v = (18 + 16 * rnd(k)) * (k % 2 ? 1 : -1), x = s0.x - 200 + ((((k * 377 + now * v * u) % span) + span) % span), fy = M.sea + (M.bed - M.sea) * (0.66 + 0.24 * rnd(k * 3)) + Math.sin(now + k) * 5 * u, d = Math.sign(v), f = k % 3 ? css(rgb("#6fb7b0"), 0.55) : css(rgb(INK.orange), 0.85), z = (0.7 + 0.5 * rnd(k * 8)) * u;
    c.fillStyle = f; c.beginPath(); c.ellipse(x, fy, 15 * z, 6.5 * z, 0, 0, TAU); c.fill(); poly([[x - d * 12 * z, fy], [x - d * 23 * z, fy - 8 * z], [x - d * 23 * z, fy + 8 * z]], f);
  }
}
function splash(x, t) {
  if (t < 0 || t > 0.9) return;
  for (let k = 0; k < 9; k++) { const a = -Math.PI * (0.18 + (0.64 * k) / 8), v = (120 + 70 * rnd(k)) * u; dot(x + Math.cos(a) * v * t, M.sea - M.rise + Math.sin(a) * v * t * 1.5 + 330 * u * t * t, 4.5 * u * (1 - t), css(rgb(INK.cream), 0.9)); }
  c.strokeStyle = css(rgb(INK.cream), 0.8 * (1 - t / 0.9)); c.lineWidth = 2.4 * u; c.beginPath(); c.ellipse(x, M.sea - M.rise, 70 * u * t + 8 * u, 9 * u * t + 2 * u, 0, 0, TAU); c.stroke();
}
/// From the deck into the sea: where a thrown tram is after t seconds.
const fall = (t) => ({ drop: 8 * u + 40 * u * t + 330 * u * t * t, turn: t * 1.5 });

// ------------------------------------------------------------------ the experiments, one per stop
const pass = (rows, speed, tail = 3) => (i) => { const p = (now * speed) % (rows + 5); return clamp(1 - Math.abs(p - i) / tail); };
const EX = {
  m1: { back(r) { const s = Math.min(1.62 * u, r.w / 250, r.h / 150); mac(r.x + r.w / 2, s, { rows: 10, lit: pass(10, 9), glow: dark(r.x) }); }, front(r) { sign(r.x + r.w / 2, "MacBook Air M1, 16 GB"); } },

  rafts: { front(r) {
    const n = S.cut, m1 = 0.76 * n, m5 = 22.5 + (10 - n) * 0.75;
    const raft = (x, layers, load, most, name, key) => {
      const w = Math.min(190 * u, r.w * 0.42), want = -42 * u + 42 * u * Math.pow(load / most, 1.5) + (load > most ? 26 * u + Math.min(load - most, 14) * 11 * u : 0);
      S.sinks[key] = lerp(S.sinks[key] ?? want, want, S.still ? 1 : 0.07);
      const y = M.sea + S.sinks[key] + Math.sin(now * 1.1 + x) * 2.5 * u, tilt = load > most ? 0.07 : Math.sin(now * 0.8 + x) * 0.008, t = Math.min(5.4 * u, (M.deck * 0.42) / 40);
      c.save(); c.translate(x, y); c.rotate(tilt);
      for (let i = 0; i < layers; i++) box(-w * 0.41, -(i + 1) * t, w * 0.82, t - 1.1 * u, 1, i % 2 ? INK.cream2 : INK.cream);
      box(-w / 2, 0, w, 15 * u, 3 * u, INK.orange); for (let i = 0; i < 4; i++) dot(-w * 0.36 + i * w * 0.24, 19 * u, 11 * u, INK.navy);
      c.restore(); r.tags.push([x, Math.min(y - layers * t - 36 * u, M.sea - 64 * u), `${name}: ${layers} layers, ${Math.max(0, load).toFixed(1)} GB`]);
      if (load > most) for (let k = 0; k < 6; k++) { const p = (now * 0.7 + rnd(k)) % 1; dot(x + (rnd(k * 3) - 0.5) * w, M.sea + 34 * u - p * 36 * u, (2 + 4 * rnd(k * 7)) * u, css(rgb(INK.cream), 0.6 * (1 - p))); }
    };
    raft(r.x + r.w * 0.24, n, m1, 11, "M1", "a"); raft(r.x + r.w * 0.76, 40 - n, m5, 26.8, "M5", "b");
  }, top(r) { for (const [x, y, text] of r.tags) sign(x, text, y); } },

  fleet: { hide: (r) => [r.x, r.x + r.w], back(r) {
    const n = S.macs, s = Math.min(1.05 * u, (r.w / n / 214) * 0.8), cell = r.w / n, share = shares(n), at = (now * 1.1) % n; r.xs = [];
    for (let i = 0; i < n; i++) {
      S.hops[i] = S.still ? 1 : lerp(S.hops[i] ?? 0, 1, 0.09); const x = r.x + cell * (i + 0.5), z = s * (i ? 0.86 : 1), rows = share[i]; r.xs.push([x, z]);
      mac(x, z, { rows, drop: -(1 - S.hops[i]) * 160 * u, lit: (j) => (Math.floor(at) === i ? clamp(1 - Math.abs((at % 1) * (rows + 4) - 2 - j) / 3) : 0), glow: S.hops[i] });
    }
    S.hops.length = n;
  }, front(r) {
    r.xs.forEach(([x, z], i) => { const q = r.xs[i + 1]; const k = shares(S.macs)[i]; sign(x, S.macs === 1 ? "all 40 layers" : S.macs > 3 && M.phone ? `${k}` : `${k} layers`, M.deck + 34 * u); if (!q) return; const a = x + 114 * z, b = q[0] - 114 * q[1], y = M.deck - 4 * u; c.strokeStyle = INK.orange; c.lineWidth = 5.5 * u; c.lineCap = "round"; c.beginPath(); c.moveTo(a, y); c.bezierCurveTo(a + 10 * u, y + 34 * u, b - 10 * u, y + 34 * u, b, y); c.stroke(); });
  } },

  gate: { hide: (r) => [r.x - 40 * u, r.x + r.w * 0.8], back(r) {
    const g = S.guess, t = now - g.t0, x0 = r.x + r.w * 0.16, x1 = r.x + r.w * 0.8, edge = x1 - 150 * u, s = 0.95 * u, moving = g.word && t < 3.2;
    if (!moving) tram(x0, g.word && !g.right ? g.fix : "?");
    else if (g.right) { if (t < 1.4) tram(lerp(x0, x1, smooth(0, 1.4, t)), g.word); else tram(lerp(r.x - 60 * u, x0, smooth(1.4, 2.4, t)), "?"); }
    else { if (t < 0.9) tram(lerp(x0, edge, smooth(0, 0.9, t)), g.word, { bad: true }); if (t > 1.1) tram(lerp(r.x - 60 * u, x1, smooth(1.1, 2.7, t)), g.fix); }
    mac(x1, s, { rows: 30, lit: moving && t > 0.8 ? pass(30, 34, 4) : () => 0, glow: 1 });
  }, front(r) { sign(r.x + r.w * 0.8, "The big model"); const g = S.guess, t = now - g.t0 - 0.9; if (g.word && !g.right && t > 0 && t < 2) { const x = r.x + r.w * 0.8 - 150 * u, f = fall(t); if (f.drop < 190 * u) tram(x + t * 26 * u, g.word, { bad: true, ...f }); } }, top(r) { const g = S.guess; if (g.word && !g.right) splash(r.x + r.w * 0.8 - 132 * u, now - g.t0 - 1.42); } },

  line: { hide: (r) => [r.x + 110 * u, r.x + r.w - 110 * u], back(r) {
    const s = Math.min(1.0 * u, r.w / 520), a = r.x + 110 * s, b = r.x + r.w - 110 * s, mode = S.step, tps = [23.1, 33.8, 37.8, 41.3][mode], T = (1.76 / tps) * 22, t = now - S.stepT0, k0 = Math.floor(t / T), pairs = S.pairs;
    r.falls = []; let litA = 0, litB = 0, coldB = false;
    if (!mode) { // one tram at a time, everyone else waits
      const p = (t % T) / T, x = lerp(a, b, smooth(0.34, 0.6, p)); litA = p < 0.34 ? 1 : 0; litB = p > 0.6 ? 1 : 0;
      if (p > 0.3 && p < 0.64) tram(x, pairs[k0 % pairs.length]);
    } else {
      const travel = Math.max(1.9, r.w / 330 / u); litA = litB = 1;
      for (let k = Math.max(0, k0 - Math.ceil(travel / T) - 2); k <= k0; k++) {
        const q = (t - k * T) / travel, wrong = k % 4 === 2, word = pairs[k % pairs.length]; if (q < 0) continue;
        if (!wrong || mode > 1) { if (q < 1) { const f = wrong ? smooth(0.42, 0.56, q) : 0; tram(lerp(a, b, q), wrong && f < 0.5 ? S.wrongs[k % S.wrongs.length] : word, { bad: wrong && f < 0.5, flip: f > 0 && f < 1 ? f : 0 }); } }
        else { const edge = 0.74; if (q < edge) tram(lerp(a, b, q), S.wrongs[k % S.wrongs.length], { bad: true }); else r.falls.push([lerp(a, b, edge), (q - edge) * travel, S.wrongs[k % S.wrongs.length]]); }
      }
      if (mode < 3) { const idle = (t % T) / T > 0.72; litB = idle ? 0 : 1; coldB = idle; }
    }
    mac(a, s, { rows: 8, lit: litA ? pass(8, 14) : () => 0, glow: litA }); mac(b, s, { rows: 32, lit: litB ? pass(32, 42, 4) : () => 0, cold: coldB, glow: litB });
    if (mode === 3) for (let k = 0; k < 5; k++) { const p = (now * 0.35 + k / 5) % 1; dot(b + 74 * s + Math.sin(p * 6 + k) * 6 * u, M.deck - 150 * s - p * 70 * u, (4 + p * 9) * u, css(rgb(INK.cream), 0.3 * (1 - p))); }
    r.ends = [a, b];
  }, front(r) { sign(r.ends[0], "M1"); sign(r.ends[1], "M5"); for (const [x, t, w] of r.falls) { const f = fall(t); if (f.drop < 190 * u) tram(x + t * 26 * u, w, { bad: true, ...f }); } }, top(r) { for (const [x, t] of r.falls) splash(x + 16 * u, t - 0.5); } },

  book: { deep(r) { const x = r.x + 74 * u, y = floor(r) + 2 * u; c.save(); c.translate(x, y); c.rotate(-0.06); poly([[-82 * u, 0], [-76 * u, -34 * u], [0, -20 * u], [0, 8 * u]], INK.orange); poly([[82 * u, 0], [76 * u, -34 * u], [0, -20 * u], [0, 8 * u]], "#d9531c"); poly([[-75 * u, -5 * u], [-68 * u, -46 * u], [-30 * u, -50 * u], [0, -28 * u], [0, 2 * u]], INK.cream); poly([[75 * u, -5 * u], [68 * u, -46 * u], [30 * u, -50 * u], [0, -28 * u], [0, 2 * u]], INK.cream2); for (let i = 0; i < 3; i++) { line([[-60 * u, (-37 + i * 9) * u], [-14 * u, (-30 + i * 9) * u]], 2.2 * u, INK.bad); line([[60 * u, (-37 + i * 9) * u], [14 * u, (-30 + i * 9) * u]], 2.2 * u, INK.bad); } c.restore(); } },
  dial: { deep(r) { const x = r.x + 66 * u, y = floor(r) - 30 * u; c.save(); c.translate(x, y); c.rotate(0.24); box(-16 * u, 26 * u, 32 * u, 40 * u, 3 * u, "#a88a5c"); dot(0, 0, 47 * u, "#a88a5c"); dot(0, 0, 39 * u, INK.cream); for (let i = 0; i < 9; i++) { const a = Math.PI * (0.8 + (1.4 * i) / 8); line([[Math.cos(a) * 33 * u, Math.sin(a) * 33 * u], [Math.cos(a) * 27 * u, Math.sin(a) * 27 * u]], 2.4 * u, INK.navy); } const a = Math.PI * (1.5 + 0.55 * Math.sin(now * 0.9) * Math.sin(now * 0.37)); line([[0, 0], [Math.cos(a) * 25 * u, Math.sin(a) * 25 * u]], 4 * u, INK.orange); dot(0, 0, 5 * u, INK.navy); c.restore(); } },
  dice: { deep(r) { const die = (x, y, z, a, n) => { c.save(); c.translate(x, y); c.rotate(a); box(-z / 2, -z / 2, z, z, z * 0.17, INK.cream); box(-z / 2, z * 0.34, z, z * 0.16, [0, 0, z * 0.17, z * 0.17], INK.cream2); const p = { 1: [[0, 0]], 2: [[-1, -1], [1, 1]], 5: [[-1, -1], [1, 1], [0, 0], [-1, 1], [1, -1]] }[n]; for (const [i, j] of p) dot(i * z * 0.25, j * z * 0.25, z * 0.085, INK.navy); c.restore(); }; die(r.x + 38 * u, floor(r) - 21 * u, 54 * u, -0.17, 5); die(r.x + 110 * u, floor(r) - 13 * u, 45 * u, 0.35, 1); } },
  boat: { deep(r) { const half = (x, a, f) => { c.save(); c.translate(x, floor(r) - 4 * u); c.rotate(a); c.scale(f, 1); poly([[0, 6 * u], [0, -34 * u], [14 * u, -28 * u], [84 * u, -42 * u], [66 * u, 6 * u]], INK.orange); poly([[0, -34 * u], [14 * u, -28 * u], [84 * u, -42 * u], [82 * u, -33 * u], [13 * u, -19 * u], [0, -25 * u]], INK.cream); line([[2 * u, -8 * u], [70 * u, -14 * u]], 2.4 * u, "#c4491a"); c.restore(); }; half(r.x + 88 * u, 0.16, -1); half(r.x + 112 * u, 0.12, 1); } },

  board: { back(r) { for (const f of [0.14, 0.86]) { const x = r.x + r.w * f; box(x - 7 * u, r.y + r.h - 4, 14 * u, M.deck - r.y - r.h + 4, 0, css(hue(x, "wood", 1))); } line([[r.x + r.w * 0.14, M.deck], [r.x + r.w * 0.14 + 46 * u, r.y + r.h]], 6 * u, css(hue(r.x, "wood", 1))); line([[r.x + r.w * 0.86, M.deck], [r.x + r.w * 0.86 - 46 * u, r.y + r.h]], 6 * u, css(hue(r.x, "wood", 1))); } },

  gauge: { front(r) {
    const x = r.x + r.w * (M.phone ? 0.62 : 0.5), top = gb(13.4), w = 48 * u; box(x - w / 2 - 5 * u, top - 14 * u, w + 10 * u, M.bed - top, 5 * u, INK.navy); box(x - w / 2, top - 9 * u, w, M.bed - top, 2 * u, INK.cream);
    for (let g = 6; g <= 13; g++) { const y = gb(g); box(x - w / 2, y - 1.3 * u, (g % 2 ? 13 : 19) * u, 2.6 * u, 0, INK.navy); words(String(g), x + 9 * u, y + 5 * u, 14.5 * u, INK.navy); }
    r.gx = x;
  }, top(r) {
    const x = r.gx, y = gb(11), full = S.tide.held > 11; line([[x - 150 * u, y], [x + 40 * u, y]], 3 * u, INK.orange); box(x - 246 * u, y - 15 * u, 116 * u, 30 * u, 4 * u, INK.orange); words("M1 is full", x - 188 * u, y + 5 * u, 15 * u, INK.navy);
    const l = M.sea - M.rise, tx = x + 104 * u; poly([[x + 27 * u, l], [x + 44 * u, l - 9 * u], [x + 44 * u, l + 9 * u]], INK.navy); box(x + 42 * u, l - 17 * u, 124 * u, 34 * u, 4 * u, INK.navy); words(`${S.tide.held.toFixed(2)} GB`, tx, l + 6.5 * u, 19 * u, full ? INK.orange : INK.cream);
  } },

  birds: { sky(r) {
    const base = M.deck - 40 * u, y = (v) => lerp(base - 14 * u, r.y, v / 52), x = (t) => r.x + (t / 2480) * r.w, ink = INK.navy, k = S.old, D = window.LONG_TESTS, now2 = now * 5;
    for (const v of [10, 20, 30, 40, 50]) { c.strokeStyle = css(rgb(ink), 0.2); c.lineWidth = 1; c.setLineDash([2, 6]); c.beginPath(); c.moveTo(r.x, y(v)); c.lineTo(r.x + r.w, y(v)); c.stroke(); c.setLineDash([]); words(String(v), r.x - 9 * u, y(v) + 4.5 * u, 13 * u, ink, "right", BODY, 600); }
    words("tokens a second", r.x - 26 * u, y(50) - 14 * u, 13 * u, ink, "left", BODY, 600);
    r.spots = [];
    const show = (d, i, alpha) => {
      if (alpha <= 0.01) return; const [t, kind, v] = d, me = S.pick === i, px = x(t);
      if (kind === "chat" && v) { const py = y(v), w = (me ? 13 : 7.4) * u, f = Math.sin(now2 + i * 1.9) * 0.34 + 0.75; c.strokeStyle = css(rgb(ink), alpha); c.lineWidth = (me ? 3.6 : 2.2) * u; c.lineCap = "round"; c.lineJoin = "round"; c.beginPath(); c.moveTo(px - w, py - w * 0.12 * f); c.quadraticCurveTo(px - w * 0.5, py - w * 0.75 * f, px, py); c.quadraticCurveTo(px + w * 0.5, py - w * 0.75 * f, px + w, py - w * 0.12 * f); c.stroke(); r.spots.push([px, py, i]); }
      else { dot(px, base - 3 * u, (me ? 5 : 2.6) * u, css(rgb(me ? INK.cream : ink), alpha)); r.spots.push([px, base - 3 * u, i]); }
    };
    D.after.forEach((d, i) => show(d, i, 1 - k)); if (k > 0) D.before.forEach((d, i) => show(d, i, k));
    const d = (k > 0.5 ? D.before : D.after)[S.pick]; if (d) { const px = x(d[0]), py = d[2] && d[1] === "chat" ? y(d[2]) : base - 3 * u; c.strokeStyle = css(rgb(ink), 0.55); c.lineWidth = 1.6 * u; c.beginPath(); c.moveTo(px, py + 7 * u); c.lineTo(px, base); c.stroke(); }
    r.at = { x, y, base };
  }, front(r) { const y = M.deck + 17 * u; for (const t of [0, 1240, 2480]) if (!M.phone || t !== 1240) sign(r.x + (t / 2480) * r.w, S.hours(t), y); } },

  m5: { hide: (r) => [r.x + r.w * 0.5, r.x + r.w], back(r) {
    const pad = 12 * u, foot = 15 * u, x = r.x - pad, w = r.w + pad * 2, top = r.y - pad, h = M.deck - foot - top; r.cx = r.x + r.w / 2;
    box(x, top, w, h + 5 * u, [18 * u, 18 * u, 3 * u, 3 * u], INK.steel2); box(x + 2.5 * u, top + 2.5 * u, w - 5 * u, h, [16 * u, 16 * u, 0, 0], INK.night); box(x + pad * 0.8, top + pad * 0.8, w - pad * 1.6, h - pad * 1.5, 7 * u, INK.screen); box(r.cx - 30 * u, top + 5 * u, 60 * u, 10 * u, 4 * u, INK.night);
    box(x - w * 0.05, M.deck - foot, w * 1.1, foot, [3 * u, 3 * u, 11 * u, 11 * u], INK.steel); box(x - w * 0.05, M.deck - foot * 0.42, w * 1.1, foot * 0.42, [0, 0, 11 * u, 11 * u], INK.steel2); box(r.cx - 46 * u, M.deck - foot, 92 * u, 5 * u, [0, 0, 5 * u, 5 * u], INK.steel2);
  }, front(r) { sign(r.cx, "MacBook Air M5, 32 GB"); } },

  pair: { hide: (r) => [r.x + r.w * 0.24, r.x + r.w * 0.78], back(r) {
    const s = (r.s = Math.min(1.12 * u, r.w / (M.phone ? 480 : 520), (M.deck - r.y) / 142)), a = r.x + r.w * 0.24, b = r.x + r.w * 0.78, code = "481 926", y = M.deck - 82 * s; r.ends = [a, b];
    for (const [x, rows] of [[a, 0], [b, 0]]) { mac(x, s, { rows, glow: 1 }); words("Same code?", x, y - 14 * s, 15 * s, INK.cream2, "center", BODY, 600); words(code, x, y + 20 * s, 34 * s, INK.lamp); }
  }, front(r) {
    const [a, b] = r.ends, s = r.s, y = M.deck - 5 * s, x0 = a + 120 * s, x1 = b - 120 * s, d = 58 * u; c.strokeStyle = INK.orange; c.lineWidth = 7 * u; c.lineCap = "round"; c.beginPath(); c.moveTo(x0, y); c.bezierCurveTo(x0 + 26 * u, y, x0 + 10 * u, y + d, (x0 + x1) / 2, y + d); c.bezierCurveTo(x1 - 10 * u, y + d, x1 - 26 * u, y, x1, y); c.stroke();
    box(x0 - 14 * u, y - 7 * u, 20 * u, 14 * u, 3 * u, INK.cream); box(x1 - 6 * u, y - 7 * u, 20 * u, 14 * u, 3 * u, INK.cream);
  } },

  gap: { front(r) { // planks nobody has laid yet
    const s = (LAMP / 2) * u, x0 = M.x1; c.strokeStyle = css(rgb(INK.cream), 0.75); c.lineWidth = 2 * u; c.setLineDash([7 * u, 6 * u]);
    for (let k = 0; k < 4; k++) { const x = x0 + 14 * u + k * s; c.globalAlpha = 1 - k * 0.2; rr(x, M.deck, s - 16 * u, 11 * u, 2 * u); c.stroke(); c.beginPath(); c.moveTo(x + s - 24 * u, M.deck + 13 * u); c.lineTo(x + s - 24 * u, M.sea + 8 * u); c.moveTo(x + s - 38 * u, M.deck + 13 * u); c.lineTo(x + s - 38 * u, M.sea + 8 * u); c.stroke(); }
    c.setLineDash([]); c.globalAlpha = 1;
    const x = x0 - 96 * u; for (let i = 0; i < 4; i++) box(x - (i % 2) * 6 * u, M.deck - 9 * u * (i + 1), 78 * u, 7.4 * u, 1.5 * u, i % 2 ? INK.cream2 : INK.cream);
    box(x0 - 9 * u, M.deck - 62 * u, 8 * u, 62 * u, 1, INK.cream); box(x0 - 58 * u, M.deck - 60 * u, 56 * u, 13 * u, 2 * u, INK.orange); for (let i = 0; i < 3; i++) poly([[x0 - 52 * u + i * 18 * u, M.deck - 47 * u], [x0 - 44 * u + i * 18 * u, M.deck - 60 * u], [x0 - 37 * u + i * 18 * u, M.deck - 60 * u], [x0 - 45 * u + i * 18 * u, M.deck - 47 * u]], INK.cream);
  } },
};
/// 40 layers of a model that fills them all: a 32 GB Mac (it holds 26.8) and 16 GB ones (11 each).
const shares = (n) => { const all = 26.8 + 11 * (n - 1), rest = Array.from({ length: n - 1 }, (_, i) => Math.round((440 * (i + 1)) / all) - Math.round((440 * i) / all)); return [40 - rest.reduce((a, b) => a + b, 0), ...rest]; };
/// The seabed, or the foot of its own words when the stops stand below each other.
const floor = (r) => (only ? r.y + r.h - 34 * u : M.bed);
/// Where a number of gigabytes is on the gauge: 7.94 is calm water and 11, all the M1 can hold, is the deck.
const gb = (v) => M.sea - (v - 7.94) * ((M.sea - M.deck) / 3.06);

// ------------------------------------------------------------------ one frame
/// v: { ctx, w, h, cam, metrics, only, time, state }
Scene.draw = (v) => {
  c = v.ctx; W = v.w; H = v.h; cam = v.cam; M = v.metrics; only = v.only; now = v.time; S = v.state; u = M.u; fills = {}; reflections = [];
  M.rise = S.tide && (!only || only.id === "tide") ? (S.tide.held - 7.94) * ((M.sea - M.deck) / 3.06) * (only ? 1 : near("tide")) : 0;
  c.save(); c.translate(-cam, -M.dip);
  const seen = []; for (const s of Scene.sections) if (only ? s === only : s.x < cam + W + 80 && s.x + s.w > cam - 80) for (const r of s.spots) seen.push(Object.assign(r, { tags: [] }));
  const each = (layer) => { for (const r of seen) EX[r.name]?.[layer]?.(r); };
  sky(); lights(); each("sky"); farSea();
  const from = M.x0, to = M.x1;
  piles(from, to); rail(from, to); lamps(from, to);
  // trams on their way, except where a stop has its own
  const hide = seen.map((r) => EX[r.name].hide?.(r)).filter(Boolean), gap = 430 * u, L = S.pairs.length, first = Math.ceil((cam - 200 - S.ride * 62 * u - M.x0) / gap);
  if (!only || !hide.length) for (let k = first; ; k++) { const x = M.x0 + k * gap + S.ride * 62 * u; if (x > cam + W + 200) break; if (x < M.door || x > to - 150 * u || hide.some(([a, b]) => x > a && x < b)) continue; tram(x, S.pairs[((k % L) + L) % L], M.rise > M.sea - M.deck - 6 * u ? { turn: Math.sin(now * 1.4 + k) * 0.05 } : {}); }
  each("back"); deck(from, to);
  if (M.shore > cam - 300 * u && (!only || only.id === "start")) shore();
  each("front"); water(); bed(); each("deep"); each("top"); c.restore();
};
const near = (id) => { const s = Scene.sections.find((q) => q.id === id); if (!s) return 0; const mid = cam + W / 2, d = Math.max(0, s.x - mid + W * 0.15, mid - (s.x + s.w) - W * 0.1); return 1 - smooth(0, W * 0.45, d); };
function shore() {
  const x = M.shore, top = (v) => M.deck - 3 * u - 30 * u * smooth(40, 420, (x - v) / u) - Math.sin((x - v) * 0.006 / u) * 5 * u * smooth(40, 300, (x - v) / u);
  const land = (f, dy, reach) => { c.fillStyle = f; c.beginPath(); c.moveTo(cam - 20, M.bed); for (let v = cam - 20; v < x; v += 12) c.lineTo(v, top(v) + dy); c.lineTo(x, top(x) + dy); c.quadraticCurveTo(x + reach * 0.25 * u, M.sea - 6 * u, x + reach * 0.6 * u, M.sea + 34 * u); c.lineTo(x + reach * 1.6 * u, M.bed); c.fill(); };
  land("#1f3d50", 0, 300); land("#142a41", 26 * u, 230);
  for (let k = 0; k < 40; k++) { const gx = x - 30 * u - k * 33 * u - rnd(k) * 20 * u; if (gx < cam - 20) break; const gy = top(gx) + 3 * u; for (let j = -1; j < 2; j++) line([[gx + j * 3 * u, gy], [gx + j * 8 * u + Math.sin(now * 0.8 + k) * 2.5 * u, gy - (11 + 8 * rnd(k * 3 + j)) * u]], 2.2 * u, "#2f6463"); }
}
Scene.prepare = () => { TRACK = stops(); };
Scene.fresh = () => widths.clear();
window.Scene = Scene;
})();
