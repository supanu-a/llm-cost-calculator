#!/usr/bin/env node
/*
 * prices.json 데이터 검증 테스트 (브라우저 없이 Node 표준 라이브러리만 사용)
 *
 * 실행:
 *   node tests/prices-data-test.js            # 기본: FAIL이 있으면 종료 코드 1
 *   node tests/prices-data-test.js --strict   # WARN도 실패로 처리
 *   PRICES_TODAY=2026-12-24 node tests/prices-data-test.js   # 기준 '오늘' 고정
 *
 * 무엇을 보나
 *  A. 구성: API 13개 + 구독 10개 = 23건, 키 중복 없음, 필수 필드
 *  B. 공식 출처 URL: https, 제공사별 공식 도메인 허용 목록, 제공사·종류별 기대 URL 고정, 쿼리·해시 없음
 *  C. 단위: unitTokens = 1,000,000, currency = USD, notes의 "per 1M"과 일치, tier의 Short 기준(272k·100k)과 화면 고지 일치
 *  D. 날짜: verifiedAt 형식·실존 날짜, verifiedDateDefault와 일치, 기준 '오늘' 대비 미래 아님,
 *     app.js 판정으로 검증일+7일까지 23/23 유효, +8일에 23/23 '재확인 필요'
 *  E. 값 고정(스냅샷): 공식 재확인 전에는 값이 바뀌지 않았는지 23건을 고정값과 비교
 *     → 값을 바꿀 때는 공식 페이지 재확인 후 이 표와 verifiedAt을 같이 바꿔야 통과
 *  F. 값 상식선: 출력 ≥ 입력, 캐시 읽기 ≤ 입력, 캐시 쓰기 ≥ 입력, 0보다 큼
 *  G. 기준일 단가(datePricing): 특가 ~2026-12-31 / 정상가 2027-01-01~ 연속, 대표값 = 특가, 메모 숫자 = 정상가
 *  W. 경고(WARN): 화면에 하드코딩된 날짜가 verifiedDateDefault와 다름, 실제 오늘 기준 만료 임박 등
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..');
const STRICT = process.argv.includes('--strict');
const raw = JSON.parse(fs.readFileSync(path.join(ROOT, 'prices.json'), 'utf8'));
const indexHtml = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');

// ---------------------------------------------------------------------------
// app.js를 가짜 window/document로 불러와 실제 판정 함수(buildDataset)를 그대로 쓴다
// ---------------------------------------------------------------------------
function loadApp() {
  const noop = () => {};
  const ctx = {
    window: { location: { search: '' }, addEventListener: noop },
    document: { readyState: 'loading', addEventListener: noop, getElementById: () => null },
    navigator: {},
    localStorage: { getItem: () => null, setItem: noop },
    URLSearchParams, URL, Intl, console, Date, Math, Number, String, Map, Set, JSON, Array, Object,
    setTimeout, clearTimeout,
  };
  ctx.window.window = ctx.window;
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8'), ctx);
  return ctx.window.LLMCalc;
}
const L = loadApp();

// ---------------------------------------------------------------------------
let pass = 0;
const fails = [];
const warns = [];
function ok(name, cond, detail) {
  if (cond) { pass++; return; }
  fails.push(name + (detail !== undefined ? ' → ' + JSON.stringify(detail) : ''));
}
function warn(name, cond, detail) {
  if (cond) return;
  warns.push(name + (detail !== undefined ? ' → ' + JSON.stringify(detail) : ''));
}

const ISO = /^\d{4}-\d{2}-\d{2}$/;
function isRealDate(s) {
  if (typeof s !== 'string' || !ISO.test(s)) return false;
  const [y, m, d] = s.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === m - 1 && dt.getUTCDate() === d;
}
function addDays(iso, n) {
  const [y, m, d] = iso.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + n));
  return dt.toISOString().slice(0, 10);
}
function kstToday() {
  const now = new Date(Date.now() + 9 * 3600 * 1000);
  return now.toISOString().slice(0, 10);
}
const TODAY = process.env.PRICES_TODAY && isRealDate(process.env.PRICES_TODAY) ? process.env.PRICES_TODAY : kstToday();

// ---------------------------------------------------------------------------
// 공식 출처 기대값 (제공사·종류별). URL을 바꾸려면 공식 페이지 확인 후 여기도 같이 바꾼다.
// ---------------------------------------------------------------------------
const OFFICIAL_HOSTS = {
  openai: ['developers.openai.com', 'platform.openai.com', 'openai.com', 'chatgpt.com'],
  anthropic: ['platform.claude.com', 'docs.anthropic.com', 'claude.com', 'www.anthropic.com', 'anthropic.com'],
  google: ['ai.google.dev', 'gemini.google', 'one.google.com', 'cloud.google.com'],
};
const EXPECTED_URL = {
  api: {
    openai: 'https://developers.openai.com/api/docs/pricing',
    anthropic: 'https://platform.claude.com/docs/en/about-claude/pricing',
    google: 'https://ai.google.dev/gemini-api/docs/pricing',
  },
  sub: {
    openai: 'https://chatgpt.com/pricing/',
    anthropic: 'https://claude.com/pricing',
    google: 'https://gemini.google/subscriptions/',
  },
};

// ---------------------------------------------------------------------------
// 값 고정표 (2026-12-24 공식 재확인 값). Google 캐시 읽기 4건은 2026-12-24 공식 페이지 기준으로 채움. 공식 재확인 없이 값이 바뀌면 실패한다.
// [input, output, cacheRead, cacheWrite]  / 구독은 monthlyPrice
// ---------------------------------------------------------------------------
const PINNED_API = {
  'openai|gpt-6.3-astra|standard-short-272k': [8.0, 40.0, 0.4, 10.0],
  'openai|gpt-6.2-sol|standard-short-272k': [2.0, 10.0, 0.1, 2.5],
  'openai|gpt-6.1-terra|standard-short-272k': [1.0, 5.0, 0.05, 1.25],
  'openai|gpt-6-luna|standard-short-272k': [0.1, 0.5, 0.01, 0.125],
  'anthropic|claude-fable-5-2|standard-global': [8.0, 40.0, 0.2, 10.0],
  'anthropic|claude-opus-5-6|standard-global': [4.0, 20.0, 0.2, 5.0],
  'anthropic|claude-sonnet-5-6|standard-global': [2.0, 10.0, 0.1, 2.5],
  'anthropic|claude-haiku-5-5|standard-global-100k': [0.1, 0.5, 0.01, 0.125],
  'google|gemini-4-carbon|standard-paid': [4.0, 20.0, 0.2, null],
  'google|gemini-4-neon|standard-paid': [3.0, 15.0, 0.15, null],
  'google|gemini-4-hydrogen|standard-paid': [1.5, 7.5, 0.075, null],
  'google|gemini-3.8-flash|standard-paid-promo': [0.75, 3.75, 0.075, null],
  'google|gemini-3.5-flash-lite|standard-paid': [0.3, 2.5, 0.03, null],
};
const PINNED_SUB = {
  'openai|chatgpt-go': 8,
  'openai|chatgpt-plus': 20,
  'openai|chatgpt-pro-100': 100,
  'anthropic|claude-pro': 20,
  'anthropic|claude-max': 100,
  'anthropic|claude-ultra': 200,
  'google|google-ai-plus': 4.99,
  'google|google-ai-pro': 19.99,
  'google|google-ai-ultra-5x': 99.99,
  'google|google-ai-ultra-20x': 199.99,
};

const apiKey = (r) => [r.provider, r.modelId, r.tier].join('|');
const subKey = (r) => [r.provider, r.planId].join('|');

// ---------------------------------------------------------------------------
// A. 구성
// ---------------------------------------------------------------------------
ok('A1 schemaVersion = 1', raw.schemaVersion === 1, raw.schemaVersion);
ok('A2 API 13개', Array.isArray(raw.api) && raw.api.length === 13, raw.api && raw.api.length);
ok('A3 구독 10개', Array.isArray(raw.subscriptions) && raw.subscriptions.length === 10, raw.subscriptions && raw.subscriptions.length);
ok('A4 합계 23건', raw.api.length + raw.subscriptions.length === 23);
const aKeys = raw.api.map(apiKey);
const sKeys = raw.subscriptions.map(subKey);
ok('A5 API 키 중복 없음', new Set(aKeys).size === aKeys.length, aKeys);
ok('A6 구독 키 중복 없음', new Set(sKeys).size === sKeys.length, sKeys);
ok('A7 API 표시 이름 중복 없음', new Set(raw.api.map((r) => r.displayName)).size === raw.api.length);
ok('A8 구독 표시 이름 중복 없음', new Set(raw.subscriptions.map((r) => r.displayName)).size === raw.subscriptions.length);
ok('A9 API 키 = 고정표 키', JSON.stringify([...aKeys].sort()) === JSON.stringify(Object.keys(PINNED_API).sort()), aKeys);
ok('A10 구독 키 = 고정표 키', JSON.stringify([...sKeys].sort()) === JSON.stringify(Object.keys(PINNED_SUB).sort()), sKeys);
const PROVIDERS = ['openai', 'anthropic', 'google'];
for (const p of PROVIDERS) {
  ok(`A11 ${p} API 1개 이상`, raw.api.some((r) => r.provider === p));
  ok(`A12 ${p} 구독 1개 이상`, raw.subscriptions.some((r) => r.provider === p));
}
[...raw.api.map((r) => ['api', r]), ...raw.subscriptions.map((r) => ['sub', r])].forEach(([kind, r]) => {
  const k = kind === 'api' ? apiKey(r) : subKey(r);
  ok(`A13 ${k} status=verified`, r.status === 'verified', r.status);
  ok(`A14 ${k} provider 허용값`, PROVIDERS.includes(r.provider), r.provider);
  ok(`A15 ${k} displayName 있음`, typeof r.displayName === 'string' && r.displayName.trim().length > 0);
});

// ---------------------------------------------------------------------------
// B. 공식 출처 URL
// ---------------------------------------------------------------------------
function checkUrl(kind, r, k) {
  let u = null;
  try { u = new URL(r.sourceUrl); } catch (_) { /* 아래에서 실패 */ }
  ok(`B1 ${k} sourceUrl 파싱 가능`, !!u, r.sourceUrl);
  if (!u) return;
  ok(`B2 ${k} https`, u.protocol === 'https:', u.protocol);
  ok(`B3 ${k} 공식 도메인(${r.provider})`, (OFFICIAL_HOSTS[r.provider] || []).includes(u.hostname), u.hostname);
  ok(`B4 ${k} 쿼리·해시·인증정보 없음`, !u.search && !u.hash && !u.username && !u.password, r.sourceUrl);
  ok(`B5 ${k} 기대 URL과 일치`, r.sourceUrl === EXPECTED_URL[kind][r.provider], r.sourceUrl);
  ok(`B6 ${k} 앞뒤 공백 없음`, r.sourceUrl === r.sourceUrl.trim());
}
raw.api.forEach((r) => checkUrl('api', r, apiKey(r)));
raw.subscriptions.forEach((r) => checkUrl('sub', r, subKey(r)));
// 화면에 걸리는 링크도 같은 공식 URL이어야 함 (index.html 안의 안내 링크는 제공사 콘솔이므로 도메인만 확인)
const htmlLinks = [...indexHtml.matchAll(/href="(https:\/\/[^"]+)"/g)].map((m) => m[1]);
const consoleHosts = ['platform.openai.com', 'platform.claude.com', 'console.anthropic.com', 'aistudio.google.com'];
for (const h of consoleHosts) ok(`B7 토큰 가이드 링크 ${h} 존재`, htmlLinks.some((l) => new URL(l).hostname === h), htmlLinks);

