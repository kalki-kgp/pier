// The walk (scrolling down moves you along the pier), the clock, and what you can do at each stop.
window.Pier = {};
(() => {
const $ = (id) => document.getElementById(id), root = document.documentElement;
const walk = $("walk"), stage = $("stage"), world = $("world"), view = $("view"), clock = $("clock");
const sections = [...world.querySelectorAll("section")], still = matchMedia("(prefers-reduced-motion: reduce)");
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v)), smooth = (a, b, v) => { const t = clamp((v - a) / (b - a)); return t * t * (3 - 2 * t); };
const said = [...document.querySelectorAll("#answer span")];

// The words on the trams are the recorded answer's, in twos as Pier sends them.
const tokens = said.map((s) => s.textContent).join("").trim().split(/\s+/), pairs = [];
for (let i = 0; i + 1 < tokens.length; i += 2) pairs.push(`${tokens[i]} ${tokens[i + 1]}`);
const state = { cut: 10, sinks: {}, macs: 3, hops: [], guess: { t0: -99 }, step: 0, stepT0: 0, tide: { held: 7.94, asked: 0, fix: false }, old: 0, pick: 0, pairs, wrongs: ["of the", "in a", "it was", "and so"], ride: 0, still: still.matches };
Scene.state = state;

let walking = false, cam = 0, goal = 0, dipBy = 0, vh = 0, vw = 0, tall = 0, time = 0, before = 0, metrics = {}, dirty = true, worldH = 0;
const ctx = view.getContext("2d");

// ------------------------------------------------------------------ layout
const probe = document.createElement("div"); probe.style.cssText = "position:fixed;top:0;height:100svh;visibility:hidden;pointer-events:none"; document.body.append(probe);
const dpr = () => Math.min(devicePixelRatio || 1, 2);
const upright = matchMedia("(max-width: 760px), (max-width: 1100px) and (orientation: portrait)");   // as in style.css
/// Where you stand: a stop and how far along it.
const place = () => { if (!Scene.sections.length || (walking ? cam : scrollY) <= 0) return null; if (walking) { const { s, f } = spotOf(cam); return { id: s.id, f, vw, walking }; } const s = here(); return { id: s.id, f: clamp((scrollY - s.y) / s.h), vw, walking }; };
/// Room for the longest thing each of these lines can say, so nothing jumps when they change.
function reserve() {
  for (const [id, texts] of LONGEST) { const el = $(id), now = el.textContent; let most = 0; el.style.minHeight = ""; for (const t of texts) { el.textContent = t; most = Math.max(most, el.offsetHeight); } el.textContent = now; el.style.minHeight = `${most}px`; }
}
/// Whether every stop's words end above the lamps. If not, the stops stand below each other instead.
const roomy = () => sections.every((el) => { if (el.id === "sank") return true; const top = el.getBoundingClientRect().top, low = Math.max(...[".say", ".note", "footer"].map((q) => el.querySelector(`:scope > ${q}`)).filter((n) => n && n.offsetLeft < vw * 0.4).map((n) => n.getBoundingClientRect().bottom - top)); return low <= metrics.deck - (metrics.phone ? 112 : 138) * metrics.u; });
function layout() {
  const keep = place(), was = scrollY;   // measuring makes the page short for a moment, and the browser scrolls up
  vw = root.clientWidth; vh = probe.offsetHeight || innerHeight; state.still = still.matches;
  const phone = upright.matches, u = clamp(Math.min(vh / 820, vw / 620), 0.72, 1.45);
  metrics = { u, phone, horizon: vh * (phone ? 0.715 : 0.665), deck: Math.round(vh * (phone ? 0.8 : 0.765)), sea: Math.round(vh * (phone ? 0.895 : 0.885)), dip: 0 };
  metrics.bed = metrics.sea + vh * 0.66; dipBy = Math.round(vh * 0.68);
  for (const [k, v] of [["h", vh], ["deck", metrics.deck], ["sea", metrics.sea], ["dip", dipBy]]) root.style.setProperty(`--${k}`, `${v}px`);
  walking = !still.matches && vh >= 480; root.classList.toggle("walk", walking); reserve();
  if (walking && !(Pier.force || roomy())) { walking = false; root.classList.remove("walk"); reserve(); }
  let x = 0;
  Scene.sections = sections.map((el) => {
    const s = { id: el.id, el, x: walking ? el.offsetLeft : x, y: walking ? 0 : el.offsetTop, w: el.offsetWidth, h: el.offsetHeight }; x += s.w;
    const box = el.getBoundingClientRect(), lift = walking && el.id === "sank" ? dipBy : 0;
    s.spots = [...el.querySelectorAll("[data-spot]")].map((n) => { const r = n.getBoundingClientRect(); return { name: n.dataset.spot, x: s.x + r.left - box.left, y: r.top - box.top + lift, w: r.width, h: r.height, el: n }; });
    return s;
  });
  Scene.phone = walking && phone; Scene.fresh(); Scene.prepare();
  if (walking) {
    tall = stage.clientHeight; view.width = vw * dpr(); view.height = tall * dpr(); ctx.setTransform(dpr(), 0, 0, dpr(), 0, 0);
    const last = Scene.sections.at(-1), first = Scene.sections[0], m1 = first.spots[0];
    metrics.x0 = m1.x + m1.w / 2 - 330 * u * (phone ? 1 : 1); metrics.shore = m1.x - (phone ? 10 : 30) * u; metrics.door = m1.x + m1.w / 2; metrics.x0 = metrics.shore - 60 * u;
    metrics.x1 = last.x + last.w * (phone ? 0.2 : 0.3);
    walk.style.height = `${last.x + last.w - vw + tall}px`;
    sections.forEach((el) => el.querySelector(":scope > canvas")?.remove());
  } else { walk.style.height = ""; world.style.transform = ""; }
  if (keep && (keep.vw !== vw || keep.walking !== walking || walking)) {
    const s = Scene.sections.find((q) => q.id === keep.id);
    if (walking) { cam = goal = s.x + keep.f * s.w; scrollTo(0, walk.offsetTop + goal); } else scrollTo(0, s.y + keep.f * s.h);
  } else if (!walking && scrollY !== was) scrollTo(0, was);
  worldH = world.offsetHeight;
  dirty = true;
}
const spotOf = (at) => { const s = Scene.sections.findLast((q) => q.x <= at + 1) || Scene.sections[0]; return { s, f: (at - s.x) / s.w }; };
const here = () => { const mid = walking ? cam + vw * 0.42 : scrollY + vh * 0.4; return Scene.sections.findLast((s) => (walking ? s.x : s.y) <= mid) || Scene.sections[0]; };

