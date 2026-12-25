// Static page, plus /download, which always leads to the newest release's installer.
const REPO = "https://github.com/kalki-kgp/pier";
const ua = { "User-Agent": "pier-site" };

async function newest() {
  const cache = caches.default, key = new Request("https://pier.paperknife.app/__newest");
  const hit = await cache.match(key);
  if (hit) return hit.text();
  // The redirect of releases/latest names the tag and, unlike GitHub's API, has no hourly limit.
  const res = await fetch(`${REPO}/releases/latest`, { method: "HEAD", redirect: "manual", headers: ua });
  const tag = (res.headers.get("Location") || "").match(/\/releases\/tag\/(v[\d.]+)$/)?.[1];
  if (!tag) return null;
  const url = `${REPO}/releases/download/${tag}/Pier-${tag.slice(1)}.dmg`;
  if (!(await fetch(url, { method: "HEAD", headers: ua })).ok) return null;
  await cache.put(key, new Response(url, { headers: { "Cache-Control": "max-age=300" } }));
  return url;
}

export default {
  async fetch(request, env) {
    if (new URL(request.url).pathname !== "/download") return env.ASSETS.fetch(request);
    const url = await newest().catch(() => null);
    return new Response(null, { status: 302, headers: { Location: url || `${REPO}/releases/latest`, "Cache-Control": "no-store" } });
  },
};