// ---------------------------------------------------------------------------
// C. 단위
// ---------------------------------------------------------------------------
ok('C1 notes가 1M 토큰당 USD 명시', /USD per 1M tokens/.test(raw.notes || ''), raw.notes);
ok('C2 notes가 US 월 정가·세전 명시', /US monthly list prices before tax/.test(raw.notes || ''), raw.notes);
raw.api.forEach((r) => {
  const k = apiKey(r);
  ok(`C3 ${k} unitTokens = 1,000,000`, r.unitTokens === 1000000, r.unitTokens);
  ok(`C4 ${k} currency = USD`, r.currency === 'USD', r.currency);
  ok(`C5 ${k} tier 형식`, /^standard-[a-z0-9-]+$/.test(r.tier || ''), r.tier);
});
raw.subscriptions.forEach((r) => {
  ok(`C6 ${subKey(r)} currency = USD`, r.currency === 'USD', r.currency);
  ok(`C7 ${subKey(r)} 월 가격 소수 2자리 이하`, Math.abs(Math.round(r.monthlyPrice * 100) - r.monthlyPrice * 100) < 1e-9, r.monthlyPrice);
});
// Short 구간 기준: tier 이름 ↔ 화면 고지 문구
ok('C8 OpenAI 4개 tier = standard-short-272k', raw.api.filter((r) => r.provider === 'openai').every((r) => r.tier === 'standard-short-272k'));
const haiku = raw.api.find((r) => r.modelId === 'claude-haiku-5-5');
ok('C9 Haiku 5.5 tier = standard-global-100k', haiku && haiku.tier === 'standard-global-100k', haiku && haiku.tier);
ok('C10 Haiku 5.5 이름에 100,000토큰 구간 표시', haiku && /100,000토큰 이하/.test(haiku.displayName), haiku && haiku.displayName);
ok('C11 화면 고지: OpenAI 272,000토큰', (indexHtml.match(/272,000토큰/g) || []).length >= 2);
ok('C12 화면 고지: Haiku 5.5 100,000토큰', (indexHtml.match(/Haiku 5\.5[^<]{0,30}100,000토큰/g) || []).length >= 2);
ok('C13 화면 단위 표기 $/1M', /입력 \(\$\/1M\)/.test(indexHtml) || /\$\/1M/.test(fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8')));

// ---------------------------------------------------------------------------
// D. 날짜
// ---------------------------------------------------------------------------
const D0 = raw.verifiedDateDefault;
ok('D1 verifiedDateDefault 실존 날짜', isRealDate(D0), D0);
[...raw.api.map((r) => [apiKey(r), r]), ...raw.subscriptions.map((r) => [subKey(r), r])].forEach(([k, r]) => {
  ok(`D2 ${k} verifiedAt 형식(YYYY-MM-DD)·실존 날짜`, isRealDate(r.verifiedAt), r.verifiedAt);
  ok(`D3 ${k} verifiedAt = verifiedDateDefault`, r.verifiedAt === D0, r.verifiedAt);
  ok(`D4 ${k} verifiedAt이 기준 오늘(${TODAY})보다 미래 아님`, r.verifiedAt <= TODAY, r.verifiedAt);
});
// app.js 판정과 7일 경계
const dsDay0 = L.buildDataset(raw, D0);
const dsDay7 = L.buildDataset(raw, addDays(D0, 7));
const dsDay8 = L.buildDataset(raw, addDays(D0, 8));
const dsPrev = L.buildDataset(raw, addDays(D0, -1));
const invalid = (ds) => [...ds.api, ...ds.subscriptions].filter((e) => !e.valid).map((e) => e.key + ':' + e.reasons.join('/'));
ok('D5 검증일 당일 23/23 유효', invalid(dsDay0).length === 0, invalid(dsDay0));
ok('D6 검증일+7일 23/23 유효(경계 포함)', invalid(dsDay7).length === 0, invalid(dsDay7));
ok('D7 검증일+8일 23/23 재확인 필요', invalid(dsDay8).length === 23, invalid(dsDay8).length);
ok('D8 +8일 사유 = 7일 초과', [...dsDay8.api, ...dsDay8.subscriptions].every((e) => e.reasons.some((x) => /7일 초과/.test(x))));
ok('D9 검증일-1일(미래 날짜) 23/23 재확인 필요', invalid(dsPrev).length === 23, invalid(dsPrev).length);
// 기준 오늘(실제 날짜 또는 PRICES_TODAY) 판정 — 만료는 데이터 노후이므로 경고로 남긴다
const dsToday = L.buildDataset(raw, TODAY);
const expiresOn = addDays(D0, 8);
warn(`W1 기준 오늘(${TODAY}) 23/23 유효 (만료 시작일 ${expiresOn})`, invalid(dsToday).length === 0, invalid(dsToday).length + '건 재확인 필요');
const daysLeft = Math.round((Date.parse(expiresOn) - Date.parse(TODAY)) / 86400000);
warn(`W2 만료까지 3일 이상 남음 (남은 일수 ${daysLeft}일, 재검증 마감 ${addDays(D0, 7)})`, daysLeft >= 3, daysLeft);

// ---------------------------------------------------------------------------
// E. 값 고정(스냅샷)
// ---------------------------------------------------------------------------
raw.api.forEach((r) => {
  const k = apiKey(r);
  const pin = PINNED_API[k];
  if (!pin) return;
  const cur = [r.input, r.output, r.cacheRead, r.cacheWrite];
  ok(`E1 ${k} 단가 고정값 유지 ${JSON.stringify(pin)}`, JSON.stringify(cur) === JSON.stringify(pin), cur);
});
raw.subscriptions.forEach((r) => {
  const k = subKey(r);
  if (PINNED_SUB[k] === undefined) return;
  ok(`E2 ${k} 월 가격 고정값 유지 $${PINNED_SUB[k]}`, r.monthlyPrice === PINNED_SUB[k], r.monthlyPrice);
});

// ---------------------------------------------------------------------------
// F. 값 상식선
// ---------------------------------------------------------------------------
raw.api.forEach((r) => {
  const k = apiKey(r);
  ok(`F1 ${k} 입력·출력 > 0`, r.input > 0 && r.output > 0, [r.input, r.output]);
  ok(`F2 ${k} 출력 ≥ 입력`, r.output >= r.input, [r.input, r.output]);
  if (r.cacheRead !== null) ok(`F3 ${k} 캐시 읽기 ≤ 입력`, r.cacheRead > 0 && r.cacheRead <= r.input, [r.cacheRead, r.input]);
  if (r.cacheWrite !== null) ok(`F4 ${k} 캐시 쓰기 ≥ 입력`, r.cacheWrite >= r.input, [r.cacheWrite, r.input]);
});
raw.subscriptions.forEach((r) => ok(`F5 ${subKey(r)} 월 가격 > 0`, r.monthlyPrice > 0, r.monthlyPrice));
// 계산 경로 확인: 1M 입력 + 0.2M 출력, 환율 1,400 (모델 하나만 확인하면 단위 회귀를 잡을 수 있다)
const sonnet = dsDay0.api.find((e) => e.modelId === 'claude-sonnet-5-6');
const cost = L.apiCost(sonnet, 1e6, 2e5, 1400);
ok('F6 Sonnet 5.6 1M+0.2M = $4.00 = 5,600원 (1M 단위 환산)', Math.abs(cost.usd - 4) < 1e-9 && Math.round(cost.krw) === 5600, cost);

// ---------------------------------------------------------------------------
// G. 기준일 단가(datePricing)
// ---------------------------------------------------------------------------
const gf = raw.api.find((r) => r.modelId === 'gemini-3.8-flash');
ok('G1 gemini-3.8-flash datePricing 2구간', gf && Array.isArray(gf.datePricing) && gf.datePricing.length === 2);
if (gf && Array.isArray(gf.datePricing) && gf.datePricing.length === 2) {
  const [promo, regular] = gf.datePricing;
  ok('G2 특가 until = 2026-12-31', promo.id === 'promo' && promo.until === '2026-12-31', promo);
  ok('G3 정상가 from = 2027-01-01', regular.id === 'regular' && regular.from === '2027-01-01', regular);
  ok('G4 두 구간이 하루 차이로 이어짐', addDays(promo.until, 1) === regular.from);
  ok('G5 대표값 = 특가 단가', gf.input === promo.input && gf.output === promo.output && gf.cacheRead === promo.cacheRead && gf.cacheWrite === promo.cacheWrite);
  ok('G6 정상가 = 특가 × 2 (입력·출력·캐시 읽기)', regular.input === promo.input * 2 && regular.output === promo.output * 2 && Math.abs(regular.cacheRead - promo.cacheRead * 2) < 1e-12, regular);
  const nums = (gf.note || '').match(/\$\d+(\.\d+)?/g) || [];
  ok('G7 메모 숫자 = 정상가', JSON.stringify(nums.map((s) => Number(s.slice(1)))) === JSON.stringify([regular.input, regular.output, regular.cacheRead]), nums);
  ok('G8 메모 날짜 = 정상가 시작일', (gf.note || '').includes(regular.from), gf.note);
  ok('G9 표시 이름의 특가 기한 = until', gf.displayName.includes(promo.until), gf.displayName);
  const e = dsDay0.api.find((x) => x.modelId === 'gemini-3.8-flash');
  ok('G10 12-31 자동 기준 = promo', L.resolveBasisId(e, 'auto', '2026-12-31') === 'promo');
  ok('G11 01-01 자동 기준 = regular', L.resolveBasisId(e, 'auto', '2027-01-01') === 'regular');
}

// ---------------------------------------------------------------------------
// H. 화면 문구 회귀 (v2-7)
// ---------------------------------------------------------------------------
const ezEmpty = L.parseEasyValues('', '25', 'short');
const ezRange = L.parseEasyValues('999', '25', 'short');
const ezDays = L.parseEasyValues('20', '', 'short');
const msgs = JSON.stringify([ezEmpty, ezRange, ezDays]);
ok('H1 빈 질문 횟수: "횟수를 입력해 주세요"', msgs.includes('하루 질문 횟수를 입력해 주세요.'), msgs);
ok('H2 범위 밖 질문 횟수: "횟수는 0~200"', msgs.includes('하루 질문 횟수는 0~200 사이 정수로 입력해 주세요.'), msgs);
ok('H3 빈 사용 일수: "일수를 입력해 주세요"', msgs.includes('한 달 사용 일수를 입력해 주세요.'), msgs);
ok('H4 잘못된 조사(횟수을·횟수은·일수을·일수은) 없음', !/(횟수|일수)[을은]/.test(msgs), msgs);
ok('H5 비교표 캡션에 날짜 하드코딩 없음', !/<caption>[^<]*\d{4}-\d{2}-\d{2}/.test(indexHtml));
ok('H6 비교표 캡션 날짜 자리(#apiTableBasis) 존재', /<caption>[^]*?id="apiTableBasis"[^]*?<\/caption>/.test(indexHtml));
const swTxt = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const cacheName = (swTxt.match(/const CACHE_NAME = '([^']+)'/) || [])[1];
ok('H7 sw.js CACHE_NAME = app.js SW_CACHE_HINT', cacheName && L.constants.SW_CACHE_HINT === cacheName, [cacheName, L.constants.SW_CACHE_HINT]);

// H8~: v2-8 문구·표시 정리 (100k→100,000토큰, input/output/cacheRead 한글화, 띄어쓰기, 내부 ID 비노출)
const appSrc = fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8');
ok('H8 Haiku 5.5 이름 100,000토큰 표기', haiku && haiku.displayName === 'Claude Haiku 5.5 (100,000토큰 이하)', haiku && haiku.displayName);
ok('H9 화면 문구에 100k·<=100k 없음', !/100k/.test(indexHtml) && !/<=/.test(haiku ? haiku.displayName : '') && !/(Haiku 5\.5|요청당)[^<]{0,20}100k/.test(indexHtml), indexHtml.match(/[^<]{0,20}100k[^<]{0,10}/g));
ok('H10 Gemini 3.8 Flash 메모 한글화', gf && gf.note === '2027-01-01부터 입력 $1.50 / 출력 $7.50 / 캐시 읽기 $0.15 인상 예정', gf && gf.note);
ok('H11 Claude Pro 표시 이름 띄어쓰기', raw.subscriptions.find((r) => r.planId === 'claude-pro').displayName === 'Claude Pro (월 결제)');
ok('H12 자료팩 버튼 띄어쓰기', /id="packBtn">자료팩 나오면 알려 주세요</.test(indexHtml) && !/알려주세요/.test(indexHtml));
ok('H13 내부 modelId·planId·tier 코드를 마크업에 직접 출력하지 않음', !/escapeHtml\(e\.(modelId|planId|tier)\b/.test(appSrc) && appSrc.includes('tierLabel(e.tier)'), []);
ok('H14 비교표 안내 문구 Standard tier 제거', !/Standard tier/.test(indexHtml));

// ---------------------------------------------------------------------------
// W. 화면 하드코딩 날짜 (가격 데이터와 어긋나면 경고)
// ---------------------------------------------------------------------------
const hardDates = [...indexHtml.matchAll(/(\d{4}-\d{2}-\d{2}) 검증 기준/g)].map((m) => m[1]);
hardDates.forEach((d) => warn(`W3 index.html 하드코딩 "${d} 검증 기준" = verifiedDateDefault(${D0})`, d === D0, d));
const readme = fs.readFileSync(path.join(ROOT, 'README.md'), 'utf8');
const readmeDate = (readme.match(/데이터 기준일: \*\*(\d{4}-\d{2}-\d{2})\*\*/) || [])[1];
warn(`W4 README 데이터 기준일(${readmeDate}) = verifiedDateDefault(${D0})`, readmeDate === D0, readmeDate);

// ---------------------------------------------------------------------------
console.log(`prices-data-test: PASS ${pass} · FAIL ${fails.length} · WARN ${warns.length} (기준 오늘 ${TODAY}, 검증일 ${D0})`);
fails.forEach((f) => console.log('FAIL ' + f));
warns.forEach((w) => console.log('WARN ' + w));
if (fails.length || (STRICT && warns.length)) process.exit(1);
