// The page, /download (the newest release's installer) and /latest.json (the app's daily question
// whether there is a newer Pier). Each adds one to a total for the day in D1 (pier-stats): no
// addresses, no IDs, no cookies. Read the totals with `pier-stats`.
const REPO = "https://github.com/kalki-kgp/pier";
const API = "https://api.github.com/repos/kalki-kgp/pier/releases/latest";
const ua = { "User-Agent": "pier-site" };
const BOT = /bot|crawl|spider|slurp|facebookexternalhit|embedly|preview|curl|wget|python|httpx|go-http|node-fetch|axios|headless|lighthouse|monitor|uptime|scan/i;

/// Keeps an answer for five minutes, so GitHub is asked rarely.
async function remembered(name, ask) {
  const cache = caches.default, key = new Request(`https://pier.paperknife.app/__${name}`);
  const hit = await cache.match(key);
  if (hit) return hit.text();
  const text = await ask().catch(() => null);
  if (text) await cache.put(key, new Response(text, { headers: { "Cache-Control": "max-age=300" } }));
  return text;
}

// The redirect of releases/latest names the tag and, unlike GitHub's API, has no hourly limit.
const installer = () => remembered("installer", async () => {
  const res = await fetch(`${REPO}/releases/latest`, { method: "HEAD", redirect: "manual", headers: ua });
  const tag = (res.headers.get("Location") || "").match(/\/releases\/tag\/(v[\d.]+)$/)?.[1];
  const url = tag && `${REPO}/releases/download/${tag}/Pier-${tag.slice(1)}.dmg`;
  return url && (await fetch(url, { method: "HEAD", headers: ua })).ok ? url : null;
});

/// The parts of GitHub's description of the newest release that the app reads, in GitHub's words.
const release = () => remembered("release", async () => {
  const res = await fetch(API, { headers: { ...ua, Accept: "application/vnd.github+json" } });
  if (!res.ok) return null;
  const { tag_name, html_url, body, assets } = await res.json();
  return JSON.stringify({ tag_name, html_url, body,
    assets: assets.map(({ name, browser_download_url, digest }) => ({ name, browser_download_url, digest })) });
});

/// The site that sent the visitor, unless it is this one.
function source(request, own) {
  try {
    const host = new URL(request.headers.get("Referer")).hostname.replace(/^www\./, "");
    return host === own ? "" : host;
  } catch {
    return "";
  }
}

const like = (value, shape) => (shape.test(value || "") ? value : "");
const tag = (value) => (value || "").replace(/[^\w.:/-]/g, "").slice(0, 40);

function count(request, env, ctx, kind, row = {}) {
  const r = { version: "", os: "", chip: "", macs: 0, since: "", ref: "", src: "", bot: 0, ...row };
  ctx.waitUntil(env.STATS.prepare(
    `INSERT INTO hits (day, kind, version, os, chip, macs, since, country, ref, src, bot, n) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
     ON CONFLICT (day, kind, version, os, chip, macs, since, country, ref, src, bot) DO UPDATE SET n = n + 1`)
    .bind(new Date().toISOString().slice(0, 10), kind, r.version, r.os, r.chip, r.macs, r.since, request.cf?.country || "", r.ref, r.src, r.bot)
    .run().catch(() => {}));
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url), q = url.searchParams;
    const visitor = { ref: tag(q.get("ref")), src: tag(q.get("src") || source(request, url.hostname)), bot: BOT.test(request.headers.get("User-Agent") || "") ? 1 : 0 };

    if (url.pathname === "/download") {
      if (request.method === "GET") count(request, env, ctx, "download", visitor);
      return new Response(null, { status: 302, headers: { Location: (await installer()) || `${REPO}/releases/latest`, "Cache-Control": "no-store" } });
    }

    if (url.pathname === "/latest.json") {
      const version = like(q.get("v"), /^\d+(\.\d+){1,3}$/);
      if (version && request.method === "GET") {
        count(request, env, ctx, like(q.get("kind"), /^(new|manual)$/) || "check", {
          version, os: like(q.get("os"), /^\d+(\.\d+){0,2}$/), chip: like(q.get("chip"), /^M\d{1,2}( (Pro|Max|Ultra))?$/),
          macs: Number(like(q.get("macs"), /^\d$/)), since: like(q.get("since"), /^(\d{4}-\d\d-\d\d|before-[\d.]{3,8})$/) });
      }
      const text = await release();
      return new Response(text || "GitHub didn't answer", { status: text ? 200 : 502, headers: { "Content-Type": text ? "application/json" : "text/plain", "Cache-Control": "no-store" } });
    }

    const page = await env.ASSETS.fetch(request);
    const known = page.status === 304;  // a returning visitor whose browser still has the page
    if (url.pathname !== "/" || request.method !== "GET" || !(page.ok || known)) return page;
    if (!/prefetch/.test(request.headers.get("Sec-Purpose") || "")) count(request, env, ctx, "visit", visitor);
    // The download links say where the visit came from, so a download can be credited to it.
    const from = new URLSearchParams(Object.entries({ ref: visitor.ref, src: visitor.src }).filter(([, v]) => v));
    return from.size && !known ? new HTMLRewriter().on('a[href="/download"]', { element(a) { a.setAttribute("href", `/download?${from}`); } }).transform(page) : page;
  },
};
