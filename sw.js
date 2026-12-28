/* LLM API 요금 계산기 — service worker (오프라인 앱 셸 캐시)
 *
 * - 앱 셸(index.html, styles.css, app.js, manifest.json, 아이콘)은 캐시 우선.
 * - prices.json 은 네트워크 우선(최신 가격 반영), 네트워크 실패 시에만 캐시 폴백.
 * - 모든 경로는 상대경로라 GitHub Pages 하위 경로(/llm-cost-calculator/)와
 *   Cloudflare Pages 루트(/)에서 모두 동작한다.
 */
const CACHE_NAME = 'llm-calc-v2-10';

const PRECACHE = [
  './',
  './index.html',
  './styles.css',
  './app.js',
  './manifest.json',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/icon-maskable-192.png',
  './icons/icon-maskable-512.png',
  './icons/apple-touch-icon.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(PRECACHE.map((url) => new Request(url, { cache: 'reload' }))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith('llm-calc-') && k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  // 외부 도메인(환율 조회 등)은 가로채지도 캐시하지도 않는다 = 네트워크 전용
  if (url.origin !== self.location.origin) return;

  // prices.json: 네트워크 우선 → 성공 시 캐시 갱신, 실패 시에만 캐시 폴백
  if (url.pathname.endsWith('/prices.json')) {
    event.respondWith(networkFirst(req));
    return;
  }

  // 페이지 이동(navigation): 네트워크 우선, 오프라인이면 캐시된 index.html
  if (req.mode === 'navigate') {
    event.respondWith(networkFirst(req, './index.html'));
    return;
  }

  // 앱 셸 정적 파일·아이콘: 캐시 우선
  event.respondWith(cacheFirst(req));
});

async function networkFirst(req, fallbackPath) {
  const cache = await caches.open(CACHE_NAME);
  try {
    const res = await fetch(req, { cache: 'no-store' });
    if (res && res.ok) {
      try { await cache.put(req, res.clone()); } catch (_) { /* noop */ }
    }
    return res;
  } catch (err) {
    const cached = await cache.match(req, { ignoreSearch: true });
    if (cached) return cached;
    if (fallbackPath) {
      const fb = await cache.match(fallbackPath, { ignoreSearch: true });
      if (fb) return fb;
    }
    return new Response(JSON.stringify({ error: 'offline' }), {
      status: 503,
      headers: { 'Content-Type': 'application/json; charset=utf-8' },
    });
  }
}

async function cacheFirst(req) {
  const cache = await caches.open(CACHE_NAME);
  const cached = await cache.match(req, { ignoreSearch: true });
  if (cached) return cached;
  try {
    const res = await fetch(req);
    if (res && res.ok) {
      try { await cache.put(req, res.clone()); } catch (_) { /* noop */ }
    }
    return res;
  } catch (err) {
    return new Response('', { status: 504, statusText: 'Offline' });
  }
}
