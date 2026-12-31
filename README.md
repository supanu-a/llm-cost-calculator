# 💰 LLM API 요금 계산기 (llm-cost-calculator) — v2

한국어 **LLM API·구독 플랜 손익분기 계산기** 정적 웹앱입니다.
월 입력·출력 토큰과 환율을 넣으면 모델별 예상 API 비용을 원화로 계산하고, 구독 플랜 가격과 **같은 사용량 가정**으로 비교합니다. 가격 데이터는 UI와 완전히 분리된 `prices.json`에서 불러오며, 검증일·공식 출처를 함께 표시합니다.

- 라이브(대표 주소, Cloudflare Pages): https://llm-cost-calculator-9bv.pages.dev/
- 병존 주소(GitHub Pages): https://supanu-a.github.io/llm-cost-calculator/ — 그대로 서비스하며 `canonical`은 대표 주소를 가리킵니다.
- 저장소: `supanu-a/llm-cost-calculator` (공개, GitHub Pages 활성 — **배포 원본: `gh-pages` 브랜치**, `main`과 항상 동일)
- 데이터 기준일: **2026-12-30** (`prices.json`의 `verifiedDateDefault`, 모델별 `verifiedAt`)

## v2에서 새로 추가된 것

1. **💬 대화량으로 계산 (쉬운 모드)** — 기본 탭. 하루 질문 횟수(기본 20회) · 한 달 사용 일수(기본 25일, 1~31) · 보통 대화 길이 3종 가정치(짧은 채팅 300/400 · 긴 글·요약 1,500/800 · 코딩·문서 작업 4,000/1,500 토큰)로 월 예상 입력/출력 토큰을 실시간 환산하고, **“토큰 직접 입력으로 넘겨서 미세 조정”** 버튼으로 토큰 탭에 값을 그대로 넘깁니다.
2. **내 토큰 사용량 어디서 보나요?** — 입력 영역 접이식 `<details>` 가이드 + FAQ 연결. OpenAI(`platform.openai.com/usage`), Anthropic(`platform.claude.com/settings/usage` 또는 `console.anthropic.com`), Google AI Studio(`aistudio.google.com`) 공식 대시보드와 “구독만 쓰면 API 사용량이 0원이라 숫자가 안 뜬다” 안내.
3. **팀 검수 4건 반영**
   - ① **모든 요청이 Short / 100,000토큰 이하 가정** 고지 (입력 영역 바로 아래 + 결과 고지)
   - ② **Gemini 3.8 Flash 기준일 단가 토글** — 2026-12-31까지 특가($0.75/$3.75) ↔ 2027-01-01부터 정상가($1.50/$7.50). 모델 선택 시 바로 전환해 비교 가능하며 “선택 기준일 단가의 월 환산” 명시. 오늘 날짜 기준 자동(2026년에는 특가, 2027-01-01부터 정상가).
   - ③ 출력 토큰 라벨 **`월 과금 출력 토큰 (추론 포함 시 합산)`**
   - ④ **구독 API 크레딧 차감 전 비교** 고지 (예: Claude Max 월 $100 / Claude Ultra 월 $200 API 크레딧)
4. **PWA(앱처럼 설치, 비용 0원)** — `manifest.json`(상대경로 `start_url: "./"`, `scope: "./"`, `display: standalone`), `icons/` 앱 아이콘(192·512·maskable·apple-touch-icon), `sw.js` 서비스 워커(앱 셸 캐시 + `prices.json` 네트워크 우선·실패 시 캐시 폴백).
5. **Cloudflare Pages 이전 준비** — `_headers`(보안 헤더 + `prices.json` `Cache-Control: no-cache, must-revalidate`) 추가. 실제 배포는 찬우님 Cloudflare 계정 연결·승인 후 진행.
6. **카피 다이어트** — “토큰 수를 모르면 대략값으로 시작해도 돼요”, “결과는 입력값을 바꿀 때마다 다시 계산됩니다” 같은 튜토리얼성 안내 문구를 걷어내고 라벨·숫자·단위·핵심 고지(짧은 배너 + 접이식 가이드) 중심으로 정리했습니다. 과한 배지·부연 설명은 뺐습니다.