// ------------------------------------------------------------------ every frame
const minutes = (t) => { const [h, m] = t.split(":"); return +h * 60 + +m; };
function tell() {
  const at = here(), el = at.el, i = sections.indexOf(el), next = sections[i + 1]; let text = el.dataset.time;
  if (walking && next && next.dataset.time !== "Next") { const mid = cam + vw * 0.42, f = clamp((mid - at.x) / at.w / 0.9 - 0.11), m = Math.round(minutes(text) + (minutes(next.dataset.time) - minutes(text)) * smooth(0.55, 1, f)); text = `${String((m / 60) | 0).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`; }
  if (clock.textContent !== text) { clock.textContent = text; clock.nextElementSibling.hidden = text === "Next"; }
  if (tell.last !== el) { tell.last = el; document.querySelectorAll("#stops a").forEach((a) => a.getAttribute("href") === `#${el.id}` ? a.setAttribute("aria-current", "true") : a.removeAttribute("aria-current")); arrive(el.id); }
}
function frame(ms) { requestAnimationFrame(frame); const dt = Math.min(0.05, (ms - before) / 1000 || 0); before = ms; tick(dt); }
function tick(dt) {
  if (!still.matches) time += dt;
  const target = held(), was = state.tide.held; state.tide.held = still.matches ? target : was + (target - was) * (1 - Math.exp(-dt * 3.2));
  const old = $("old").checked ? 1 : 0; state.old = still.matches ? old : state.old + (old - state.old) * (1 - Math.exp(-dt * 7));
  const flooded = here().id === "tide" && state.tide.held > 11; state.ride += dt * (flooded ? 0.08 : 1);
  if (walking) {
    goal = clamp(scrollY - walk.offsetTop, 0, walk.offsetHeight - tall); cam += (goal - cam) * (1 - Math.exp(-dt * 13)); if (Math.abs(goal - cam) < 0.3) cam = goal;
    const s = Scene.sections.find((q) => q.id === "sank"); metrics.dip = dipBy * smooth(s.x - vw * 0.8, s.x - vw * 0.06, cam) * (1 - smooth(s.x + s.w - vw * 0.94, s.x + s.w - vw * 0.12, cam));
    world.style.transform = `translate3d(${-cam}px,${-metrics.dip}px,0)`;
    Scene.draw({ ctx, w: vw, h: tall, cam, metrics, only: null, time, state });
  } else if (!still.matches || dirty) stacked();
  dirty = false; tell(); write();
}
/// Without the walk, each stop near the window gets its own canvas behind its words.
function stacked() {
  for (const s of Scene.sections) {
    const r = s.el.getBoundingClientRect(), seen = r.bottom > -200 && r.top < innerHeight + 200; let cv = s.el.querySelector(":scope > canvas");
    if (!seen) { cv?.remove(); continue; }
    if (!cv) { cv = document.createElement("canvas"); cv.setAttribute("aria-hidden", "true"); s.el.prepend(cv); }
    if (cv.width !== Math.round(s.w * dpr()) || cv.height !== Math.round(s.h * dpr())) { cv.width = Math.round(s.w * dpr()); cv.height = Math.round(s.h * dpr()); }
    const g = cv.getContext("2d"), u = clamp(s.w / 620, 0.72, 1), under = s.id === "sank", deck = under ? 46 : s.h - 152;
    g.setTransform(dpr(), 0, 0, dpr(), 0, 0);
    const m = { u, phone: s.w <= 760, horizon: deck - 46, deck, sea: deck + 72, bed: under ? s.h - 46 : s.h + 300, dip: 0, x0: s.x - 400, x1: s.x + s.w + 400, shore: -9999, door: -9999 };
    if (s.id === "start") { const k = s.spots[0]; m.shore = s.x + 10; m.x0 = s.x - 40; m.door = k.x + k.w / 2; } if (s.id === "end") m.x1 = s.x + s.w * 0.3;
    Scene.draw({ ctx: g, w: s.w, h: s.h, cam: s.x, metrics: m, only: s, time: time + (still.matches ? 3 : 0), state });
  }
}

