// そらメモのサービスワーカー（オフラインでも開けるようにする）
// ・アプリ本体と設定（HTML・config.js など）は、保存した版をすぐ出し、裏で新しい版を取って保存し直す（11/13：電波の弱い所でも待たずに開く）
//   新しい版を配ると sw.js の版も変わるので、新しいサービスワーカーに切り替わったときにアプリが「新しい版が届きました」を出す（今の仕組みのまま）
//   保存した版がまだないとき（はじめて開いたとき）は、網から取る
// ・アイコンや、版の番号が付いた外部の部品・フォントは、保存した版を使う
// ・サーバー（Supabase）などとの通信には手を出さない（失敗は失敗としてアプリに伝える）
const CACHE = "soramemo-ee4f38773f";   // 配る用を作るとき（tools/build.mjs）に中身から自動で付く
const CORE = ["./", "./index.html", "./config.js", "./manifest.webmanifest", "./icon.svg", "./icon-192.png", "./icon-512.png", "./privacy.html", "./terms.html", "./tokushoho.html", "./fonts/mincho0-c42bc8c37b.woff2", "./fonts/dot0-0d6887d199.woff2", "./fonts/sign0-f1515440d1.woff2", "./fonts/flyr0-a7ef266fb9.woff2", "./fonts/flyb0-eeb1eb4803.woff2"];
// フォント（fonts/ の中身はファイル名に中身の印が付いている）は、版が変わっても消さない別の保存場所に置く（公開のたびに取り直さない）
const FONTS = "soramemo-fonts";
const CDN = ["https://cdn.jsdelivr.net/", "https://fonts.googleapis.com/", "https://fonts.gstatic.com/"];

const isFont = (u) => u.origin === location.origin && /\/fonts\/[^/]+\.woff2$/.test(u.pathname);
self.addEventListener("install", (e) => {
  e.waitUntil(Promise.all([caches.open(CACHE), caches.open(FONTS)]).then(async ([c, f]) => {
    const fonts = CORE.filter((p) => p.startsWith("./fonts/"));
    await c.addAll(CORE.filter((p) => !p.startsWith("./fonts/")));
    for (const p of fonts) if (!(await f.match(p))) await f.add(p);
  }));
  self.skipWaiting();
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE && k !== FONTS).map((k) => caches.delete(k))))
    // 古いフォントがたまりすぎたら一度空にする（使うものはまた保存される）
    .then(() => caches.open(FONTS)).then(async (f) => { if ((await f.keys()).length > 80) await caches.delete(FONTS); })
    .then(() => self.clients.claim()));
});

async function networkFirst(req, fallback) {
  const cache = await caches.open(CACHE);
  try {
    const res = await fetch(req);
    if (res.ok) cache.put(req, res.clone());
    return res;
  } catch (e) {
    return (await cache.match(req, { ignoreSearch: true })) || (fallback && (await cache.match(fallback))) || Response.error();
  }
}
async function staleWhileRevalidate(e, fallback) {
  const req = e.request, cache = await caches.open(CACHE);
  const hit = (await cache.match(req, { ignoreSearch: true })) || (fallback && (await cache.match(fallback)));
  const net = fetch(req).then((res) => (res.ok ? cache.put(req, res.clone()).then(() => res) : res));
  if (hit) { e.waitUntil(net.catch(() => {})); return hit; }
  return net.catch(() => networkFirst(req, fallback));
}
async function cacheFirst(req, name = CACHE) {
  const cache = await caches.open(name), hit = await cache.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok || res.type === "opaque") cache.put(req, res.clone());
  return res;
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin === location.origin) {
    const isPage = req.mode === "navigate" || /\.(html|js|webmanifest)$/.test(url.pathname) || url.pathname.endsWith("/");
    e.respondWith(isPage ? staleWhileRevalidate(e, req.mode === "navigate" ? "./index.html" : null) : cacheFirst(req, isFont(url) ? FONTS : CACHE));
    return;
  }
  if (CDN.some((p) => req.url.startsWith(p))) e.respondWith(cacheFirst(req));
  // それ以外（Supabase など）はそのまま通す
});

// スマホへの通知（遅れ・ダイバートの推定、特別塗装機）。サーバーの flight-watch・airport-traffic から届く
self.addEventListener("push", (e) => {
  let d = {}; try { d = e.data ? e.data.json() : {}; } catch (_) { d = { body: e.data ? e.data.text() : "" }; }
  // 同じ便の通知は同じ tag で上書きする。renotify は届いた中身に tag があるときだけ渡す（上書きのときも鳴らす）
  e.waitUntil(self.registration.showNotification(d.title || "そらメモ", { body: d.body || "", tag: d.tag || "soramemo", renotify: !!(d.tag && d.renotify), icon: "icon-192.png", badge: "icon-192.png", data: { url: typeof d.url === "string" && (d.url.startsWith("./#ops") || /^\.\/#special-[A-Z0-9-]{2,10}$/.test(d.url)) ? d.url : "./#ops" } }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((cs) => {
    for (const c of cs) if ("focus" in c) { c.postMessage({ type: "open-ops", url: e.notification.data && e.notification.data.url }); return c.focus(); }
    return self.clients.openWindow((e.notification.data && e.notification.data.url) || "./");
  }));
});