## v2-8에서 달라진 것 (문구·표시 정리)
- `Claude Haiku 5.5 (<=100k)` → `Claude Haiku 5.5 (100,000토큰 이하)`, 본문 고지의 `100k`도 `100,000토큰`으로 통일.
- Gemini 3.8 Flash 메모의 `input / output / cacheRead` → `입력 / 출력 / 캐시 읽기`.
- `Claude Pro (월결제)` → `Claude Pro (월 결제)`, 자료팩 버튼 `알려주세요` → `알려 주세요`.
- 비교표에서 내부 ID(`tier`·`modelId`·`planId`) 제거 — API 줄은 `OpenAI · 표준 · 요청당 272,000토큰 이하` 같은 라벨, 구독 줄은 `planId` 줄 삭제. 비교표 안내 `Standard tier` → `표준 구간`.
- `CACHE_NAME`·`SW_CACHE_HINT` = `llm-calc-v2-8`. 가격값은 그대로(23/23, 2026-12-30까지 유효).
- 테스트: `verify.py` 19/19 · `prices-data-test.js` 471/471.

## v2-9에서 달라진 것 (PC 1280 레이아웃)
- `@media (min-width: 1024px)`에서 `.wrap` 최대 폭 1200 → **1280px**(좌우 패딩 24px), 헤더는 풀폭 sticky 상단 바(56px) 유지.
- `.calc-grid` 열 비율 `minmax(0,1fr) 476px`, gap 20px. 오른쪽 `.result-panel`은 `sticky; top: 68px; max-height: calc(100vh - 80px); overflow-y: auto`로 800px 뷰포트에서도 하단이 잘리지 않고 내부 스크롤.
- 모바일(<1024px)은 변경 없음. 계산 로직·`prices.json` 변경 없음.
- `CACHE_NAME`·`SW_CACHE_HINT` = `llm-calc-v2-10`.
- 테스트: `verify.py` 19/19 · `prices-data-test.js` 475/475 PASS.

## v2-11에서 달라진 것 (Dots 교차 검증 보완 — SW 오프라인 문서 폴백)
- `sw.js` 페이지 이동 오프라인 폴백을 문서별 캐시 → 앱 셸(`/`) → 미캐시 문서 오프라인 안내(HTTP 503, 3개 언어)로 분리했다. 미캐시 문서(`/privacy` 등) 요청에 `index.html` 계산기를 돌려주지 않는다.
- `activate`의 `llm-calc-` 접두사 필터는 그대로 확인(타 앱 캐시 보존).
- `CACHE_NAME`·`SW_CACHE_HINT` = `llm-calc-v2-11`.
- 테스트: `verify.py` 19/19(오프라인 문서 폴백 검증 추가).

## v2-12에서 달라진 것 (Numsmith 3대 무기 병합)
- 정적 요약표 `/tables/token-cost-matrix/`(KO·EN·JA), `/embed/`·`/embed/widget/`, `/changelog/`, 검증 배지, 결과 하단 Embed 박스. v2-11의 오프라인 문서 폴백 유지.
- `CACHE_NAME`·`SW_CACHE_HINT` = `llm-calc-v2-12`.
- 테스트: `verify.py` 20/20(⑳ Numsmith 추가) · `prices-data-test.js` 475/475 PASS.
- 2026-12-29 Dots 보완(작업 브랜치 `audit/dots-polish-2026-12-29`): 요약표 3장에 `<caption>`·`scope="row"`/`scope="col"`·100M 총량 안내 1문장, `/embed/widget/`은 `_headers`의 `X-Robots-Tag: noindex`로 색인 제외하고 sitemap에서 뺐다(13 URL). 앱 셸 무변경이라 `CACHE_NAME`은 `llm-calc-v2-12` 유지.

## v2-13에서 달라진 것 (검증일 2026-12-30 갱신)
- 가격 재검증(2026-12-30 06:10 KST 공식 스냅샷 33 URL HTTP 200 · 23/23 변동 0건) 결과로 `prices.json`의 `verifiedDateDefault` 1곳 + `verifiedAt` 23곳 + ChatGPT 메모 3곳 = 27줄의 날짜만 `2026-12-24` → `2026-12-30`으로 올렸다. **가격값 변경 0줄.** 유효기간은 2027-01-06까지(2027-01-07부터 '재확인 필요').
- 동반 갱신: `index.html` 검증 배지, 정적 서브페이지 12장의 검증일·다음 재확인일(2026-12-31 → 2027-01-06, Gemini 3.8 Flash 특가 종료일 2026-12-31은 그대로), `changelog` 2026-12-30 행 추가, `tests/verify.py` 기대값, `CLAUDE.md` 7일 규칙 설명.
- `CACHE_NAME`·`SW_CACHE_HINT` = `llm-calc-v2-13`.

