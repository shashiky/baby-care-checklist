// Keeps a copy of the app so it opens with no internet and with the local server stopped.
// Entries are not handled here: they live in IndexedDB (see index.html).
const CACHE = 'bcc-app-1';
const PAGE = new URL('./', self.registration.scope).href;
const FILES = ['manifest.webmanifest', 'icon-192.png', 'icon-512.png'].map(f => new URL(f, PAGE).href);
const FONTS = 'https://fonts.googleapis.com/css2?family=Fredoka:wght@500;600&family=Nunito:wght@400;600;700&display=swap';
const isFont = u => u.startsWith('https://fonts.googleapis.com/') || u.startsWith('https://fonts.gstatic.com/');

// Another project may be served on the same port one day. Never store its page as ours.
const isApp = async r => r.ok && (await r.clone().text()).includes('<title>Baby care checklist</title>');

async function warmFonts() {
  const c = await caches.open(CACHE), css = await fetch(FONTS);
  if (!css.ok) return;
  const urls = [...(await css.clone().text()).matchAll(/\/\* latin \*\/[^}]*url\(([^)]+)\)/g)].map(m => m[1]);
  await c.put(FONTS, css);
  await Promise.all([...new Set(urls)].map(u => c.add(u)));
}

self.addEventListener('install', e => e.waitUntil((async () => {
  const c = await caches.open(CACHE), page = await fetch(PAGE, { cache: 'no-cache' });
  if (!await isApp(page)) throw new Error('This is not the app');
  await c.put(PAGE, page);
  await c.addAll(FILES);
  await self.skipWaiting();
})()));

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k.startsWith('bcc-app-') && k !== CACHE) await caches.delete(k);
    await self.clients.claim();
  })());
  warmFonts().catch(() => {}); // nice to have, so it must not hold anything up
});

// Newest version when the server answers quickly, otherwise the stored copy.
async function appFile(key, check) {
  const c = await caches.open(CACHE), kept = await c.match(key);
  const net = fetch(key, { cache: 'no-cache' }).then(async r => {
    if (await check(r)) await c.put(key, r.clone());
    return r;
  });
  if (!kept) return net;
  const slow = new Promise(ok => setTimeout(ok, 2500, kept));
  return Promise.race([net.then(r => r.ok ? r : kept, () => kept), slow]);
}

async function font(request) {
  const c = await caches.open(CACHE), kept = await c.match(request.url);
  if (kept) return kept;
  const r = await fetch(request.url);
  if (r.ok) await c.put(request.url, r.clone());
  return r;
}

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  const u = new URL(e.request.url), url = u.origin + u.pathname;
  if (e.request.mode === 'navigate' && (url === PAGE || url === PAGE + 'index.html')) e.respondWith(appFile(PAGE, isApp));
  else if (FILES.includes(url)) e.respondWith(appFile(url, r => r.ok));
  else if (isFont(e.request.url)) e.respondWith(font(e.request));
});
