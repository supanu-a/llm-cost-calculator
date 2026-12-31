/* LLM API 요금 계산기 — app.js (v2)
 *
 * 원칙
 *  - 가격 데이터(prices.json)는 UI와 완전히 분리되어 fetch('./prices.json')로만 불러온다.
 *  - 검증 실패 · 파일 로드 실패 · 7일 초과 · 미래 날짜 · 출처 누락 · unverified · retired 가격은
 *    '재확인 필요' 배지로 표시하고 확정 비교에서 제외한다.
 *  - v2는 텍스트 일반 과금만 계산한다(캐시·배치·도구 호출·세금 제외 · 추론 토큰은 과금 시 출력 토큰에 합산).
 *  - v2 추가: 💬 대화량으로 계산(쉬운 모드) 기본 탭 · 토큰 확인 가이드 · Gemini 3.8 Flash 기준일 단가 토글 ·
 *    Short/100,000토큰 이하 가정 고지 · 구독 API 크레딧 차감 전 비교 고지 · PWA(manifest + service worker).
 */
(() => {
  'use strict';

  // GA4 측정 ID — 비어 있으면 외부 스크립트를 불러오지 않고 이벤트 훅만 동작한다.
  const GA4_ID = "";

  const MAX_VERIFY_AGE_DAYS = 7;
  const MAX_TOKENS_PER_MONTH = 1e12; // 월 1조 토큰
  const MAX_FX = 1e6;
  const UNIT = 1000000;
  const PACK_STORAGE_KEY = 'llmcalc_pack_interest_v1';
  const PACK_THANKS = '관심 감사해요! 자료팩이 나오면 이 화면에서 알려 드릴게요.';
  const PROVIDER_LABEL = { openai: 'OpenAI', anthropic: 'Anthropic', google: 'Google' };

  const PRESETS = {
    light: { label: '가벼운 개인', input: '3', output: '0.5' },
    coding: { label: '매일 코딩', input: '30', output: '5' },
    agent: { label: '헤비 에이전트', input: '150', output: '20' },
  };

  // 쉬운 모드(대화량으로 계산) 가정치 — 대화 길이 3종
  const CHAT_LENGTHS = {
    short: { label: '짧은 채팅', questionTokens: 300, answerTokens: 400, desc: '질문 ~300 토큰 · 답변 ~400 토큰' },
    long: { label: '긴 글·요약', questionTokens: 1500, answerTokens: 800, desc: '질문 ~1,500 토큰 · 답변 ~800 토큰' },
    coding: { label: '코딩·문서 작업', questionTokens: 4000, answerTokens: 1500, desc: '질문 ~4,000 토큰 · 답변 ~1,500 토큰' },
  };
  const EASY_LIMITS = { questionsMin: 0, questionsMax: 200, daysMin: 1, daysMax: 31 };
  const SW_CACHE_HINT = 'llm-calc-v2-18';

  // 환율(USD→KRW) 자동 갱신. .app 도메인은 CORS 헤더 없는 301 이므로 .dev 주소를 직접 쓴다.
  const FX_URL = 'https://api.frankfurter.dev/v1/latest?from=USD&to=KRW';
  const FX_TIMEOUT_MS = 4500;
  const FX_STORAGE_KEY = 'llmcalc.fx';
  const FX_DEFAULT = 1400;

  const MS_DAY = 86400000;

  // ---------------------------------------------------------------------------
  // Analytics (GA4 훅)
  // ---------------------------------------------------------------------------
  const eventLog = [];
  let analyticsReady = false;

  function initAnalytics() {
    if (analyticsReady) return;
    analyticsReady = true;
    window.dataLayer = window.dataLayer || [];
    if (typeof window.gtag !== 'function') {
      window.gtag = function gtag() { window.dataLayer.push(arguments); };
    }
    if (GA4_ID) {
      const s = document.createElement('script');
      s.async = true;
      s.src = 'https://www.googletagmanager.com/gtag/js?id=' + encodeURIComponent(GA4_ID);
      document.head.appendChild(s);
      window.gtag('js', new Date());
      window.gtag('config', GA4_ID);
    }
  }

  function track(name, params) {
    const ev = { name, params: Object.assign({}, params || {}) };
    eventLog.push(ev);
    if (typeof window.gtag === 'function') {
      try { window.gtag('event', name, ev.params); } catch (_) { /* noop */ }
    }
    if (window.console && console.debug) console.debug('[llm-calc:event]', name, ev.params);
  }

  // ---------------------------------------------------------------------------
  // Date helpers (Asia/Seoul 기준 '오늘')
  // ---------------------------------------------------------------------------
  function todaySeoul() {
    if (window.__LLM_CALC_TODAY__) return String(window.__LLM_CALC_TODAY__);
    try {
      const p = new URLSearchParams(window.location.search).get('today');
      if (p && parseISODate(p) !== null) return p;
    } catch (_) { /* noop */ }
    try {
      return new Intl.DateTimeFormat('en-CA', {
        timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit',
      }).format(new Date());
    } catch (_) {
      const d = new Date();
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    }
  }

  function parseISODate(s) {
    if (typeof s !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(s)) return null;
    const [y, m, d] = s.split('-').map(Number);
    const t = Date.UTC(y, m - 1, d);
    const dt = new Date(t);
    if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== m - 1 || dt.getUTCDate() !== d) return null;
    return t;
  }

  function daysBetween(fromISO, toISO) {
    const a = parseISODate(fromISO);
    const b = parseISODate(toISO);
    if (a === null || b === null) return null;
    return Math.round((b - a) / MS_DAY);
  }

  // ---------------------------------------------------------------------------
  // Input parsing & validation
  // ---------------------------------------------------------------------------
  function parseTokenField(raw, unit) {
    const s0 = raw == null ? '' : String(raw).trim();
    if (s0 === '') return { ok: false, message: '값을 입력해 주세요. (0도 괜찮아요)' };
    let s = s0.replace(/[,\s]/g, '');
    if (s[0] === '-') return { ok: false, message: '0 이상의 값만 넣을 수 있어요. (음수 불가)' };
    if (s[0] === '+') s = s.slice(1);
    if (s[0] === '.') s = '0' + s;
    if (s.endsWith('.')) s = s.slice(0, -1);
    if (!/^[0-9]+(\.[0-9]+)?$/.test(s)) {
      return { ok: false, message: 'NaN·무한대·문자는 넣을 수 없어요. 숫자만 입력해 주세요.' };
    }
    let [intPart, fracPart = ''] = s.split('.');
    intPart = intPart.replace(/^0+(?=\d)/, '');

    if (unit !== 'M') {
      // 개 단위: 1토큰 단위 정수만 (소수 표기는 0이라도 차단)
      if (fracPart.length > 0) {
        return { ok: false, message: '개 단위에서는 소수 토큰을 넣을 수 없어요. 정수로 입력하거나 M(백만) 단위를 써 주세요.' };
      }
      if (intPart.length > 13) {
        return { ok: false, message: '토큰이 너무 커요. 월 1조(1,000,000,000,000) 토큰 이하로 넣어 주세요.' };
      }
      const n = Number(intPart);
      if (!Number.isSafeInteger(n) || n > MAX_TOKENS_PER_MONTH) {
        return { ok: false, message: '토큰이 너무 커요. 월 1조(1,000,000,000,000) 토큰 이하로 넣어 주세요.' };
      }
      return { ok: true, tokens: n };
    }

    // M (백만) 단위: 소수점 6자리까지 = 1토큰 단위. 문자열 기반으로 정확히 변환한다.
    if (fracPart.length > 6) {
      if (/^0*$/.test(fracPart.slice(6))) fracPart = fracPart.slice(0, 6);
      else return { ok: false, message: 'M 단위는 소수점 6자리(1토큰)까지 입력할 수 있어요.' };
    }
    if (intPart.length > 7) {
      return { ok: false, message: '토큰이 너무 커요. 월 1조(1,000,000,000,000) 토큰 이하로 넣어 주세요.' };
    }
    const whole = Number(intPart) * UNIT;
    const frac = fracPart ? Number(fracPart.padEnd(6, '0')) : 0;
    const tokens = whole + frac;
    if (!Number.isSafeInteger(tokens) || tokens > MAX_TOKENS_PER_MONTH) {
      return { ok: false, message: '토큰이 너무 커요. 월 1조(1,000,000,000,000) 토큰 이하로 넣어 주세요.' };
    }
    return { ok: true, tokens };
  }

  function parseFx(raw) {
    const s = raw == null ? '' : String(raw).trim().replace(/[,\s]/g, '');
    if (s === '') return { ok: false, message: '환율을 입력해 주세요.' };
    if (s[0] === '-') return { ok: false, message: '환율은 0보다 커야 해요. (음수 불가)' };
    if (!/^[0-9]+(\.[0-9]+)?$/.test(s.replace(/^\+/, ''))) {
      return { ok: false, message: '환율은 숫자로만 입력해 주세요.' };
    }
    const v = Number(s);
    if (!Number.isFinite(v)) return { ok: false, message: '환율은 유한한 숫자여야 해요.' };
    if (!(v > 0)) return { ok: false, message: '환율은 0보다 커야 해요.' };
    if (v > MAX_FX) return { ok: false, message: '환율이 너무 커요. 원/달러 환율을 확인해 주세요.' };
    return { ok: true, value: v };
  }

  // ---------------------------------------------------------------------------
  // 환율: 저장 캐시 → 네트워크. 사용자가 직접 고친 값은 덮어쓰지 않는다.
  // ---------------------------------------------------------------------------
  function isValidFx(rate, date) {
    return typeof rate === 'number' && Number.isFinite(rate) && rate > 0 && rate <= MAX_FX
      && typeof date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(date);
  }

  function readFxCache() {
    try {
      const c = JSON.parse(window.localStorage.getItem(FX_STORAGE_KEY));
      return c && isValidFx(c.rate, c.date) ? c : null;
    } catch (_) { return null; }
  }

  function writeFxCache(rate, date) {
    try {
      window.localStorage.setItem(FX_STORAGE_KEY, JSON.stringify({ rate, date, fetchedAt: new Date().toISOString() }));
    } catch (_) { /* 저장 불가 환경 */ }
  }

  function formatFxRate(rate) {
    return Math.round(rate).toLocaleString('en-US');
  }

  function renderFxNote() {
    const f = state.fx;
    let text = '';
    if (f.source === 'manual') {
      const pf = parseFx(els.fxRate.value);
      if (pf.ok) text = `직접 입력 ${formatFxRate(pf.value)}원/USD`;
    } else if (f.source === 'live') {
      text = `환율 ${formatFxRate(f.rate)}원/USD · ${f.date} 기준`;
    } else if (f.source === 'cache') {
      text = `저장 환율 ${formatFxRate(f.rate)}원/USD · ${f.date} 기준`;
    } else {
      text = `기본 환율 ${formatFxRate(FX_DEFAULT)}원/USD`;
    }
    els.fxNote.textContent = text;
    els.fxNote.hidden = text === '';
  }

  function applyAutoFx(source, rate, date) {
    if (state.fx.source === 'manual') return;
    state.fx = { source, rate, date };
    els.fxRate.value = String(rate);
    renderFxNote();
    // 가격 로드 전이면 loadPrices 쪽 update() 가 새 값을 읽는다
    if (state.data || state.loadFailed) update();
  }

  function markFxManual() {
    state.fx = { source: 'manual', rate: null, date: null };
    renderFxNote();
  }

  async function loadFxRate() {
    const cached = readFxCache();
    if (cached) applyAutoFx('cache', cached.rate, cached.date);
    else renderFxNote();

    const ctrl = new AbortController();
    const timer = window.setTimeout(() => ctrl.abort(), FX_TIMEOUT_MS);
    try {
      const res = await fetch(FX_URL, { signal: ctrl.signal, cache: 'no-store', credentials: 'omit' });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const body = await res.json();
      const rate = body && body.rates ? body.rates.KRW : null;
      const date = body ? body.date : null;
      if (!isValidFx(rate, date)) throw new Error('invalid response');
      writeFxCache(rate, date);
      applyAutoFx('live', rate, date);
    } catch (_) {
      // 실패: 저장 캐시(이미 적용됨) 또는 기본값을 그대로 둔다
    } finally {
      window.clearTimeout(timer);
    }
  }

  // 쉬운 모드(대화량으로 계산) 입력 검증 · 환산
  // 받침 유무로 조사 고르기 (예: '횟수' → 를/는, '기간' → 을/은)
  function josa(word, withBatchim, withoutBatchim) {
    const ch = String(word).charCodeAt(String(word).length - 1);
    const hasBatchim = ch >= 0xac00 && ch <= 0xd7a3 && (ch - 0xac00) % 28 !== 0;
    return word + (hasBatchim ? withBatchim : withoutBatchim);
  }
  function parseEasyCount(raw, min, max, label) {
    const s0 = raw == null ? '' : String(raw).trim();
    if (s0 === '') return { ok: false, message: `${josa(label, '을', '를')} 입력해 주세요.` };
    if (!/^-?[0-9]+$/.test(s0)) return { ok: false, message: `${josa(label, '은', '는')} ${min}~${max} 사이 정수로 입력해 주세요.` };
    const n = Number(s0);
    if (!Number.isSafeInteger(n) || n < min || n > max) {
      return { ok: false, message: `${josa(label, '은', '는')} ${min}~${max} 사이 정수로 입력해 주세요.` };
    }
    return { ok: true, value: n };
  }

  function parseEasyValues(qRaw, dRaw, lenId) {
    const q = parseEasyCount(qRaw, EASY_LIMITS.questionsMin, EASY_LIMITS.questionsMax, '하루 질문 횟수');
    const d = parseEasyCount(dRaw, EASY_LIMITS.daysMin, EASY_LIMITS.daysMax, '한 달 사용 일수');
    const lengthId = CHAT_LENGTHS[lenId] ? lenId : 'short';
    const length = CHAT_LENGTHS[lengthId];
    const ok = q.ok && d.ok;
    const exchanges = ok ? q.value * d.value : null;
    const inTokens = ok ? exchanges * length.questionTokens : null;
    const outTokens = ok ? exchanges * length.answerTokens : null;
    return {
      ok, q, d, lengthId, length,
      questions: q.ok ? q.value : null, days: d.ok ? d.value : null,
      exchanges, inTokens, outTokens,
    };
  }

  function tokensToMillionString(tokens) {
    const n = Number(tokens) / UNIT;
    if (!Number.isFinite(n)) return '';
    return n.toFixed(6).replace(/\.?0+$/, '') || '0';
  }

  // ---------------------------------------------------------------------------
  // Price data validation
  // ---------------------------------------------------------------------------
  function isPriceNumber(v) {
    return typeof v === 'number' && Number.isFinite(v) && v >= 0;
  }
  function isNullablePrice(v) {
    return v === null || v === undefined || isPriceNumber(v);
  }
  function isValidSourceUrl(u) {
    if (typeof u !== 'string' || !u.trim()) return false;
    try {
      const url = new URL(u.trim());
      return url.protocol === 'https:' || url.protocol === 'http:';
    } catch (_) {
      return false;
    }
  }

  function recordKey(raw, kind) {
    const r = raw && typeof raw === 'object' ? raw : {};
    const provider = String(r.provider == null ? '' : r.provider).trim();
    if (kind === 'api') {
      return [provider, String(r.modelId == null ? '' : r.modelId).trim(), String(r.tier == null ? '' : r.tier).trim()].join('|');
    }
    return [provider, String(r.planId == null ? '' : r.planId).trim()].join('|');
  }

  function evaluateRecords(list, kind, today) {
    const rows = Array.isArray(list) ? list : [];
    const counts = new Map();
    rows.forEach((raw) => {
      const k = recordKey(raw, kind);
      counts.set(k, (counts.get(k) || 0) + 1);
    });

    return rows.map((raw0) => {
      const raw = raw0 && typeof raw0 === 'object' ? raw0 : {};
      const key = recordKey(raw, kind);
      const reasons = [];

      const provider = String(raw.provider == null ? '' : raw.provider).trim();
      if (!provider) reasons.push('제공사 누락');
      if (kind === 'api') {
        if (!String(raw.modelId == null ? '' : raw.modelId).trim()) reasons.push('모델 ID 누락');
        if (!String(raw.tier == null ? '' : raw.tier).trim()) reasons.push('tier 누락');
      } else if (!String(raw.planId == null ? '' : raw.planId).trim()) {
        reasons.push('플랜 ID 누락');
      }
      if (counts.get(key) > 1) reasons.push('ID 중복');

      const status = String(raw.status == null ? '' : raw.status).trim().toLowerCase();
      if (status === 'retired') reasons.push('단종');
      else if (status === 'unverified') reasons.push('미검증');
      else if (status !== 'verified') reasons.push('상태 미확인');

      if (parseISODate(raw.verifiedAt) === null) {
        reasons.push('검증일 누락·형식 오류');
      } else {
        const age = daysBetween(raw.verifiedAt, today);
        if (age === null) reasons.push('검증일 확인 불가');
        else if (age < 0) reasons.push('검증일이 미래 날짜');
        else if (age > MAX_VERIFY_AGE_DAYS) reasons.push(`검증일 ${age}일 경과(7일 초과)`);
      }

      if (!isValidSourceUrl(raw.sourceUrl)) reasons.push('출처 누락');

      const currency = String(raw.currency == null ? '' : raw.currency).trim().toUpperCase();
      if (currency !== 'USD' && currency !== 'KRW') reasons.push('통화 미확인');

      let unitTokens = null;
      let datePricing = null;
      if (kind === 'api') {
        if (typeof raw.unitTokens === 'number' && Number.isFinite(raw.unitTokens) && raw.unitTokens > 0) {
          unitTokens = raw.unitTokens;
        } else {
          reasons.push('과금 단위(unitTokens) 오류');
        }
        if (!isPriceNumber(raw.input)) reasons.push('입력 단가 누락·오류');
        if (!isPriceNumber(raw.output)) reasons.push('출력 단가 누락·오류');
        if (!isNullablePrice(raw.cacheRead)) reasons.push('캐시 읽기 단가 오류');
        if (!isNullablePrice(raw.cacheWrite)) reasons.push('캐시 쓰기 단가 오류');

        // 기준일별 단가(datePricing): 예) Gemini 3.8 Flash 2026-12-31까지 특가 ↔ 2027-01-01부터 정상가
        if (raw.datePricing !== undefined) {
          if (!Array.isArray(raw.datePricing) || raw.datePricing.length < 2) {
            reasons.push('기준일 단가(datePricing) 오류');
          } else {
            let dpBad = false;
            const dpList = [];
            for (const opt of raw.datePricing) {
              const o = opt && typeof opt === 'object' ? opt : {};
              const oid = String(o.id == null ? '' : o.id).trim();
              const olabel = String(o.label == null ? '' : o.label).trim();
              const datesOk = (o.until === undefined || parseISODate(o.until) !== null)
                && (o.from === undefined || parseISODate(o.from) !== null);
              if (!oid || !olabel || !datesOk || !isPriceNumber(o.input) || !isPriceNumber(o.output)
                  || !isNullablePrice(o.cacheRead) || !isNullablePrice(o.cacheWrite)) {
                dpBad = true;
                break;
              }
              dpList.push({
                id: oid, label: olabel,
                from: typeof o.from === 'string' ? o.from : null,
                until: typeof o.until === 'string' ? o.until : null,
                input: o.input, output: o.output,
                cacheRead: o.cacheRead === undefined ? null : o.cacheRead,
                cacheWrite: o.cacheWrite === undefined ? null : o.cacheWrite,
              });
            }
            if (dpBad) reasons.push('기준일 단가(datePricing) 오류');
            else datePricing = dpList;
          }
        }
      } else if (!isPriceNumber(raw.monthlyPrice)) {
        reasons.push('월 구독료 누락·오류');
      }

      const valid = reasons.length === 0;
      const entry = {
        key,
        kind,
        raw,
        provider,
        displayName: String(raw.displayName || raw.modelId || raw.planId || '이름 없는 항목'),
        tier: String(raw.tier == null ? '' : raw.tier),
        modelId: String(raw.modelId == null ? '' : raw.modelId),
        planId: String(raw.planId == null ? '' : raw.planId),
        currency,
        verifiedAt: typeof raw.verifiedAt === 'string' ? raw.verifiedAt : null,
        sourceUrl: typeof raw.sourceUrl === 'string' ? raw.sourceUrl.trim() : null,
        status,
        note: typeof raw.note === 'string' ? raw.note.trim() : '',
        valid,
        reasons,
        badge: valid ? '검증 완료' : '재확인 필요',
        isRetired: status === 'retired',
      };
      if (kind === 'api') {
        entry.unitTokens = unitTokens;
        entry.input = typeof raw.input === 'number' ? raw.input : null;
        entry.output = typeof raw.output === 'number' ? raw.output : null;
        entry.cacheRead = raw.cacheRead === undefined ? null : raw.cacheRead;
        entry.cacheWrite = raw.cacheWrite === undefined ? null : raw.cacheWrite;
        entry.datePricing = datePricing;
      } else {
        entry.monthlyPrice = typeof raw.monthlyPrice === 'number' ? raw.monthlyPrice : null;
      }
      return entry;
    });
  }

  function buildDataset(raw, today) {
    if (!raw || typeof raw !== 'object' || !Array.isArray(raw.api) || !Array.isArray(raw.subscriptions)) return null;
    return {
      schemaVersion: raw.schemaVersion == null ? null : raw.schemaVersion,
      verifiedDateDefault: typeof raw.verifiedDateDefault === 'string' ? raw.verifiedDateDefault : null,
      notes: typeof raw.notes === 'string' ? raw.notes : '',
      api: evaluateRecords(raw.api, 'api', today),
      subscriptions: evaluateRecords(raw.subscriptions, 'sub', today),
    };
  }

  // ---------------------------------------------------------------------------
  // Calculation (중간 반올림 없음 — 표시할 때만 원 단위로 반올림)
  // ---------------------------------------------------------------------------
  // 기준일 단가(datePricing) 해석 — 기준일 미선택(auto)이면 오늘(state.today) 기준
  function autoBasisId(entry, today) {
    if (!entry || !Array.isArray(entry.datePricing) || !entry.datePricing.length) return null;
    const t = today || state.today;
    for (const opt of entry.datePricing) { if (opt.until && t <= opt.until) return opt.id; }
    for (const opt of entry.datePricing) { if (opt.from && t >= opt.from) return opt.id; }
    return entry.datePricing[0].id;
  }
  function resolveBasisId(entry, basis, today) {
    if (!entry || !Array.isArray(entry.datePricing) || !entry.datePricing.length) return null;
    const auto = autoBasisId(entry, today);
    const wanted = (basis && basis !== 'auto') ? basis : auto;
    return entry.datePricing.some((o) => o.id === wanted) ? wanted : (auto || entry.datePricing[0].id);
  }
  function ratesFor(entry, basis, today) {
    if (!entry) return null;
    const id = resolveBasisId(entry, basis, today);
    if (id) {
      const opt = entry.datePricing.find((o) => o.id === id);
      return {
        input: opt.input, output: opt.output, cacheRead: opt.cacheRead, cacheWrite: opt.cacheWrite,
        basisId: opt.id, basisLabel: opt.label,
      };
    }
    return {
      input: entry.input, output: entry.output,
      cacheRead: entry.cacheRead === undefined ? null : entry.cacheRead,
      cacheWrite: entry.cacheWrite === undefined ? null : entry.cacheWrite,
      basisId: null, basisLabel: null,
    };
  }

  function apiCost(entry, inTok, outTok, fx, basis) {
    const rt = ratesFor(entry, basis);
    const unit = entry.unitTokens && entry.unitTokens > 0 ? entry.unitTokens : UNIT;
    const native = (inTok * rt.input + outTok * rt.output) / unit;
    if (entry.currency === 'KRW') return { native, usd: native / fx, krw: native };
    return { native, usd: native, krw: native * fx };
  }

  function subCost(plan, fx) {
    const p = plan.monthlyPrice;
    if (plan.currency === 'KRW') return { native: p, usd: p / fx, krw: p };
    return { native: p, usd: p, krw: p * fx };
  }

  function breakEven(inTok, outTok, entry, subUsd, fx, basis) {
    const total = inTok + outTok;
    if (!(total > 0)) {
      return {
        status: 'undetermined', tokens: null, inTokens: null, outTokens: null,
        reason: '입력·출력 토큰이 모두 0이라 입력/출력 비율을 정할 수 없어요. (손익분기 미정)',
      };
    }
    const rt = ratesFor(entry, basis);
    const unit = entry.unitTokens && entry.unitTokens > 0 ? entry.unitTokens : UNIT;
    const inShare = inTok / total;
    const outShare = outTok / total;
    const perUnitNative = inShare * rt.input + outShare * rt.output;
    if (!(perUnitNative > 0)) {
      return {
        status: 'no_price', tokens: null, inTokens: null, outTokens: null, inShare, outShare,
        reason: '선택한 모델의 단가가 0이라 구독과의 손익분기가 없어요. (항상 API가 무료)',
      };
    }
    const perUnitUsd = entry.currency === 'KRW' ? perUnitNative / fx : perUnitNative;
    const tokens = (subUsd * unit) / perUnitUsd;
    if (!Number.isFinite(tokens) || tokens <= 0) {
      return { status: 'unavailable', tokens: null, inTokens: null, outTokens: null, reason: '손익분기를 계산할 수 없어요.' };
    }
    return {
      status: 'ok', tokens, inShare, outShare,
      inTokens: tokens * inShare, outTokens: tokens * outShare, reason: '',
    };
  }

  // ---------------------------------------------------------------------------
  // Formatting
  // ---------------------------------------------------------------------------
  function formatKRW(v) {
    const n = Number(v);
    if (!Number.isFinite(n)) return '—';
    const r = Math.round(n);
    const sign = r < 0 ? '-' : '';
    return sign + Math.abs(r).toLocaleString('ko-KR') + '원';
  }
  function formatSignedKRW(v) {
    const r = Math.round(Number(v));
    if (!Number.isFinite(r)) return '—';
    if (r === 0) return '0원';
    return (r > 0 ? '+' : '-') + Math.abs(r).toLocaleString('ko-KR') + '원';
  }
  function formatUSD(v) {
    const n = Number(v);
    if (!Number.isFinite(n)) return '—';
    const abs = Math.abs(n);
    let digits = 2;
    if (abs > 0 && abs < 0.01) digits = 6;
    else if (abs > 0 && abs < 1) digits = 4;
    const s = abs.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
    const r = Number(Math.abs(n).toFixed(digits));
    return (n < 0 && r !== 0 ? '-' : '') + '$' + s;
  }
  function formatSignedUSD(v) {
    const n = Number(v);
    if (!Number.isFinite(n)) return '—';
    const abs = formatUSD(Math.abs(n));
    const rounded = Number(n.toFixed(abs.includes('.') ? 2 : 0));
    if (rounded === 0) return '$0.00';
    return (n > 0 ? '+' : '-') + abs;
  }
  function formatUnitPrice(v, currency) {
    if (v === null || v === undefined) return '미확인';
    if (typeof v !== 'number' || !Number.isFinite(v)) return '오류';
    const cur = currency === 'KRW' ? '₩' : '$';
    return cur + v.toLocaleString('en-US', { maximumFractionDigits: 4 });
  }
  function formatTokens(n) {
    if (n === null || n === undefined || !Number.isFinite(Number(n))) return '—';
    return Math.round(Number(n)).toLocaleString('ko-KR');
  }
  function escapeHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  // ---------------------------------------------------------------------------
  // State
  // ---------------------------------------------------------------------------
  const state = {
    fx: { source: 'default', rate: null, date: null },
    today: todaySeoul(),
    rawData: null,
    data: null,
    loadFailed: false,
    loadError: '',
    units: { input: 'M', output: 'M' },
    modelKey: '',
    planKey: '',
    preset: null,
    mode: 'easy',            // 'easy' = 💬 대화량으로 계산(기본) / 'tokens' = 🔢 토큰 직접 입력
    easy: { questions: '20', days: '25', length: 'short' },
    priceBasis: 'auto',      // 'auto' = 오늘 기준 · 또는 datePricing id(예: 'promo'/'regular')
    swRegistered: false,
    swError: null,
    lastResult: null,
    lastCalcSig: '',
  };

  let els = null;

  function $(id) { return document.getElementById(id); }

  function findApi(key) {
    if (!state.data) return null;
    return state.data.api.find((e) => e.key === key) || null;
  }
  function findSub(key) {
    if (!state.data) return null;
    return state.data.subscriptions.find((e) => e.key === key) || null;
  }

  // ---------------------------------------------------------------------------
  // Core result computation
  // ---------------------------------------------------------------------------
  function computeResult(opts) {
    const o = opts || {};
    const mode = o.mode !== undefined ? o.mode : state.mode;
    const inRaw = o.inRaw !== undefined ? o.inRaw : (els ? els.inputTokens.value : '');
    const outRaw = o.outRaw !== undefined ? o.outRaw : (els ? els.outputTokens.value : '');
    const fxRaw = o.fxRaw !== undefined ? o.fxRaw : (els ? els.fxRate.value : '');
    const inUnit = o.inUnit || state.units.input;
    const outUnit = o.outUnit || state.units.output;

    const inputErrors = {};
    let inTokens = null;
    let outTokens = null;
    let easyInfo = null;

    if (mode === 'easy') {
      const qRaw = o.easyQuestions !== undefined ? o.easyQuestions : (els ? els.dailyQuestions.value : state.easy.questions);
      const dRaw = o.easyDays !== undefined ? o.easyDays : (els ? els.daysPerMonth.value : state.easy.days);
      const lenId = o.easyLength !== undefined ? o.easyLength : state.easy.length;
      const ez = parseEasyValues(qRaw, dRaw, lenId);
      easyInfo = ez;
      if (!ez.q.ok) inputErrors.easyQuestions = ez.q.message;
      if (!ez.d.ok) inputErrors.easyDays = ez.d.message;
      if (ez.ok) { inTokens = ez.inTokens; outTokens = ez.outTokens; }
    } else {
      const pi = parseTokenField(inRaw, inUnit);
      const po = parseTokenField(outRaw, outUnit);
      if (!pi.ok) inputErrors.input = pi.message;
      if (!po.ok) inputErrors.output = po.message;
      if (pi.ok) inTokens = pi.tokens;
      if (po.ok) outTokens = po.tokens;
    }
    const pf = parseFx(fxRaw);
    if (!pf.ok) inputErrors.fx = pf.message;
    const validInputs = Object.keys(inputErrors).length === 0;

    const modelKey = o.modelKey !== undefined ? o.modelKey : state.modelKey;
    const planKey = o.planKey !== undefined ? o.planKey : state.planKey;
    const model = findApi(modelKey);
    const plan = findSub(planKey);
    const mRates = model ? ratesFor(model, state.priceBasis, state.today) : null;

    const summarize = (e) => (e ? {
      key: e.key, displayName: e.displayName, provider: e.provider,
      valid: e.valid, reasons: e.reasons.slice(), badge: e.badge,
      note: e.note, sourceUrl: e.sourceUrl, verifiedAt: e.verifiedAt, currency: e.currency,
      input: e.input, output: e.output, monthlyPrice: e.monthlyPrice, tier: e.tier,
      datePricing: e.datePricing || null,
      appliedRates: (e === model && mRates) ? {
        input: mRates.input, output: mRates.output,
        basisId: mRates.basisId, basisLabel: mRates.basisLabel,
      } : null,
    } : null);

    const out = {
      mode,
      validInputs,
      inputErrors,
      inTokens,
      outTokens,
      fx: pf.ok ? pf.value : null,
      model: summarize(model),
      plan: summarize(plan),
      easy: easyInfo ? {
        ok: easyInfo.ok,
        questions: easyInfo.questions, days: easyInfo.days,
        lengthId: easyInfo.lengthId, lengthLabel: easyInfo.length.label,
        exchanges: easyInfo.exchanges, inTokens: easyInfo.inTokens, outTokens: easyInfo.outTokens,
      } : null,
      datasetFailed: state.loadFailed,
      api: null,
      sub: null,
      diff: null,
      breakEven: null,
      confirmed: false,
      reasons: [],
      verdict: '',
    };

    if (!validInputs) {
      out.verdict = '입력값을 확인해 주세요.';
      return out;
    }
    if (!model || !plan) {
      out.reasons.push(state.loadFailed ? '가격 파일을 불러오지 못했습니다(재확인 필요)' : '모델 또는 구독 플랜을 선택해 주세요');
      out.verdict = `확정 비교에서 제외 — ${out.reasons[0]}`;
      out.breakEven = { status: 'excluded', tokens: null, reason: '재확인 필요 가격은 손익분기 계산에서 제외했어요.' };
      return out;
    }

    out.api = apiCost(model, inTokens, outTokens, pf.value, state.priceBasis);
    out.sub = subCost(plan, pf.value);
    out.diff = { usd: out.sub.usd - out.api.usd, krw: out.sub.krw - out.api.krw };

    if (!model.valid) out.reasons.push(`모델 ‘${model.displayName}’: ${model.reasons.join(', ')}`);
    if (!plan.valid) out.reasons.push(`구독 플랜 ‘${plan.displayName}’: ${plan.reasons.join(', ')}`);
    out.confirmed = out.reasons.length === 0;

    if (!out.confirmed) {
      out.verdict = `재확인 필요 가격이 포함되어 확정 비교에서 제외했어요. (${out.reasons.join(' / ')})`;
      out.breakEven = { status: 'excluded', tokens: null, reason: '재확인 필요 가격이 포함되어 손익분기 계산에서 제외했어요.' };
      return out;
    }

    const diffKrwRounded = Math.round(out.diff.krw);
    if (diffKrwRounded === 0) {
      out.verdict = '이 사용량 가정에서는 API와 구독 비용이 거의 같아요.';
    } else if (diffKrwRounded > 0) {
      out.verdict = `이 사용량 가정에서는 API가 월 ${formatKRW(out.diff.krw)} 저렴해요.`;
    } else {
      out.verdict = `이 사용량 가정에서는 구독이 월 ${formatKRW(-out.diff.krw)} 저렴해요.`;
    }
    out.breakEven = breakEven(inTokens, outTokens, model, out.sub.usd, pf.value, state.priceBasis);
    return out;
  }

  // ---------------------------------------------------------------------------
  // DOM rendering
  // ---------------------------------------------------------------------------
  function providerLabel(p) { return PROVIDER_LABEL[p] || p || '기타'; }

  // 내부 tier 코드는 화면에 그대로 보여 주지 않고 사람이 읽는 말로 바꾼다.
  const TIER_LABEL = {
    'standard-short-272k': '표준 · 요청당 272,000토큰 이하',
    'standard-global': '표준',
    'standard-global-100k': '표준 · 요청당 100,000토큰 이하',
    'standard-paid': '표준(유료)',
    'standard-paid-promo': '표준(유료) · 한시 특가',
  };
  function tierLabel(t) { return TIER_LABEL[t] || '표준'; }

  function optionLabelForApi(e) {
    const inTxt = formatUnitPrice(e.input, e.currency);
    const outTxt = formatUnitPrice(e.output, e.currency);
    const flag = e.valid ? '' : ' · ⚠ 재확인 필요';
    return `${e.displayName} — 입 ${inTxt} / 출 ${outTxt} / 1M · ${providerLabel(e.provider)}${flag}`;
  }
  function optionLabelForPlan(e) {
    const price = e.monthlyPrice === null ? '미확인' : formatUnitPrice(e.monthlyPrice, e.currency);
    const flag = e.valid ? '' : ' · ⚠ 재확인 필요';
    return `${e.displayName} — ${price}/월 · ${providerLabel(e.provider)}${flag}`;
  }

  function makeOption(value, label) {
    const opt = document.createElement('option');
    opt.value = value;
    opt.textContent = label;
    return opt;
  }

  function populateSelects() {
    const api = state.data ? state.data.api : [];
    const subs = state.data ? state.data.subscriptions : [];

    // models
    els.modelSelect.innerHTML = '';
    if (!api.length) {
      els.modelSelect.appendChild(makeOption('', state.loadFailed ? '가격 데이터 없음 · 재확인 필요' : '모델 없음'));
    } else {
      const groups = new Map();
      const seen = new Set();
      api.forEach((e) => {
        if (seen.has(e.key)) return;
        seen.add(e.key);
        if (!groups.has(e.provider)) groups.set(e.provider, []);
        groups.get(e.provider).push(e);
      });
      groups.forEach((entries, provider) => {
        const og = document.createElement('optgroup');
        og.label = providerLabel(provider);
        entries.forEach((e) => og.appendChild(makeOption(e.key, optionLabelForApi(e))));
        els.modelSelect.appendChild(og);
      });
    }

    // plans
    els.planSelect.innerHTML = '';
    if (!subs.length) {
      els.planSelect.appendChild(makeOption('', state.loadFailed ? '가격 데이터 없음 · 재확인 필요' : '구독 플랜 없음'));
    } else {
      const groups = new Map();
      const seen = new Set();
      subs.forEach((e) => {
        if (seen.has(e.key)) return;
        seen.add(e.key);
        if (!groups.has(e.provider)) groups.set(e.provider, []);
        groups.get(e.provider).push(e);
      });
      groups.forEach((entries, provider) => {
        const og = document.createElement('optgroup');
        og.label = providerLabel(provider);
        entries.forEach((e) => og.appendChild(makeOption(e.key, optionLabelForPlan(e))));
        els.planSelect.appendChild(og);
      });
    }

    // keep current selection when still present, else pick defaults
    const modelKeys = Array.from(els.modelSelect.options).map((o) => o.value);
    const planKeys = Array.from(els.planSelect.options).map((o) => o.value);
    if (!modelKeys.includes(state.modelKey)) state.modelKey = pickDefaultModel();
    if (!planKeys.includes(state.planKey)) state.planKey = pickDefaultPlan();
    els.modelSelect.value = state.modelKey || '';
    els.planSelect.value = state.planKey || '';
  }

  function pickDefaultModel() {
    const api = state.data ? state.data.api : [];
    if (!api.length) return '';
    const preferred = api.find((e) => e.key === 'anthropic|claude-sonnet-5-6|standard-global');
    if (preferred) return preferred.key;
    const firstValid = api.find((e) => e.valid);
    return (firstValid || api[0]).key;
  }
  function pickDefaultPlan() {
    const subs = state.data ? state.data.subscriptions : [];
    if (!subs.length) return '';
    const preferred = subs.find((e) => e.key === 'anthropic|claude-pro');
    if (preferred) return preferred.key;
    const firstValid = subs.find((e) => e.valid);
    return (firstValid || subs[0]).key;
  }

  function renderNotes() {
    const model = findApi(state.modelKey);
    const plan = findSub(state.planKey);

    // model note
    const mn = els.modelNote;
    mn.innerHTML = '';
    if (model) {
      const parts = [];
      if (model.note) {
        parts.push(`<strong>⚠ 가격 메모 · ${escapeHtml(model.displayName)}</strong><span>${escapeHtml(model.note)}</span>`);
      }
      if (!model.valid) {
        parts.push(`<strong>재확인 필요 · 확정 비교 제외</strong><span>사유: ${escapeHtml(model.reasons.join(', '))}</span>`);
      }
      if (parts.length) {
        mn.innerHTML = parts.join('');
        mn.hidden = false;
        mn.classList.toggle('danger', !model.valid && !model.note);
        mn.dataset.kind = 'model-note';
      } else {
        mn.hidden = true;
      }
    } else {
      mn.hidden = true;
    }

    // plan note
    const pn = els.planNote;
    pn.innerHTML = '';
    if (plan) {
      const parts = [];
      if (plan.note) parts.push(`<span>${escapeHtml(plan.note)}</span>`);
      if (!plan.valid) parts.push(`<strong>재확인 필요 · 확정 비교 제외</strong><span>사유: ${escapeHtml(plan.reasons.join(', '))}</span>`);
      if (parts.length) {
        pn.innerHTML = parts.join('');
        pn.hidden = false;
        pn.classList.toggle('danger', !plan.valid && !plan.note);
        pn.dataset.kind = 'plan-note';
      } else {
        pn.hidden = true;
      }
    } else {
      pn.hidden = true;
    }

    renderBasisToggle(model);
  }

  // Gemini 3.8 Flash 등 기준일별 단가(datePricing)가 있는 모델의 기준일 토글
  function renderBasisToggle(model) {
    const box = els && els.geminiBasisToggle;
    if (!box) return;
    const has = model && Array.isArray(model.datePricing) && model.datePricing.length;
    if (!has) {
      box.hidden = true;
      box.innerHTML = '';
      return;
    }
    const activeId = resolveBasisId(model, state.priceBasis, state.today);
    const activeOpt = model.datePricing.find((o) => o.id === activeId) || model.datePricing[0];
    const btns = model.datePricing.map((o) => {
      const active = o.id === activeId;
      return `<button type="button" class="basis-btn${active ? ' active' : ''}" data-basis="${escapeHtml(o.id)}" aria-pressed="${active ? 'true' : 'false'}">${escapeHtml(o.label)}<small>입 ${formatUnitPrice(o.input, model.currency)} / 출 ${formatUnitPrice(o.output, model.currency)} · 1M</small></button>`;
    }).join('');
    box.innerHTML = `<span class="basis-title">기준일 단가</span>
      <div class="basis-btns" role="group" aria-label="기준일 단가 선택">${btns}</div>
      <p class="basis-note" id="geminiBasisNote">선택 기준일 단가의 월 환산 · 적용: <strong>${escapeHtml(activeOpt.label)}</strong></p>`;
    box.hidden = false;
  }

  function sourceCell(e, placement) {
    if (!isValidSourceUrl(e.sourceUrl)) return '<span class="muted">출처 누락</span>';
    return `<a class="source-link" href="${escapeHtml(e.sourceUrl)}" target="_blank" rel="noopener noreferrer" data-source-kind="${e.kind}" data-source-key="${escapeHtml(e.key)}" data-placement="${placement}">공식 가격표 ↗</a>`;
  }

  function statusCell(e) {
    const badge = e.valid
      ? '<span class="badge badge-ok">검증 완료</span>'
      : '<span class="badge badge-warn">재확인 필요</span>';
    const reasons = e.valid ? '' : `<span class="reason-text">${escapeHtml(e.reasons.join(' · '))}</span>`;
    return badge + reasons;
  }

  function usageCell(e, usage) {
    if (!e.valid) return '<span class="muted">제외(재확인 필요)</span>';
    if (!usage) return '<span class="muted">—</span>';
    const c = apiCost(e, usage.inTok, usage.outTok, usage.fx, usage.basis);
    return `<span class="num">${escapeHtml(formatKRW(c.krw))}</span>`;
  }

  function renderTables(usage) {
    const api = state.data ? state.data.api : [];
    const subs = state.data ? state.data.subscriptions : [];
    const basis = usage && usage.basis !== undefined ? usage.basis : state.priceBasis;

    els.priceTableBody.innerHTML = api.map((e) => {
      const noteFlag = e.note ? `<span class="model-note-flag">⚠ 메모: ${escapeHtml(e.note)}</span>` : '';
      const retiredChip = e.isRetired ? ' <span class="badge badge-retired">단종</span>' : '';
      const invalidCls = e.valid ? '' : ' class="is-invalid"';
      const rt = ratesFor(e, basis, state.today);
      const basisFlag = rt && rt.basisId ? `<span class="basis-flag">적용 단가: ${escapeHtml(rt.basisLabel)}</span>` : '';
      return `<tr${invalidCls} data-model-key="${escapeHtml(e.key)}">
        <td class="cell-model" data-label="모델">
          <div class="model-cell">
            <span class="model-name">${escapeHtml(e.displayName)}${retiredChip}</span>
            <span class="model-meta">${escapeHtml(providerLabel(e.provider))} · ${escapeHtml(tierLabel(e.tier))}</span>
            ${basisFlag}
            ${noteFlag}
          </div>
        </td>
        <td class="num" data-label="입력 ($/1M)">${escapeHtml(formatUnitPrice(rt.input, e.currency))}</td>
        <td class="num" data-label="출력 ($/1M)">${escapeHtml(formatUnitPrice(rt.output, e.currency))}</td>
        <td class="num" data-label="캐시 읽기">${rt.cacheRead === null ? '<span class="cache-na">미확인</span>' : escapeHtml(formatUnitPrice(rt.cacheRead, e.currency))}</td>
        <td class="num" data-label="캐시 쓰기">${rt.cacheWrite === null ? '<span class="cache-na">미확인</span>' : escapeHtml(formatUnitPrice(rt.cacheWrite, e.currency))}</td>
        <td class="num" data-label="내 사용량 월 비용">${usageCell(e, usage)}</td>
        <td class="num" data-label="검증일">${escapeHtml(e.verifiedAt || '누락')}</td>
        <td data-label="출처">${sourceCell(e, 'table_api')}</td>
        <td class="cell-status" data-label="상태">${statusCell(e)}</td>
      </tr>`;
    }).join('');

    els.planTableBody.innerHTML = subs.map((e) => {
      const invalidCls = e.valid ? '' : ' class="is-invalid"';
      return `<tr${invalidCls} data-plan-key="${escapeHtml(e.key)}">
        <td class="cell-model" data-label="플랜">
          <div class="model-cell">
            <span class="model-name">${escapeHtml(e.displayName)}</span>
            ${e.note ? `<span class="model-note-flag">${escapeHtml(e.note)}</span>` : ''}
          </div>
        </td>
        <td data-label="제공사">${escapeHtml(providerLabel(e.provider))}</td>
        <td class="num" data-label="월 가격">${escapeHtml(formatUnitPrice(e.monthlyPrice, e.currency))}</td>
        <td class="num" data-label="검증일">${escapeHtml(e.verifiedAt || '누락')}</td>
        <td data-label="출처">${sourceCell(e, 'table_plan')}</td>
        <td class="cell-status" data-label="상태">${statusCell(e)}</td>
      </tr>`;
    }).join('');
  }

  function setFieldError(field, message) {
    const input = field === 'input' ? els.inputTokens : field === 'output' ? els.outputTokens : els.fxRate;
    const box = field === 'input' ? els.inputTokensError : field === 'output' ? els.outputTokensError : els.fxRateError;
    if (message) {
      input.setAttribute('aria-invalid', 'true');
      box.textContent = message;
      box.hidden = false;
    } else {
      input.removeAttribute('aria-invalid');
      box.textContent = '';
      box.hidden = true;
    }
  }

  function renderResult(r) {
    // badges / reasons
    if (!r.confirmed) {
      const rows = r.reasons.map((reason) => `<div class="row"><span class="badge badge-warn">재확인 필요</span><span>${escapeHtml(reason)}</span></div>`);
      els.resultBadges.innerHTML = rows.join('');
      els.resultBadges.hidden = rows.length === 0;
      els.verdict.classList.add('excluded');
    } else {
      els.resultBadges.innerHTML = '';
      els.resultBadges.hidden = true;
      els.verdict.classList.remove('excluded');
    }
    els.verdict.textContent = r.verdict;

    // figures
    els.subPlanName.textContent = r.plan ? r.plan.displayName : '—';
    els.apiCostKrw.textContent = r.api ? formatKRW(r.api.krw) : '—';
    els.apiCostUsd.textContent = r.api ? formatUSD(r.api.usd) : '—';
    els.subCostKrw.textContent = r.sub ? formatKRW(r.sub.krw) : '—';
    els.subCostUsd.textContent = r.sub ? formatUSD(r.sub.usd) : '—';
    els.diffKrw.textContent = r.diff ? formatSignedKRW(r.diff.krw) : '—';
    els.diffUsd.textContent = r.diff ? formatSignedUSD(r.diff.usd) : '—';
    const dr = r.diff ? Math.round(r.diff.krw) : null;
    els.diffLabel.textContent = !r.confirmed
      ? '참고용 숫자 · 확정 비교 제외'
      : (dr === null ? '' : dr === 0 ? '거의 같음' : dr > 0 ? '구독이 더 비쌈 · API가 저렴' : '구독이 더 저렴');
    if (els.figures) els.figures.classList.toggle('is-reference', !r.confirmed);

    // break-even
    const be = r.breakEven || { status: 'unavailable', tokens: null, reason: '' };
    els.breakEvenHint.hidden = true;
    if (be.status === 'ok') {
      const ratioIn = Math.round(be.inShare * 1000) / 10;
      const ratioOut = Math.round(be.outShare * 1000) / 10;
      els.breakEvenValue.textContent = `총 ${formatTokens(be.tokens)} 토큰`;
      els.breakEvenValue.dataset.status = 'ok';
      els.breakEvenDetail.textContent = `입력 ${formatTokens(be.inTokens)} · 출력 ${formatTokens(be.outTokens)} (현재 비율 ${ratioIn}% : ${ratioOut}% 고정)`;
      const curTotal = r.inTokens + r.outTokens;
      let hint = '';
      if (Math.abs(curTotal - be.tokens) < 1) hint = '현재 사용량이 손익분기에 딱 맞아요.';
      else if (curTotal < be.tokens) hint = '현재 사용량은 손익분기보다 적어서 지금은 API가 유리해요.';
      else hint = '현재 사용량은 손익분기를 이미 넘어서 구독이 유리해요.';
      els.breakEvenHint.textContent = hint;
      els.breakEvenHint.hidden = false;
    } else if (be.status === 'undetermined') {
      els.breakEvenValue.textContent = '미정';
      els.breakEvenValue.dataset.status = 'undetermined';
      els.breakEvenDetail.textContent = be.reason;
    } else if (be.status === 'excluded') {
      els.breakEvenValue.textContent = '재확인 필요';
      els.breakEvenValue.dataset.status = 'excluded';
      els.breakEvenDetail.textContent = be.reason;
    } else if (be.status === 'no_price') {
      els.breakEvenValue.textContent = '손익분기 없음';
      els.breakEvenValue.dataset.status = 'no_price';
      els.breakEvenDetail.textContent = be.reason;
    } else {
      els.breakEvenValue.textContent = '계산 불가';
      els.breakEvenValue.dataset.status = 'unavailable';
      els.breakEvenDetail.textContent = be.reason || '';
    }

    // sources with verifiedAt
    const src = [];
    if (r.model) {
      const link = isValidSourceUrl(r.model.sourceUrl)
        ? `<a class="source-link" href="${escapeHtml(r.model.sourceUrl)}" target="_blank" rel="noopener noreferrer" data-source-kind="api" data-source-key="${escapeHtml(r.model.key)}" data-placement="result">${escapeHtml(providerLabel(r.model.provider))} 공식 가격표 ↗</a>`
        : '출처 없음';
      src.push(`모델 단가 출처: ${link} · 검증일 ${escapeHtml(r.model.verifiedAt || '누락')}`);
      if (r.model.appliedRates && r.model.appliedRates.basisId) {
        const ar = r.model.appliedRates;
        src.push(`적용 단가: ${escapeHtml(ar.basisLabel)} (입력 ${escapeHtml(formatUnitPrice(ar.input, r.model.currency))} · 출력 ${escapeHtml(formatUnitPrice(ar.output, r.model.currency))} / 1M) · 선택 기준일 단가의 월 환산`);
      }
    }
    if (r.plan) {
      const link = isValidSourceUrl(r.plan.sourceUrl)
        ? `<a class="source-link" href="${escapeHtml(r.plan.sourceUrl)}" target="_blank" rel="noopener noreferrer" data-source-kind="sub" data-source-key="${escapeHtml(r.plan.key)}" data-placement="result">${escapeHtml(providerLabel(r.plan.provider))} 구독 가격표 ↗</a>`
        : '출처 없음';
      src.push(`구독 가격 출처: ${link} · 검증일 ${escapeHtml(r.plan.verifiedAt || '누락')}`);
    }
    els.resultSources.innerHTML = src.map((s) => `<span>${s}</span>`).join('');
  }

  function renderUsageColumn(r) {
    if (!r || !r.validInputs) {
      renderTables(null);
      return;
    }
    renderTables({ inTok: r.inTokens, outTok: r.outTokens, fx: r.fx, basis: state.priceBasis });
  }

  function showResultError(r) {
    const lines = [];
    if (r.inputErrors.easyQuestions) lines.push(r.inputErrors.easyQuestions);
    if (r.inputErrors.easyDays) lines.push(r.inputErrors.easyDays);
    if (r.inputErrors.input) lines.push(`월 입력 토큰: ${r.inputErrors.input}`);
    if (r.inputErrors.output) lines.push(`월 과금 출력 토큰 (추론 포함 시 합산): ${r.inputErrors.output}`);
    if (r.inputErrors.fx) lines.push(`환율: ${r.inputErrors.fx}`);
    els.resultError.innerHTML = `<strong>계산을 막았어요. 입력값을 확인해 주세요.</strong><ul>${lines.map((l) => `<li>${escapeHtml(l)}</li>`).join('')}</ul>`;
    els.resultError.hidden = false;
    els.resultBody.hidden = true;
  }

  function hideResultError() {
    els.resultError.hidden = true;
    els.resultBody.hidden = false;
  }

  function update() {
    const r = computeResult({
      inRaw: els.inputTokens.value,
      outRaw: els.outputTokens.value,
      fxRaw: els.fxRate.value,
      mode: state.mode,
      easyQuestions: els.dailyQuestions.value,
      easyDays: els.daysPerMonth.value,
      easyLength: state.easy.length,
    });
    state.lastResult = r;

    updateEasyPreview(parseEasyValues(els.dailyQuestions.value, els.daysPerMonth.value, state.easy.length));

    if (state.mode === 'easy') {
      setFieldError('input', '');
      setFieldError('output', '');
    } else {
      setFieldError('input', r.inputErrors.input);
      setFieldError('output', r.inputErrors.output);
    }
    setFieldError('fx', r.inputErrors.fx);

    if (!r.validInputs) {
      showResultError(r);
      renderTables(null);
      return r;
    }

    hideResultError();
    renderResult(r);
    renderTables({ inTok: r.inTokens, outTok: r.outTokens, fx: r.fx, basis: state.priceBasis });

    const sig = [
      state.mode, state.modelKey, state.planKey, r.inTokens, r.outTokens, r.fx, state.priceBasis,
      state.mode === 'easy' ? `${els.dailyQuestions.value}x${els.daysPerMonth.value}x${state.easy.length}` : '',
    ].join('|');
    if (sig !== state.lastCalcSig) {
      state.lastCalcSig = sig;
      track('calc_run', {
        mode: state.mode,
        model: state.modelKey,
        plan: state.planKey,
        input_tokens: r.inTokens,
        output_tokens: r.outTokens,
        fx_rate: r.fx,
        api_usd: r.api ? Number(r.api.usd.toFixed(6)) : null,
        sub_usd: r.sub ? Number(r.sub.usd.toFixed(6)) : null,
        confirmed: r.confirmed,
        price_basis: (r.model && r.model.appliedRates && r.model.appliedRates.basisId) || null,
      });
    }
    return r;
  }

  // ---------------------------------------------------------------------------
  // Units / presets / controls
  // ---------------------------------------------------------------------------
  function setUnit(target, unit, silent) {
    if (unit !== 'M' && unit !== 'count') return;
    if (state.units[target] === unit) return;
    state.units[target] = unit;
    document.querySelectorAll(`.unit-btn[data-target="${target}"]`).forEach((btn) => {
      const active = btn.dataset.unit === unit;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
    const help = target === 'input' ? els.inputTokensHelp : els.outputTokensHelp;
    help.textContent = unit === 'M'
      ? 'M = 백만 토큰 · 소수점 6자리까지'
      : '개 = 1토큰 단위 정수';
    if (!silent) update();
  }

  function clearPresetChips() {
    state.preset = null;
    document.querySelectorAll('.chip.preset').forEach((c) => {
      c.classList.remove('active');
      c.setAttribute('aria-pressed', 'false');
    });
  }

  function applyPreset(name) {
    const p = PRESETS[name];
    if (!p) return;
    setUnit('input', 'M', true);
    setUnit('output', 'M', true);
    els.inputTokens.value = p.input;
    els.outputTokens.value = p.output;
    state.preset = name;
    document.querySelectorAll('.chip.preset').forEach((c) => {
      const active = c.dataset.preset === name;
      c.classList.toggle('active', active);
      c.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
    track('compare_switch', { type: 'preset', value: name, model: state.modelKey, plan: state.planKey });
    update();
  }

  // ---------------------------------------------------------------------------
  // v2: 쉬운 모드(대화량으로 계산) · 탭 전환 · 기준일 토글 · PWA
  // ---------------------------------------------------------------------------
  function setEasyFieldError(which, message) {
    const input = which === 'questions' ? els.dailyQuestions : els.daysPerMonth;
    const box = which === 'questions' ? els.dailyQuestionsError : els.daysPerMonthError;
    if (!input || !box) return;
    if (message) {
      input.setAttribute('aria-invalid', 'true');
      box.textContent = message;
      box.hidden = false;
    } else {
      input.removeAttribute('aria-invalid');
      box.textContent = '';
      box.hidden = true;
    }
  }

  function updateEasyPreview(ez) {
    if (!els || !els.easyPreview) return;
    if (ez.ok) {
      els.easyPreview.textContent = `월 예상 입력 ${formatTokens(ez.inTokens)} 토큰 · 출력 ${formatTokens(ez.outTokens)} 토큰`;
      els.easyPreview.dataset.inTokens = String(ez.inTokens);
      els.easyPreview.dataset.outTokens = String(ez.outTokens);
    } else {
      els.easyPreview.textContent = '월 예상 입력 — 토큰 · 출력 — 토큰';
      els.easyPreview.dataset.inTokens = '';
      els.easyPreview.dataset.outTokens = '';
    }
    setEasyFieldError('questions', ez.q.ok ? '' : ez.q.message);
    setEasyFieldError('days', ez.d.ok ? '' : ez.d.message);
    if (els.toTokenModeBtn) els.toTokenModeBtn.disabled = !ez.ok;
  }

  function applyModeUI() {
    const mode = state.mode;
    if (els.tabEasy) {
      const on = mode === 'easy';
      els.tabEasy.classList.toggle('active', on);
      els.tabEasy.setAttribute('aria-selected', on ? 'true' : 'false');
      els.tabEasy.tabIndex = on ? 0 : -1;
    }
    if (els.tabTokens) {
      const on = mode === 'tokens';
      els.tabTokens.classList.toggle('active', on);
      els.tabTokens.setAttribute('aria-selected', on ? 'true' : 'false');
      els.tabTokens.tabIndex = on ? 0 : -1;
    }
    if (els.panelEasy) els.panelEasy.hidden = mode !== 'easy';
    if (els.panelTokens) els.panelTokens.hidden = mode !== 'tokens';
  }

  function setMode(mode, silent) {
    if (mode !== 'easy' && mode !== 'tokens') return state.lastResult;
    state.mode = mode;
    applyModeUI();
    if (silent) return state.lastResult;
    track('compare_switch', { type: 'mode', value: mode, model: state.modelKey, plan: state.planKey });
    return update();
  }

  function getEasyLengthFromDom() {
    const checked = document.querySelector('input[name="chatLength"]:checked');
    return checked && CHAT_LENGTHS[checked.value] ? checked.value : state.easy.length;
  }

  function syncEasyLengthRadios() {
    document.querySelectorAll('input[name="chatLength"]').forEach((el) => {
      el.checked = el.value === state.easy.length;
    });
  }

  function setEasy(o) {
    const opt = o || {};
    if (opt.questions !== undefined) {
      els.dailyQuestions.value = String(opt.questions);
      els.dailyQuestionsRange.value = String(opt.questions);
      state.easy.questions = String(opt.questions);
    }
    if (opt.days !== undefined) {
      els.daysPerMonth.value = String(opt.days);
      els.daysPerMonthRange.value = String(opt.days);
      state.easy.days = String(opt.days);
    }
    if (opt.length !== undefined && CHAT_LENGTHS[opt.length]) {
      state.easy.length = opt.length;
      syncEasyLengthRadios();
    }
    return update();
  }

  function transferEasyToTokens() {
    const ez = parseEasyValues(els.dailyQuestions.value, els.daysPerMonth.value, state.easy.length);
    if (!ez.ok) { updateEasyPreview(ez); return; }
    setUnit('input', 'M', true);
    setUnit('output', 'M', true);
    els.inputTokens.value = tokensToMillionString(ez.inTokens);
    els.outputTokens.value = tokensToMillionString(ez.outTokens);
    clearPresetChips();
    setMode('tokens');
  }

  function setPriceBasis(id, silent) {
    state.priceBasis = id || 'auto';
    renderNotes();
    if (silent) return state.lastResult;
    track('compare_switch', { type: 'price_basis', value: state.priceBasis, model: state.modelKey, plan: state.planKey });
    return update();
  }

  function registerServiceWorker() {
    if (!('serviceWorker' in navigator) || !window.isSecureContext) return;
    // 새 버전이 제어권을 가져오면 한 번만 새로고침 (첫 방문은 이전 제어자가 없어 제외)
    const hadController = !!navigator.serviceWorker.controller;
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (!hadController) return;
      const key = 'llmcalc.swReload.' + SW_CACHE_HINT;
      try {
        if (window.sessionStorage.getItem(key)) return;
        window.sessionStorage.setItem(key, '1');
      } catch (_) { return; } // 가드를 저장할 수 없으면 새로고침하지 않음
      window.location.reload();
    });
    const run = () => {
      navigator.serviceWorker.register('./sw.js', { scope: './' }).then((reg) => {
        state.swRegistered = true;
        state.swError = null;
        if (reg && reg.scope) state.swScope = reg.scope;
      }).catch((err) => {
        state.swRegistered = false;
        state.swError = String((err && err.message) || err);
        if (window.console && console.warn) console.warn('[llm-calc:sw] registration failed', state.swError);
      });
    };
    if (document.readyState === 'complete') run();
    else window.addEventListener('load', run, { once: true });
  }

  function restorePackInterest() {
    let saved = false;
    try { saved = window.localStorage.getItem(PACK_STORAGE_KEY) !== null; } catch (_) { saved = false; }
    if (saved) {
      els.packBtn.disabled = true;
      els.packBtn.textContent = '관심 표시 완료 ✓';
      els.packThanks.textContent = PACK_THANKS;
      els.packThanks.hidden = false;
    }
  }

  function onPackClick() {
    let already = false;
    try { already = window.localStorage.getItem(PACK_STORAGE_KEY) !== null; } catch (_) { already = false; }
    if (!already) {
      try { window.localStorage.setItem(PACK_STORAGE_KEY, new Date().toISOString()); } catch (_) { /* noop */ }
    }
    els.packThanks.textContent = PACK_THANKS;
    els.packThanks.hidden = false;
    els.packBtn.disabled = true;
    els.packBtn.textContent = '관심 표시 완료 ✓';
    track('pack_interest_click', { source: 'pack_section', first_click: !already });
  }

  // ---------------------------------------------------------------------------
  // Data badge / error state
  // ---------------------------------------------------------------------------
  function updateDataBadge() {
    const badge = els.dataBadge;
    if (!state.data || !state.rawData) {
      badge.textContent = '가격 데이터 없음 · 재확인 필요';
      badge.classList.add('warn');
      els.footerBasis.textContent = '가격 기준: 데이터 없음 (재확인 필요)';
      if (els.apiTableBasis) els.apiTableBasis.textContent = '가격 데이터 없음';
      return;
    }
    let latest = state.rawData.verifiedDateDefault || null;
    const dates = [];
    state.data.api.concat(state.data.subscriptions).forEach((e) => {
      if (e.valid && e.verifiedAt && dates.indexOf(e.verifiedAt) === -1) dates.push(e.verifiedAt);
    });
    if (dates.length) {
      dates.sort();
      if (!latest || dates[dates.length - 1] > latest) latest = dates[dates.length - 1];
    }
    const age = latest ? daysBetween(latest, state.today) : null;
    if (!latest) {
      badge.textContent = '가격 기준일 없음 · 재확인 필요';
      badge.classList.add('warn');
      els.footerBasis.textContent = '가격 기준: 확인 불가';
      if (els.apiTableBasis) els.apiTableBasis.textContent = '검증일 확인 불가';
      return;
    }
    if (age === null || age < 0 || age > MAX_VERIFY_AGE_DAYS) {
      badge.textContent = `가격 기준일 ${latest} · 최신이 아니에요 (재확인 필요)`;
      badge.classList.add('warn');
    } else {
      badge.textContent = `가격 기준일 ${latest} · 7일마다 재검증`;
      badge.classList.remove('warn');
    }
    els.footerBasis.textContent = `가격 기준: ${latest} · 검증 기한 7일`;
    if (els.apiTableBasis) els.apiTableBasis.textContent = `${latest} 검증 기준`;
  }

  // ---------------------------------------------------------------------------
  // Loading
  // ---------------------------------------------------------------------------
  function applyRawData(raw, today) {
    if (today) state.today = today;
    state.rawData = raw;
    const ds = buildDataset(raw, state.today);
    if (!ds) {
      state.loadFailed = true;
      state.loadError = 'invalid schema';
      state.data = null;
      els.loadError.textContent = '가격 데이터 형식이 올바르지 않아요. 모든 가격은 ‘재확인 필요’ 상태로 표시되며, 확정 비교에서 제외됩니다.';
      els.loadError.hidden = false;
      populateSelects();
      renderNotes();
      renderTables(null);
      updateDataBadge();
      update();
      return;
    }
    state.loadFailed = false;
    state.loadError = '';
    state.data = ds;
    els.loadError.hidden = true;
    populateSelects();
    renderNotes();
    updateDataBadge();
    renderResultSourcesOnly();
    update();
  }

  function renderResultSourcesOnly() {
    // renderNotes/update에서 다시 그리지만, 데이터 교체 직후에도 안전하게 동기화
    if (state.data && state.lastResult) renderNotes();
  }

  async function loadPrices() {
    try {
      const res = await fetch('./prices.json', { cache: 'no-store' });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const raw = await res.json();
      applyRawData(raw);
    } catch (err) {
      state.loadFailed = true;
      state.rawData = null;
      state.data = null;
      state.loadError = String((err && err.message) || err);
      els.loadError.textContent = '가격 정보를 불러오지 못했어요. 모든 가격은 ‘재확인 필요’ 상태로 표시되며, 확정 비교에서 제외됩니다.';
      els.loadError.hidden = false;
      populateSelects();
      renderNotes();
      renderTables(null);
      updateDataBadge();
      update();
    }
  }

  function refreshFromToday() {
    if (state.rawData) {
      state.data = buildDataset(state.rawData, state.today);
      populateSelects();
      renderNotes();
      updateDataBadge();
    } else {
      updateDataBadge();
    }
    update();
  }

  // ---------------------------------------------------------------------------
  // Events
  // ---------------------------------------------------------------------------
  function bindEvents() {
    els.inputTokens.addEventListener('input', () => { clearPresetChips(); update(); });
    els.outputTokens.addEventListener('input', () => { clearPresetChips(); update(); });
    els.fxRate.addEventListener('input', () => { markFxManual(); update(); });

    // 쉬운 모드 탭 · 입력
    els.tabEasy.addEventListener('click', () => setMode('easy'));
    els.tabTokens.addEventListener('click', () => setMode('tokens'));
    els.dailyQuestions.addEventListener('input', () => {
      state.easy.questions = els.dailyQuestions.value;
      const n = Number(els.dailyQuestions.value);
      if (els.dailyQuestions.value !== '' && Number.isFinite(n)) {
        els.dailyQuestionsRange.value = String(Math.min(EASY_LIMITS.questionsMax, Math.max(EASY_LIMITS.questionsMin, n)));
      }
      update();
    });
    els.dailyQuestionsRange.addEventListener('input', () => {
      els.dailyQuestions.value = els.dailyQuestionsRange.value;
      state.easy.questions = els.dailyQuestionsRange.value;
      update();
    });
    els.daysPerMonth.addEventListener('input', () => {
      state.easy.days = els.daysPerMonth.value;
      const n = Number(els.daysPerMonth.value);
      if (els.daysPerMonth.value !== '' && Number.isFinite(n)) {
        els.daysPerMonthRange.value = String(Math.min(EASY_LIMITS.daysMax, Math.max(EASY_LIMITS.daysMin, n)));
      }
      update();
    });
    els.daysPerMonthRange.addEventListener('input', () => {
      els.daysPerMonth.value = els.daysPerMonthRange.value;
      state.easy.days = els.daysPerMonthRange.value;
      update();
    });
    document.querySelectorAll('input[name="chatLength"]').forEach((el) => {
      el.addEventListener('change', () => {
        if (!el.checked) return;
        state.easy.length = CHAT_LENGTHS[el.value] ? el.value : 'short';
        update();
      });
    });
    els.toTokenModeBtn.addEventListener('click', transferEasyToTokens);

    // 기준일 단가 토글 (Gemini 3.8 Flash)
    els.geminiBasisToggle.addEventListener('click', (ev) => {
      const btn = ev.target && ev.target.closest ? ev.target.closest('.basis-btn') : null;
      if (!btn) return;
      setPriceBasis(btn.dataset.basis);
    });
    document.querySelectorAll('.unit-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        setUnit(btn.dataset.target, btn.dataset.unit);
      });
    });
    document.querySelectorAll('.chip.preset').forEach((btn) => {
      btn.addEventListener('click', () => applyPreset(btn.dataset.preset));
    });

    els.modelSelect.addEventListener('change', () => {
      state.modelKey = els.modelSelect.value;
      renderNotes();
      track('compare_switch', { type: 'model', value: state.modelKey, model: state.modelKey, plan: state.planKey });
      update();
    });
    els.planSelect.addEventListener('change', () => {
      state.planKey = els.planSelect.value;
      renderNotes();
      track('compare_switch', { type: 'plan', value: state.planKey, model: state.modelKey, plan: state.planKey });
      update();
    });

    els.packBtn.addEventListener('click', onPackClick);

    document.addEventListener('click', (ev) => {
      const a = ev.target && ev.target.closest ? ev.target.closest('a.source-link') : null;
      if (!a) return;
      track('source_click', {
        url: a.getAttribute('href') || '',
        kind: a.dataset.sourceKind || '',
        key: a.dataset.sourceKey || '',
        placement: a.dataset.placement || '',
      });
    });
  }

  // ---------------------------------------------------------------------------
  // Public API (tests / debugging)
  // ---------------------------------------------------------------------------
  const api = {
    ready: false,
    GA4_ID,
    events: eventLog,
    constants: { GA4_ID, MAX_VERIFY_AGE_DAYS, MAX_TOKENS_PER_MONTH, MAX_FX, UNIT, EASY_LIMITS, SW_CACHE_HINT },
    presets: PRESETS,
    chatLengths: CHAT_LENGTHS,
    parseTokenField,
    parseFx,
    parseEasyValues,
    ratesFor,
    resolveBasisId,
    evaluateRecords,
    validateRecords: (list, kind, today) => evaluateRecords(list, kind || 'api', today || state.today),
    buildDataset: (raw, today) => buildDataset(raw, today || state.today),
    apiCost,
    subCost,
    breakEven,
    computeResult,
    computeFromState: () => computeResult({
      inRaw: els.inputTokens.value, outRaw: els.outputTokens.value, fxRaw: els.fxRate.value,
      mode: state.mode, easyQuestions: els.dailyQuestions.value, easyDays: els.daysPerMonth.value, easyLength: state.easy.length,
    }),
    loadData: (raw, today) => { applyRawData(raw, today); return state.lastResult; },
    setToday: (iso) => { state.today = String(iso); window.__LLM_CALC_TODAY__ = String(iso); refreshFromToday(); return state.lastResult; },
    setMode: (mode) => setMode(mode),
    setEasy: (o) => setEasy(o),
    setPriceBasis: (id) => setPriceBasis(id),
    setInputs: (o) => {
      const opt = o || {};
      if (state.mode !== 'tokens') { state.mode = 'tokens'; applyModeUI(); }
      if (opt.inUnit) setUnit('input', opt.inUnit, true);
      if (opt.outUnit) setUnit('output', opt.outUnit, true);
      if (opt.fx !== undefined) { els.fxRate.value = String(opt.fx); markFxManual(); }
      if (opt.in !== undefined) els.inputTokens.value = String(opt.in);
      if (opt.out !== undefined) els.outputTokens.value = String(opt.out);
      clearPresetChips();
      return update();
    },
    getState: () => ({
      today: state.today,
      units: Object.assign({}, state.units),
      modelKey: state.modelKey,
      planKey: state.planKey,
      loadFailed: state.loadFailed,
      preset: state.preset,
      mode: state.mode,
      easy: Object.assign({}, state.easy),
      priceBasis: state.priceBasis,
      resolvedBasisId: state.data ? (() => { const m = findApi(state.modelKey); return m ? resolveBasisId(m, state.priceBasis, state.today) : null; })() : null,
      swRegistered: state.swRegistered,
      swError: state.swError,
      swScope: state.swScope || null,
      hasData: !!state.data,
      apiCount: state.data ? state.data.api.length : 0,
      subCount: state.data ? state.data.subscriptions.length : 0,
    }),
    getResult: () => state.lastResult,
    getEasyDerived: () => {
      const ez = parseEasyValues(els.dailyQuestions.value, els.daysPerMonth.value, state.easy.length);
      return { ok: ez.ok, questions: ez.questions, days: ez.days, lengthId: ez.lengthId, exchanges: ez.exchanges, inTokens: ez.inTokens, outTokens: ez.outTokens };
    },
    format: { krw: formatKRW, usd: formatUSD, tokens: formatTokens, unitPrice: formatUnitPrice },
  };
  window.LLMCalc = api;

  function init() {
    els = {
      dataBadge: $('dataBadge'),
      loadError: $('loadError'),
      inputTokens: $('inputTokens'),
      outputTokens: $('outputTokens'),
      inputTokensHelp: $('inputTokensHelp'),
      outputTokensHelp: $('outputTokensHelp'),
      inputTokensError: $('inputTokensError'),
      outputTokensError: $('outputTokensError'),
      fxRate: $('fxRate'),
      fxRateError: $('fxRateError'),
      fxNote: $('fxNote'),
      modelSelect: $('modelSelect'),
      planSelect: $('planSelect'),
      modelNote: $('modelNote'),
      planNote: $('planNote'),
      resultError: $('resultError'),
      resultBody: $('resultBody'),
      verdict: $('verdict'),
      apiCostKrw: $('apiCostKrw'),
      apiCostUsd: $('apiCostUsd'),
      subPlanName: $('subPlanName'),
      subCostKrw: $('subCostKrw'),
      subCostUsd: $('subCostUsd'),
      diffKrw: $('diffKrw'),
      diffUsd: $('diffUsd'),
      diffLabel: $('diffLabel'),
      breakEvenValue: $('breakEvenValue'),
      breakEvenDetail: $('breakEvenDetail'),
      breakEvenHint: $('breakEvenHint'),
      resultBadges: $('resultBadges'),
      resultSources: $('resultSources'),
      figures: $('figures'),
      priceTableBody: $('priceTableBody'),
      planTableBody: $('planTableBody'),
      packBtn: $('packBtn'),
      packThanks: $('packThanks'),
      footerBasis: $('footerBasis'),
      apiTableBasis: $('apiTableBasis'),
      tabEasy: $('tabEasy'),
      tabTokens: $('tabTokens'),
      panelEasy: $('panelEasy'),
      panelTokens: $('panelTokens'),
      dailyQuestions: $('dailyQuestions'),
      dailyQuestionsRange: $('dailyQuestionsRange'),
      dailyQuestionsError: $('dailyQuestionsError'),
      daysPerMonth: $('daysPerMonth'),
      daysPerMonthRange: $('daysPerMonthRange'),
      daysPerMonthError: $('daysPerMonthError'),
      easyPreview: $('easyPreview'),
      toTokenModeBtn: $('toTokenModeBtn'),
      geminiBasisToggle: $('geminiBasisToggle'),
    };

    state.today = todaySeoul();
    initAnalytics();
    bindEvents();
    restorePackInterest();

    // 초기 프리셋 값(가벼운 개인)으로 시작
    els.inputTokens.value = PRESETS.light.input;
    els.outputTokens.value = PRESETS.light.output;
    state.preset = 'light';
    document.querySelectorAll('.chip.preset').forEach((c) => {
      const active = c.dataset.preset === 'light';
      c.classList.toggle('active', active);
      c.setAttribute('aria-pressed', active ? 'true' : 'false');
    });

    // v2: 기본 탭은 💬 대화량으로 계산(쉬운 모드)
    state.easy.questions = els.dailyQuestions.value;
    state.easy.days = els.daysPerMonth.value;
    state.easy.length = getEasyLengthFromDom();
    state.mode = 'easy';
    applyModeUI();
    updateEasyPreview(parseEasyValues(els.dailyQuestions.value, els.daysPerMonth.value, state.easy.length));
    registerServiceWorker();

    loadFxRate(); // 기다리지 않음: 계산 화면은 환율 응답과 무관하게 바로 뜬다
    loadPrices().then(() => { api.ready = true; });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }
})();