## v2-17에서 달라진 것 (디자인)

- 비교 결과를 첫 화면에서 가장 크게 보여 주고, API와 구독 금액을 막대 두 개로 비교합니다. 막대는 화면에 표시된 금액의 비율만 씁니다.
- 하위 페이지 공용 스타일은 `pages.css`(각 페이지 `<style>` 뒤에 연결). 외부 요청은 늘지 않았습니다.
- `CACHE_NAME`·`SW_CACHE_HINT` = `llm-calc-v2-17`.

## v2-16에서 달라진 것 (접근성)
- 작은 글자 11.5px → 12px, `styles.css` 작은 글자 0.75rem, 기본 버튼 대비 5.2:1. 계산·가격·문구 변경 없음.
- `CACHE_NAME`·`SW_CACHE_HINT` = `llm-calc-v2-16`.

## 파일 구성

| 파일 | 설명 |
| --- | --- |
| `index.html` | 정적 페이지 (SEO·PWA 메타, 쉬운 모드/토큰 탭, 입력/결과/비교표/FAQ/자료팩 관심 클릭) |
| `styles.css` | 화이트·슬레이트·블루 핀테크/개발자 툴 스타일. 모바일 우선(390px 가로 스크롤 없음), 980px 이상 2컬럼 |
| `app.js` | 파싱·검증·계산·렌더링, 쉬운 모드 환산, 기준일 단가 토글, 서비스 워커 등록, GA4 이벤트 훅, 테스트용 `window.LLMCalc` API |
| `prices.json` | 가격 데이터 (API 13개 모델 + 구독 10개 플랜, 2026-12-30 기준 · `gemini-3.8-flash`에 `datePricing` 2구간) |
| `manifest.json` | PWA 매니페스트 (한국어 이름 `LLM API 요금 계산기`, 짧은 이름 `LLM 계산기`, 테마 `#2563eb`, 배경 `#ffffff`) |
| `sw.js` | 서비스 워커 — 앱 셸·아이콘 캐시 우선, `prices.json`은 네트워크 우선(실패 시에만 캐시 폴백) |
| `icons/` | `icon-192.png`, `icon-512.png`, `icon-maskable-192.png`, `icon-maskable-512.png`, `apple-touch-icon.png`(180×180) |
| `_headers` | Cloudflare Pages 응답 헤더(보안 헤더 + 캐시 제어). GitHub Pages에서는 무시됨 |
| `_redirects` | Cloudflare Pages 리디렉트 — GSC 인증 `.html` 주소만 `.txt`로 200 프록시(308 회피) |
| `google958add09e59c6094.html` · `google958add09e59c6094.txt` | Google Search Console HTML 파일 소유권 인증(53B). `.txt`는 Cloudflare Pages 200 프록시용 사본 |
| `chatgpt-vs-api/` · `claude-vs-api/` · `gemini-vs-api/` · `token-price/` · `usage/` · `faq/` | SEO 서브페이지 6장(`index.html` — 자체 완결형, 인라인 CSS·JSON-LD). 2026-12-25 Phase 2, canonical은 각자 주소 |
| `docs/seo-phase2.md` | SEO Phase 2 서브페이지 6장 — 슬러그·title·JSON-LD·숫자 대조 근거 요약 |
| `tests/verify.py` | Dots 필수 테스트 9개 + 보너스 2개 + v2 테스트 6개 + v2-4 환율 1개 + v2-6 대표 주소 1개 = 19개 자동 검증 (Playwright, Python) |
| `tests/prices-data-test.js` | `prices.json` 23건 데이터 검증(공식 출처 URL·단위·검증일·7일 경계·값 고정표·기준일 단가). 브라우저 없이 Node 표준 라이브러리만 사용 |
| `tests/last-run.json` | 마지막 테스트 실행 리포트 (테스트가 생성) |
| `README.md` | 이 문서 |

## 로컬 실행

```bash
# 저장소 루트(또는 로컬 작업 폴더 work/llm-calc)에서
python3 -m http.server 8000
# 브라우저에서 http://127.0.0.1:8000/ 열기
```

`prices.json`은 `fetch('./prices.json')`로 불러오므로 `file://`이 아니라 **HTTP 서버**로 열어야 합니다.
서비스 워커는 https 또는 `http://127.0.0.1`·`http://localhost`에서만 등록됩니다.