// ------------------------------------------------------------------ moving about
function go(id, quick) {
  const s = Scene.sections.find((q) => q.id === id); if (!s) return;
  if (!walking) return s.el.scrollIntoView();
  const y = walk.offsetTop + Math.min(s.x, walk.offsetHeight - tall); quick || Math.abs(y - scrollY) > vw * 2.5 ? (scrollTo(0, y), (cam = goal = y - walk.offsetTop)) : scrollTo({ top: y, behavior: "smooth" });
}
document.addEventListener("click", (e) => { const a = e.target.closest('a[href^="#"]'); if (!a) return; e.preventDefault(); $("stops").hidePopover?.(); const id = a.hash.slice(1); history.replaceState(null, "", id === "start" ? location.pathname + location.search : a.hash); go(id); if (a.classList.contains("skip")) sections.find((s) => s.id === id)?.querySelector("a,button")?.focus({ preventScroll: true }); });
world.addEventListener("focusin", (e) => { if (!walking || !e.target.matches(":focus-visible")) return; const r = e.target.getBoundingClientRect(); if (r.left < 0 || r.right > vw) { const s = Scene.sections.find((q) => q.el.contains(e.target)), x = r.left + cam; scrollTo(0, walk.offsetTop + Math.max(s.x, x + r.width + 24 - vw)); } });
addEventListener("keydown", (e) => { if (!walking || e.metaKey || e.ctrlKey || e.altKey || e.target.matches("input") || !/^Arrow(Left|Right)$/.test(e.key)) return; e.preventDefault(); const i = sections.indexOf(here().el), to = sections[i + (e.key === "ArrowRight" ? 1 : -1)]; if (to) go(to.id); });
addEventListener("wheel", (e) => { if (walking && Math.abs(e.deltaX) > Math.abs(e.deltaY)) { e.preventDefault(); scrollBy(0, e.deltaX); } }, { passive: false });
{ // a sideways swipe moves you too
  let from = null, last = 0, speed = 0, when = 0, side = false;
  stage.addEventListener("touchstart", (e) => { from = walking && e.touches.length === 1 && !e.target.closest("input") ? [e.touches[0].clientX, e.touches[0].clientY] : null; side = false; speed = 0; if (from) last = from[0]; }, { passive: true });
  stage.addEventListener("touchmove", (e) => { if (!from) return; const t = e.touches[0]; if (!side) { const dx = Math.abs(t.clientX - from[0]), dy = Math.abs(t.clientY - from[1]); if (dx > 8 && dx > dy * 1.2) side = true; else if (dy > 8) return void (from = null); else return; } if (e.cancelable) e.preventDefault(); const d = last - t.clientX, n = performance.now(); speed = d / Math.max(8, n - when); when = n; last = t.clientX; scrollBy(0, d); }, { passive: false });
  stage.addEventListener("touchend", () => { if (side && metrics.phone) return settle(Math.abs(speed) > 0.3 ? Math.sign(speed) : 0); if (!side) return; let v = speed * 16, id = 0; const slide = () => { v *= 0.95; if (Math.abs(v) < 0.4) return; scrollBy(0, v); id = requestAnimationFrame(slide); }; slide(); stage.addEventListener("touchstart", () => cancelAnimationFrame(id), { once: true, passive: true }); });
  // On a phone every rest is at a whole screen: the next one in the direction you moved, else the one you left.
  let rest = null, down = false;
  const settle = (way = 0) => {
    if (!walking || !metrics.phone || rest === null) return;
    const y = scrollY - walk.offsetTop, end = walk.offsetHeight - tall, moved = scrollY - rest; way ||= Math.abs(moved) > vw * 0.12 ? Math.sign(moved) : 0;
    const screens = Scene.sections.flatMap((s) => Array.from({ length: Math.max(1, Math.round(s.w / vw)) }, (_, k) => Math.min(end, s.x + k * vw)));
    const to = way > 0 ? screens.find((x) => x >= y - 2) ?? end : way < 0 ? screens.findLast((x) => x <= y + 2) ?? 0 : screens.reduce((a, b) => (Math.abs(b - y) < Math.abs(a - y) ? b : a));
    rest = null; if (Math.abs(to - y) > 2) scrollTo({ top: walk.offsetTop + to, behavior: "smooth" });
  };
  addEventListener("touchstart", (e) => { down = true; rest = e.target.closest?.("input") ? null : scrollY; }, { passive: true });
  addEventListener("touchend", (e) => { down = e.touches.length > 0; }, { passive: true });
  addEventListener("scrollend", () => { if (!down && !side) settle(); });
}

