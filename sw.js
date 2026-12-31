/* LLM API 요금 계산기 — service worker (오프라인 앱 셸 캐시)
 *
 * - 앱 셸(index.html, styles.css, app.js, manifest.json, 아이콘)은 캐시 우선.
 * - prices.json 은 네트워크 우선(최신 가격 반영), 네트워크 실패 시에만 캐시 폴백.
 * - 페이지 이동(navigation)은 네트워크 우선. 오프라인이면 문서별 캐시를 먼저 쓰고,
 *   캐시에 없는 문서에는 index.html 계산기를 대신 보여 주지 않고 간결한 오프라인 안내를 돌려준다.
 * - activate 는 이 앱 접두사(llm-calc-) 캐시만 정리해 같은 origin(supanu-a.github.io)의
 *   다른 앱 캐시는 지우지 않는다.
 * - 모든 경로는 상대경로라 GitHub Pages 하위 경로(/llm-cost-calculator/)와
 *   Cloudflare Pages 루트(/)에서 모두 동작한다.
 */
const CACHE_NAME = 'llm-calc-v2-18';

const PRECACHE = [
  './',
  './index.html',
  './styles.css',
  './pages.css',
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

  // 페이지 이동(navigation): 네트워크 우선. 오프라인이면 문서별 캐시 → 앱 셸 → 오프라인 안내
  if (req.mode === 'navigate') {
    event.respondWith(networkFirst(req));
    return;
  }

  // 앱 셸 정적 파일·아이콘: 캐시 우선
  event.respondWith(cacheFirst(req));
});

function isAppShellRequest(req) {
  const scope = new URL(self.registration.scope);
  const path = new URL(req.url).pathname;
  return path === scope.pathname || path === scope.pathname + 'index.html';
}

async function networkFirst(req) {
  const cache = await caches.open(CACHE_NAME);
  try {
    const res = await fetch(req, { cache: 'no-store' });
    if (res && res.ok) {
      // 문서는 문서별로, prices.json 은 가격표로 캐시해 오프라인일 때 같은 응답을 돌려준다.
      try { await cache.put(new Request(req.url), res.clone()); } catch (_) { /* noop */ }
    }
    return res;
  } catch (err) {
    const cached = await cache.match(req, { ignoreSearch: true });
    if (cached) return cached;
    if (req.mode === 'navigate') {
      if (isAppShellRequest(req)) {
        const shell = await cache.match('./index.html', { ignoreSearch: true });
        if (shell) return shell;
      }
      return offlineDocument();
    }
    return new Response(JSON.stringify({ error: 'offline' }), {
      status: 503,
      headers: { 'Content-Type': 'application/json; charset=utf-8' },
    });
  }
}

function offlineDocument() {
  const home = self.registration.scope;
  const html = '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
    + '<meta name="viewport" content="width=device-width, initial-scale=1">'
    + '<meta name="robots" content="noindex">'
    + '<title>오프라인 · LLM API 요금 계산기</title>'
    + '<style>html,body{margin:0;background:#ffffff;color:#0f172a;font-family:system-ui,-apple-system,"Segoe UI",sans-serif}'
    + 'main{max-width:440px;margin:0 auto;padding:64px 24px}h1{font-size:24px;margin:0 0 12px}'
    + 'p{margin:0 0 8px;line-height:1.5}a{display:inline-flex;align-items:center;min-height:44px;margin-top:20px;'
    + 'padding:0 18px;border-radius:999px;background:#2563eb;color:#ffffff;font-weight:700;text-decoration:none}</style>'
    + '</head><body><main><h1>오프라인 상태예요</h1>'
    + '<p lang="ko">이 문서는 아직 저장되지 않았어요. 인터넷에 연결한 뒤 다시 열어 주세요.</p>'
    + '<p lang="en">You are offline and this page has not been saved yet. Reconnect and try again.</p>'
    + '<p lang="ja">オフラインのため、このページはまだ保存されていません。接続してから再度お試しください。</p>'
    + '<a href="' + home + '" lang="ko">계산기로 가기</a></main></body></html>';
  return new Response(html, {
    status: 503,
    statusText: 'Offline',
    headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' },
  });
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