### 테스트 (필수 9 + 보너스 2 + v2 6 + v2-4 1 + v2-6 1 = 19개)

```bash
python3 tests/verify.py            # 저장소 루트 기준
# 로컬 작업 폴더에서는: python3 work/llm-calc/tests/verify.py
```

- 로컬 정적 서버를 임의 포트로 띄우고 headless Chromium(Playwright)으로 검사합니다.
- 스크린샷: `downloads/llm-cost-calculator/screenshots/` (환경변수 `SCREENSHOT_DIR`로 변경 가능)
- 상세 리포트: `tests/last-run.json` (저장소 루트 기준, 로컬에서는 `work/llm-calc/tests/last-run.json`)
- 이 환경의 chromium은 시스템에 `libnspr4` 등이 없어 `tmp/chromedeps/root/usr/lib/x86_64-linux-gnu`를 `LD_LIBRARY_PATH`에 자동으로 붙입니다(스크립트 내 처리). 다른 환경에서는 일반 Playwright 설치(`python3 -m playwright install chromium`) 후 그대로 실행하면 됩니다.
### 가격 데이터 검증 (브라우저 불필요)

```bash
node tests/prices-data-test.js            # FAIL이 있으면 종료 코드 1
node tests/prices-data-test.js --strict   # WARN(화면 하드코딩 날짜·만료 임박)도 실패로 처리
PRICES_TODAY=2026-12-30 node tests/prices-data-test.js   # 기준 '오늘' 고정
```

- 가격값을 바꿀 때는 공식 페이지를 다시 확인한 뒤 `prices.json`과 테스트의 값 고정표(`PINNED_API`·`PINNED_SUB`)를 함께 바꿔야 통과합니다.
- 점검 기록: `docs/audit-2026-12-24.md`, `docs/audit-2026-12-30.md`

- 테스트 날짜는 `?today=YYYY-MM-DD` 쿼리 또는 `window.LLMCalc.setToday('YYYY-MM-DD')`로 고정할 수 있습니다(기본은 Asia/Seoul 오늘).
- v2 테스트(⑫~⑰): 쉬운 모드 환산 정확도·탭 전환·미세 조정 넘기기 / 토큰 확인 가이드 렌더링·FAQ 연결 / Gemini 3.8 Flash 기준일 토글 / 팀 검수 4건 문구 / PWA manifest·아이콘·서비스 워커 등록 오류 0·`_headers` / v2 UI 모바일 390·데스크톱 1280 가로 스크롤 0.
- ⑱: 환율 조회 성공·실패 폴백·타임아웃·직접 입력 우선·외부 요청 비캐시·업데이트 시 1회 새로고침. 모든 테스트는 환율 요청을 모의 처리하거나 차단합니다.
- ⑨: 실데이터 ChatGPT Plus 정상 비교, FAQ 2열에서 옆 칸 높이 유지 확인 포함.
- ⑩(prices.json 로드 실패) 테스트는 라우트 차단으로 실패를 재현해야 하므로 해당 컨텍스트에서만 서비스 워커를 차단(`service_workers='block'`)합니다.

## 계산 공식 (Dots 명세)

- `API 원가(USD) = (월 입력 토큰 × 입력 단가 + 월 출력 토큰 × 출력 단가) / unitTokens(기본 1,000,000)`
- `원화 = USD × 환율` (통화가 `KRW`인 항목은 환율을 다시 곱하지 않음)
- `차이 = 구독 − API` (양수면 구독이 비쌈 = API가 저렴)
- `손익분기 총 토큰 = 구독 USD × unitTokens / (입력 비율 × 입력 단가 + 출력 비율 × 출력 단가)`
  - 현재 입력/출력 비율 고정. 입력·출력이 모두 0이면 비율을 정할 수 없어 **손익분기 미정**. 단가가 0이면 손익분기 없음.
- 중간 반올림 없음. 마지막 원 단위 표시에서만 `Math.round`.

### 쉬운 모드 환산 (가정치)

```
월 입력 토큰 = 하루 질문 횟수 × 한 달 사용 일수 × 대화 길이별 질문 토큰
월 출력 토큰 = 하루 질문 횟수 × 한 달 사용 일수 × 대화 길이별 답변 토큰
```