// ------------------------------------------------------------------ 00:48, the cut
function cut() {
  const n = (state.cut = +$("cut").value), a = 0.76 * n, b = 22.5 + (10 - n) * 0.75; $("cut-n").textContent = n;
  $("cut-say").textContent = a > 11 ? `The M1 goes under: ${a.toFixed(1)} GB, and it can hold 11.` : b > 26.8 ? `The M5 goes under: ${b.toFixed(1)} GB, and it can hold 26.8.` : n === 10 ? "Both float. This is the cut Pier used." : a > 9.5 ? "Both float, but the M1 has no room left for a conversation." : b > 25.3 ? "Both float, but the M5 has no room left for a conversation." : "Both float."; dirty = true;
}
$("cut").addEventListener("input", cut);

// ------------------------------------------------------------------ 01:08, more Macs
const COUNT = ["One Mac runs whatever fits it. No pier needed.", "Two share a model that fits on neither. With Qwen4 models, both work at the same time.", ...["Three", "Four", "Five"].map((n) => `${n} share one model, taking turns. That buys room, not speed. Qwen4 stops at two.`)];
function macs() { const n = (state.macs = +$("macs").value); $("macs-n").textContent = n; $("macs-say").textContent = COUNT[n - 1]; dirty = true; }
$("macs").addEventListener("input", macs);

