/* Service worker of the gym app: the app shell and the last day plan, for when the PC does not answer.
   Network first (fresh code and data whenever the PC is up), the cache after a short timeout. */
const VERSAO = 'academia-v26';
const SHELL = ['/app/', '/app/index.html', '/app/app.css', '/app/app.js', '/app/telas.js', '/app/dial.js', '/app/tecnica.js',
  '/app/manifest.json', '/app/icon-192.png', '/app/icon-512.png'];
const PLANO = '/api/treino/hoje';

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(VERSAO).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys()
    .then((ks) => Promise.all(ks.filter((k) => k !== VERSAO).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

/* fetch with a deadline: a PC that is off behind Tailscale does not refuse, it just never answers */
function comPrazo(req, ms) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), ms);
  return fetch(req, { signal: ctl.signal }).finally(() => clearTimeout(t));
}

/* the network answer, or the saved copy when the PC is unreachable: no network, timeout, or a 5xx (Tailscale
   serve answers 502 while recomp serve is down) */
async function redeOuCache(req, chave, ms, marcar) {
  const cache = await caches.open(VERSAO);
  const doCache = async () => {
    const salvo = await cache.match(chave);
    if (!salvo || !marcar) return salvo;
    // the app tells a saved plan from a fresh one by this header
    const h = new Headers(salvo.headers);
    h.set('X-Do-Cache', '1');
    return new Response(await salvo.blob(), { status: 200, headers: h });
  };
  let r;
  try {
    r = await comPrazo(req, ms);
  } catch (err) {
    const salvo = await doCache();
    if (!salvo) throw err;
    return salvo;
  }
  if (r.status >= 500) return (await doCache()) || r;
  if (r.ok) cache.put(chave, r.clone());
  return r;
}

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (url.pathname === PLANO) {
    e.respondWith(redeOuCache(req, PLANO + url.search, 6000, true));  // one saved copy per workout asked for
  } else if (url.pathname.startsWith('/api/exercicio/')) {
    e.respondWith(redeOuCache(req, url.pathname + url.search, 6000, true));  // history and technique card of a machine seen online (per workout)
  } else if (url.pathname.startsWith('/app/')) {
    const chave = url.pathname === '/app/index.html' ? '/app/' : url.pathname;
    e.respondWith(redeOuCache(req, chave, 3000, false));
  }
});