| 대화 길이 | 질문 토큰 | 답변 토큰 |
| --- | --- | --- |
| 짧은 채팅 | ~300 | ~400 |
| 긴 글·요약 | ~1,500 | ~800 |
| 코딩·문서 작업 | ~4,000 | ~1,500 |

기본값(20회 × 25일 × 짧은 채팅) → 월 입력 150,000 · 출력 200,000 토큰. 위 수치는 **가정치**이며 실제 사용량·컨텍스트 누적에 따라 크게 달라질 수 있습니다.

### 검증 규칙 — ‘재확인 필요’ 배지 + 확정 비교 제외

`prices.json` 항목은 아래 중 하나라도 해당하면 `재확인 필요`로 표시되고 **확정 비교(판정·손익분기)에서 제외**됩니다.

- `status`가 `verified`가 아님: `unverified`(미검증), `retired`(단종), 그 외
- `verifiedAt` 누락·형식 오류, **미래 날짜**, 또는 기준일로부터 **7일 초과**(7일째는 유효, 8일째부터 무효)
- `sourceUrl` 누락 또는 `http(s)` URL 형식 오류
- `currency`가 `USD`/`KRW`가 아님
- API: `input`/`output`이 0 이상의 유한한 숫자가 아님(`null`은 0원이 아니라 오류), `cacheRead`/`cacheWrite`가 null도 숫자도 아님, `unitTokens` 오류, `datePricing` 형식 오류
- 구독: `monthlyPrice`가 0 이상의 유한한 숫자가 아님
- `provider + modelId + tier`(API) 또는 `provider + planId`(구독) **중복 ID** — 중복된 모든 행이 무효
- `prices.json` 로드 실패·스키마 오류 → 전체 ‘재확인 필요’, 확정 비교 제외

단가 `0`은 정상 가격(`$0` 표시), `null`은 미확인(`미확인` 표시)으로 구분합니다.

### `prices.json` 스키마

```json
{
  "schemaVersion": 1,
  "verifiedDateDefault": "2026-12-22",
  "notes": "USD per 1M tokens, Standard tier (short context) ...",
  "api": [{
    "provider": "google",
    "modelId": "gemini-3.8-flash",
    "displayName": "Gemini 3.8 Flash (~2026-12-31 특가)",
    "tier": "standard-paid-promo",
    "currency": "USD",
    "unitTokens": 1000000,
    "input": 0.75,
    "output": 3.75,
    "cacheRead": 0.075,
    "cacheWrite": null,
    "verifiedAt": "2026-12-22",
    "sourceUrl": "https://ai.google.dev/gemini-api/docs/pricing",
    "status": "verified",
    "note": "2027-01-01부터 입력 $1.50 / 출력 $7.50 / 캐시 읽기 $0.15 인상 예정 ...",
    "datePricing": [
      { "id": "promo", "label": "2026-12-31까지 특가", "until": "2026-12-31", "input": 0.75, "output": 3.75, "cacheRead": 0.075, "cacheWrite": null },
      { "id": "regular", "label": "2027-01-01부터 정상가", "from": "2027-01-01", "input": 1.5, "output": 7.5, "cacheRead": 0.15, "cacheWrite": null }
    ]
  }],
  "subscriptions": [{
    "provider": "anthropic",
    "planId": "claude-pro",
    "displayName": "Claude Pro (월 결제)",
    "currency": "USD",
    "monthlyPrice": 20,
    "verifiedAt": "2026-12-22",
    "sourceUrl": "https://claude.com/pricing",
    "status": "verified",
    "note": "연간 결제 시 월 $17 ($200 선결제)"
  }]
}
```

- `datePricing`이 있는 모델은 선택 시 **기준일 단가 토글**이 나타납니다. `state.priceBasis = 'auto'`면 오늘 날짜(`?today=` 기준)로 `until`/`from`에 맞는 구간이 자동 선택됩니다.
- `note`가 있는 모델은 선택 시 선택 상자 아래 노란 메모 상자에 눈에 띄게 표시됩니다(예: `gemini-3.8-flash`).
- 현재 `status: "unverified"`인 항목은 없습니다(API 13 + 구독 10 = 23/23 검증, 2026-12-30).

### 운영 규칙 (가격 갱신)