// ------------------------------------------------------------------ 03:26, your turn to guess
const QUIZ = [["These posts are called", ["pilings", "legs", "friends"], "pilings"], ["Like fingers squeezing into soft", ["sand", "earth", "butter"], "earth"], ["Kind of like a ladder turned", ["over", "upside down", "sideways"], "sideways"], ["They hold each other up like friends linking", ["arms", "hands", "accounts"], "arms"]];
let turn = 0, hits = 0, waitFor = 0;
const HINT = $("guess-say").textContent;
function deal() {
  if (!turn) $("guess-say").textContent = HINT;
  const [text, options] = QUIZ[turn]; $("quiz").firstChild.data = `${text} `; $("quiz").querySelector("b").textContent = "\u2026";
  $("picks").replaceChildren(...options.map((o) => { const b = document.createElement("button"); b.type = "button"; b.textContent = o; b.onclick = () => guess(b, o); return b; })); state.guess = { t0: -99 };
}
function guess(button, word) {
  const right = QUIZ[turn][2], ok = word === right, had = document.activeElement === button; hits += ok; state.guess = { t0: time, word, right: ok, fix: right }; dirty = true;
  $("quiz").querySelector("b").textContent = `${right}.`;
  for (const b of $("picks").children) { b.disabled = true; if (b.textContent === right) b.dataset.is = "right"; else if (b === button) b.dataset.is = "wrong"; }
  turn++; const over = turn === QUIZ.length;
  $("guess-say").textContent = (ok ? "Right, that saved a trip." : `Overboard. The model wrote "${right}".`) + (over ? ` You got ${hits} of ${QUIZ.length}. ${hits >= 3 ? "Pier could use you." : "It's harder than it looks."}` : "");
  const back = (b) => { if (had && here().id === "guess" && document.activeElement === document.body) b.focus({ preventScroll: true }); };   // not if you have walked on
  clearTimeout(waitFor); waitFor = setTimeout(() => { if (over) { turn = hits = 0; const b = document.createElement("button"); b.type = "button"; b.textContent = "Guess again"; b.onclick = () => { deal(); $("picks").firstChild.focus({ preventScroll: true }); }; $("picks").replaceChildren(b); back(b); } else { deal(); back($("picks").firstChild); } }, still.matches ? 1800 : 3100);
}
deal();

// ------------------------------------------------------------------ 04:12, the ideas one by one
const STEPS = ["The M1 runs its layers, sends the result over the cable, and waits for the M5 to finish.",
  "The M1 starts on the next pair while the M5 checks this one. After a wrong guess, the pair behind it goes overboard.",
  "A newer guess can disagree with a pair already on its way. That pair was wrong 57 of 63 times, so Pier swaps it.",
  "After a pause of 15 to 30 ms, the M5's next pass is 25 to 34% slower. Pointless work while it waits keeps it awake."];
$("steps").addEventListener("change", (e) => { state.step = +e.target.value; state.stepT0 = time; $("step-say").textContent = STEPS[state.step]; dirty = true; });

// ------------------------------------------------------------------ 16:11, the tide
const held = () => { const { asked, fix } = state.tide; return fix ? 7.71 + (0.17 * asked) / 8 : 7.94 + (4.36 * asked) / 7; };
function tide() {
  const { asked, fix } = state.tide, most = fix ? 8 : 7, v = held().toFixed(2);
  $("tide-say").textContent = !asked ? `The M1 holds ${fix ? "7.71" : "7.94"} GB. No questions yet.` : asked < most ? `The M1 holds ${v} GB after ${asked} question${asked > 1 ? "s" : ""}.${!fix && +v > 11 ? " Past 11 GB its memory slows to a crawl." : ""}` : fix ? "7.88 GB after 8 questions. A long answer still runs at 24.5 tokens a second." : "12.30 GB after 7 questions. A long answer drops to 14.0 tokens a second. Turn on the fix.";
  $("ask").textContent = asked === most ? "Start over" : "Ask a question"; dirty = true;
}
$("ask").onclick = () => { const s = state.tide; s.asked = s.asked === (s.fix ? 8 : 7) ? 0 : s.asked + 1; tide(); };
$("fix").onchange = (e) => { const s = state.tide; s.fix = e.target.checked; s.asked = s.fix ? Math.min(8, s.asked + (s.asked === 7 ? 1 : 0)) : Math.min(7, s.asked); tide(); };