1. **주 1회(7일 이내)** 공식 가격표에서 단가를 확인하고 `verifiedAt`·`sourceUrl`·`status`를 갱신합니다.
2. 7일이 지나면 앱이 자동으로 해당 가격을 `재확인 필요`로 바꾸고 확정 비교에서 제외합니다(코드 수정 불필요).
3. 가격을 확인하지 못했거나 공식 출처가 불명확하면 `status: "unverified"` 또는 `retired`로 둡니다.
4. 공식 가격표와 다른 제3자 집계만 있는 플랜은 `unverified` + `note`에 근거를 적습니다.
5. 서비스 워커 캐시는 `prices.json`에 대해 네트워크 우선이므로 가격 갱신이 캐시에 막히지 않습니다. 앱 셸을 바꿨을 때는 `sw.js`의 `CACHE_NAME`을 올리세요.

## 화면 구성 · 카피 (v2)

- `<title>`: `LLM API 요금 계산기 | ChatGPT·Claude·Gemini 구독 vs API, 내 사용량으론 뭐가 쌀까?`
- H1: `내 사용량으론, 구독이 쌀까 API가 쌀까?` / 보조문구: `한 달에 쓰는 토큰량을 넣으면 모델별 예상 비용을 원화로 바로 계산해요.`
- 입력 상단 탭: `💬 대화량으로 계산 (쉬운 모드)`(기본) / `🔢 토큰 직접 입력`
- 쉬운 모드: 하루 질문 횟수(0~200, 기본 20) · 한 달 사용 일수(1~31, 기본 25) · 보통 대화 길이 3종 · 월 예상 입력/출력 미리보기 · `토큰 직접 입력으로 넘겨서 미세 조정` 버튼 · 가정치 고지(1줄)
- 토큰 직접 입력: 빠른 프리셋 3개(가벼운 개인 3M/0.5M · 매일 코딩 30M/5M · 헤비 에이전트 150M/20M), 월 입력 토큰, **월 과금 출력 토큰 (추론 포함 시 합산)**(각각 `M (백만)` / `개` 토글)
- 공통: 환율(원/달러, 자동 갱신·직접 수정 가능, 아래 ‘환율’ 참고), API 모델 선택(+ 기준일 단가 토글), 비교할 구독 플랜
- 입력 영역 아래: **모든 요청이 Short / 100,000토큰 이하 가정** 배너 · `내 토큰 사용량 어디서 보나요?` 접이식 가이드
- 결과: 예상 API 비용(원·달러), 구독 플랜(원·달러), 차이(구독−API), 손익분기 총 토큰, 판정 문구, 적용 단가(기준일 단가 토글 사용 시)
- 결과 하단 고지: 별도 청구·동일 사용량 가정 / 검증일·공식 출처·`재확인 필요` 제외 / **Short/100,000토큰 이하 가정** / **구독 API 크레딧 차감 전 비교** / v2 텍스트 일반 과금만(추론 토큰은 과금 시 출력 토큰에 합산)
- 모델별 비교표: API 13개 모델의 입력·출력·캐시 단가, 내 사용량 월 비용, 검증일, 출처 링크, 상태 배지 + 구독 10개 플랜 표
- FAQ 5개(‘내 토큰 사용량 어디서 보나요?’ 포함), 하단 자료팩 관심 클릭 섹션

## GA4 이벤트 훅

`app.js` 상단 `const GA4_ID = "";` — 비어 있으면 외부 스크립트를 불러오지 않고 이벤트만 `window.dataLayer`와 `window.LLMCalc.events`에 기록합니다. ID를 넣으면 gtag가 자동 로드됩니다.

| 이벤트 | 발생 시점 | 주요 파라미터 |
| --- | --- | --- |
| `calc_run` | 유효한 입력으로 계산이 갱신될 때(같은 입력 중복 제외) | `mode`, `model`, `plan`, `input_tokens`, `output_tokens`, `fx_rate`, `api_usd`, `sub_usd`, `confirmed`, `price_basis` |
| `compare_switch` | 모델·구독 플랜·프리셋·입력 모드/기준일 단가 변경 | `type`(model/plan/preset/mode/price_basis), `value`, `model`, `plan` |
| `source_click` | 비교표·결과의 공식 가격표 출처 링크 클릭 | `url`, `kind`(api/sub), `key`, `placement` |
| `pack_interest_click` | 자료팩 관심 버튼 클릭 | `source`, `first_click` |

## 테스트 매핑 (`tests/verify.py`, 19개)

| # | 테스트 | 구현 |
| --- | --- | --- |
| ① | 0/0 → 0원, 손익분기 비율 미정 | `t1` |
| ② | 1M 입력+0.2M 출력(가상 $2/$10) → $4, 환율 1,400 → 5,600원 | `t2` |
| ③ | 구독 $20, ② 비율 고정 → 총 6M 토큰 손익분기 | `t3` |
| ④ | 음수·빈칸·NaN·무한대·환율≤0 차단 | `t4` |
| ⑤ | 소수 토큰 개수 입력 차단, M 입력 정확 변환 | `t5` |
| ⑥ | 단가 0/null 구별, 다른 통화(KRW 구독 환율 중복 금지) | `t6` |
| ⑦ | 모델 변경·중복 ID·단종(retired)·미검증(unverified) | `t7` |
| ⑧ | 검증일 7일 경계(7일째 유효/8일째 무효)·미래 날짜·출처 누락 | `t8` |
| ⑨ | 모바일 390px·데스크톱 1280px 계산·비교 고지·관심 클릭 + 스크린샷 | `t9` |
| ⑩ | (보너스) prices.json 로드 실패 → 재확인 필요·확정 비교 제외 | `t10` |
| ⑪ | (보너스) 실데이터 무결성(13/10)·메타/카피 계약·GA4 훅·프리셋·환율 | `t11` |
| ⑫ | (v2) 쉬운 모드 대화량 환산 정확도·기본 탭·탭 전환·토큰으로 미세 조정 | `t12` |
| ⑬ | (v2) 내 토큰 사용량 가이드 렌더링·접이식·FAQ 연결 | `t13` |
| ⑭ | (v2) Gemini 3.8 Flash 기준일 토글(특가↔정상가)·날짜 기본값·datePricing 검증 | `t14` |
| ⑮ | (v2) 팀 검수 4건 문구(Short/100,000토큰·출력 라벨·구독 API 크레딧 차감 전) | `t15` |
| ⑯ | (v2) PWA manifest·아이콘·서비스 워커 등록 오류 0·`_headers` | `t16` |
| ⑰ | (v2) v2 UI 모바일 390·데스크톱 1280 가로 스크롤 0 | `t17` |
| ⑱ | (v2-4) 환율 자동 갱신·폴백·직접 입력 우선·SW 비캐시 | `t18` |
| ⑲ | (v2-6) canonical·og:url·sitemap(13 URL)·robots·서브페이지 6장·GSC 인증 파일·푸터 허브 링크 | `t19` |
| ⑳ | (v2-12) Numsmith 3대 무기 — 요약표 EN/KO/JA·임베드 위젯·검증 배지·변경 이력 | `t20` |

⑨~⑪은 v1 검증을 유지하되, v2에서 기본 탭이 쉬운 모드로 바뀐 만큼 토큰 입력 검증 전에 `#tabTokens`로 전환합니다.

## 배포 (GitHub Pages) — 2026-12-22 v2 배포

- 정적 파일만으로 동작합니다(빌드 단계 없음).
- **Pages가 서빙하는 원본은 `gh-pages` 브랜치(루트)** 입니다. `main`과 `gh-pages`를 항상 같은 커밋으로 맞춥니다.
- **수정 반영 방법:** `main`을 고친 뒤 `git push origin main:gh-pages`로 두 브랜치를 같게 유지합니다. (`main`만 고치면 라이브에 반영되지 않음)
- Pages는 `Deploy from a branch` · `gh-pages` · `/ (root)` 설정으로 동작합니다. v1 때 Pages API가 Claude Code 프록시에서 403으로 막혀 `gh-pages` 브랜치 푸시로 활성화했습니다.
- Pickle의 `@supanu-a` GitHub 연결은 읽기 전용(Code 쓰기 권한 없음)이라 직접 `git push`/`gh repo create`는 하지 않고, 배포는 Claude Code(`https://claude.ai/code`) 클라우드 세션에서 진행합니다.
- 기존 `supanu-a/whiriny-site`, `supanu-a/ai-study-note` 저장소와는 무관하며 건드리지 않습니다.

## Cloudflare Pages 무료 이전 (GitHub 연결) — 3줄 가이드

1. Cloudflare 대시보드 → **Workers & Pages** → **Create** → **Pages** → **Connect to Git** → `supanu-a/llm-cost-calculator` 저장소 선택
2. 빌드 설정: Framework preset **None** · **Build command 없음(비움)** · **Build output directory `/`** (루트)
3. **Save and Deploy** → `https://<프로젝트명>.pages.dev` 생성. `_headers`의 보안·캐시 헤더와 PWA(상대경로 `start_url: "./"`)가 루트 경로에서 그대로 동작합니다.