// ------------------------------------------------------------------ 16:39, the birds
const KIND = { chat: "a chat", sum: "a sum", think: "thinking first, then a multiplication", needle: "finding a number in a long text", two: "two questions at the same moment", stop: "stopped halfway" };
const tests = () => ($("old").checked ? LONG_TESTS.before : LONG_TESTS.after), START = [16 * 3600 + 11 * 60, 16 * 3600 + 39 * 60];
state.hours = (t) => { const m = Math.round((START[$("old").checked ? 0 : 1] + t) / 60); return `${(m / 60) | 0}:${String(m % 60).padStart(2, "0")}`; };
function follow(i) {
  const list = tests(); i = clamp(i, 0, list.length - 1); state.pick = i; const [t, kind, v, f] = list[i];
  $("req").max = list.length; $("req").value = i + 1; $("req-n").textContent = i + 1;
  $("req-say").textContent = `Minute ${(t / 60) | 0}: ${KIND[kind]}${v ? `, ${v} tokens a second` : ""}${f ? `, first word after ${f} s` : ""}.`; dirty = true;
}
$("req").addEventListener("input", (e) => follow(+e.target.value - 1));
$("old").addEventListener("change", () => { follow(Math.min(state.pick, tests().length - 1)); beside("watch"); });
document.querySelector('[data-spot="birds"]').addEventListener("pointermove", (e) => {
  const s = Scene.sections.find((q) => q.id === "watch"), r = s.spots[0]; if (!r.spots) return; const box = s.el.getBoundingClientRect(), x = e.clientX - box.left + s.x, y = e.clientY - box.top; let best = 40, hit = -1;
  for (const [px, py, i] of r.spots) { const d = Math.hypot(px - x, py - y); if (d < best) { best = d; hit = i; } } if (hit >= 0) follow(hit);
});

// ------------------------------------------------------------------ 17:31, the answer
const at = said.map((s) => +s.dataset.t), end = at.at(-1), meter = $("meter"); let since = -1, shown = 0, played = false;
function play() { played = true; if (still.matches) return; since = time; shown = 0; $("answer").classList.add("live"); said.forEach((s) => s.classList.remove("on")); }
function write() {
  if (since < 0) return; const t = (time - since) * 1000; while (shown < at.length && at[shown] <= t) said[shown++].classList.add("on");
  if (t < end) return void (meter.textContent = shown ? `${(t / 1000).toFixed(1)} seconds` : "Reading the question");
  since = -1; $("answer").classList.remove("live"); meter.textContent = "136 tokens in 6.8 seconds";
}
/// On a phone the picture stands on the next screen: go and look.
function beside(id) { if (walking && metrics.phone) scrollTo({ top: walk.offsetTop + Scene.sections.find((q) => q.id === id).x + vw, behavior: "smooth" }); }
$("again").onclick = () => { beside("writes"); play(); };
function arrive(id) { if (id === "writes" && !played) play(); if (id === "both") state.stepT0 = time; if (id === "fleet") state.hops = []; }

// ------------------------------------------------------------------ go
const LONGEST = [["cut-say", ["Both float, but the M1 has no room left for a conversation.", "The M5 goes under: 29.3 GB, and it can hold 26.8."]], ["macs-say", COUNT], ["guess-say", [HINT, 'Overboard. The model wrote "sideways". You got 2 of 4. It\'s harder than it looks.']], ["step-say", STEPS],
  ["tide-say", ["The M1 holds 11.68 GB after 6 questions. Past 11 GB its memory slows to a crawl.", "12.30 GB after 7 questions. A long answer drops to 14.0 tokens a second. Turn on the fix."]], ["req-say", ["Minute 41: thinking first, then a multiplication, 45 tokens a second, first word after 0.5 s."]]];
cut(); macs(); tide(); follow(0);
let again = 0; const later = () => { clearTimeout(again); again = setTimeout(() => { const w = root.clientWidth, h = probe.offsetHeight; if (w !== vw || h !== vh || (!walking && world.offsetHeight !== worldH)) layout(); }, 120); };
addEventListener("resize", later); addEventListener("scroll", () => { dirty = true; }, { passive: true }); addEventListener("hashchange", () => go(location.hash.slice(1) || "start", true)); still.addEventListener("change", layout); new ResizeObserver(() => { if (!walking) later(); }).observe(world);
layout(); if (location.hash) go(location.hash.slice(1), true); else if (walking) { goal = clamp(scrollY - walk.offsetTop, 0, 1e6); cam = goal; }
document.fonts?.ready.then(() => { layout(); if (location.hash && here().id === "start") go(location.hash.slice(1), true); });
requestAnimationFrame(frame);
window.Pier = { layout, words: () => sections.map((el) => { const top = el.getBoundingClientRect().top; return [el.id, Math.round(Math.max(...[".say", ".note", "footer"].map((q) => el.querySelector(`:scope > ${q}`)).filter((n) => n && n.offsetLeft < vw * 0.4).map((n) => n.getBoundingClientRect().bottom - top)) - metrics.deck + (metrics.phone ? 112 : 138) * metrics.u)]; }), go, state, tick(seconds) { for (let t = 0; t < seconds; t += 0.04) tick(0.04); }, get cam() { return cam; }, get walking() { return walking; } };
})();