> 실제 Cloudflare 계정 연결·승인은 찬우님 몫이며, 이 저장소에는 이전 준비 파일(`_headers`, 상대경로 PWA)만 포함되어 있습니다.

## PWA · 서비스 워커

- `manifest.json`: `name: LLM API 요금 계산기`, `short_name: LLM 계산기`, `display: standalone`, `theme_color: #2563eb`, `background_color: #ffffff`, `start_url: "./"`, `scope: "./"` — GitHub Pages 하위 경로(`/llm-cost-calculator/`)와 Cloudflare Pages 루트(`/`) 모두에서 동작합니다.
- 아이콘: `icons/icon-192.png`·`icon-512.png`(any), `icon-maskable-192.png`·`icon-maskable-512.png`(maskable), `apple-touch-icon.png`(180×180).
- `sw.js`: 설치 시 `index.html`, `styles.css`, `app.js`, `manifest.json`, 아이콘을 사전 캐시. 페이지 이동은 네트워크 우선이고 오프라인이면 문서별 캐시 → 앱 셸(`/`) → 캐시에 없는 문서(`/privacy` 등)에는 `index.html` 계산기를 대신 보여 주지 않고 간결한 오프라인 안내(HTTP 503)를 돌려줍니다. **`prices.json`은 네트워크 우선(최신 가격 반영)으로 성공 시 캐시를 갱신하고, 네트워크 실패 시에만 캐시 폴백**합니다. `CACHE_NAME`(현재 `llm-calc-v2-12`)을 올리면 이 앱의 이전 캐시(`llm-calc-` 접두사)만 정리해 같은 origin의 다른 앱 캐시는 보존합니다. `app.js`의 `SW_CACHE_HINT`도 같은 값으로 맞추세요. 외부 도메인 요청은 캐시하지 않습니다.
- 앱 셸을 수정한 뒤 배포하면 방문자의 서비스 워커가 백그라운드에서 새 버전을 받아 `skipWaiting` + `clients.claim`으로 갱신하고, 열려 있던 화면은 한 번만 새로고침합니다(첫 방문 제외).

## 환율

- 앱을 열면 `https://api.frankfurter.dev/v1/latest?from=USD&to=KRW`(ECB 기준, 키 없음)를 조회합니다. 제한 시간은 4.5초입니다. `.app` 주소는 CORS 헤더 없는 301이라 쓰지 않습니다.
- 성공값은 `localStorage`의 `llmcalc.fx`에 `{rate, date, fetchedAt}`로 저장합니다.
- 폴백 순서: 마지막 저장값 → 1,400원/USD. 사용자가 직접 입력한 값은 덮어쓰지 않습니다.
- 조회 시 방문자의 브라우저가 외부 서비스(Frankfurter)에 직접 접속합니다.

## 한계 · 고지

- 구독과 API는 **별도 청구 상품**입니다. 이 계산기는 기능·한도·사용량이 같다고 가정한 **단순 가격 비교**입니다.
- 모든 요청이 **Short** 구간이라고 가정합니다. Short 기준은 OpenAI가 요청당 입력 272,000토큰 이하(캐시 포함), Claude Haiku 5.5가 요청당 프롬프트 100,000토큰 이하이며, 이를 넘는 Long 요청은 그 요청 전체에 별도 단가가 적용됩니다.
- **구독 API 크레딧 차감 전 비교**입니다(예: Claude Max 월 $100, Claude Ultra 월 $200 API 크레딧은 차감하지 않음).
- v2는 **텍스트 일반 과금만** 계산합니다. 캐시·배치·도구 호출·세금은 제외합니다. 추론 토큰이 과금되는 모델은 ‘월 과금 출력 토큰 (추론 포함 시 합산)’에 합산해 입력해 주세요.
- 표시 단가는 미국 달러(USD) 정가, Standard tier(짧은 컨텍스트) 기준이며 실제 청구액과 다를 수 있습니다.
- 쉬운 모드의 대화 길이별 토큰 수는 **가정치**이며 실제 사용량·컨텍스트 누적에 따라 크게 달라질 수 있습니다.
- 자료팩 버튼은 **관심 여부만** 기록합니다(결제·이메일 수집 없음).
