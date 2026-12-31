# LLM 요금 계산기 — 결정·검수 기록

## 한눈에
구독제(월 정액)와 API 종량제 중 내 사용량에선 어느 쪽이 싼지 계산하는 정적 웹툴.
대표 주소: https://llm-cost-calculator-9bv.pages.dev/
병존 주소(GitHub Pages): https://supanu-a.github.io/llm-cost-calculator/

## 버전 이력
| 버전 | 날짜(KST) | 커밋 | 내용 | 검증 |
| --- | --- | --- | --- | --- |
| v1 | 2026-12-22 | `9b376cd9` | 첫 배포. API 13개·구독 10개 단가, 손익분기 계산, 테스트 11/11 | 라이브 HTTP 200 |
| v2 | 2026-12-22 | `c0f61984` | 대화량으로 계산(쉬운 모드) 기본 탭, 토큰 확인 가이드, 팀 검수 4건, PWA(manifest·icons·sw), Cloudflare Pages 준비(`_headers`) | 17/17 PASS |
| v2-2 | 2026-12-22 | `72806236` | 화면에 새던 내부 문구(`prices.json`, `v2는`) 제거, `CACHE_NAME = llm-calc-v2-2` | 17/17 PASS |
| v2-4 | 2026-12-23 | `35c4a04f` | 환율 자동 갱신(Frankfurter), 저장값·기본값 폴백, 직접 입력 우선, `llm-calc-` 캐시만 정리, 새 버전 적용 시 1회 새로고침, `CACHE_NAME = llm-calc-v2-4` | 18/18 PASS (모의 응답) |
| v2-5 | 2026-12-23 | `295db727` | ChatGPT 구독 3건 검증 완료(가격 검증 23/23), FAQ 2열 높이 버그 수정, `CACHE_NAME = llm-calc-v2-5` | 18/18 PASS |
| v2-6 | 2026-12-23 | `7ea79d20` | 대표 주소를 Cloudflare Pages로 통일(canonical·og:url·robots·sitemap), 푸터 허브 링크, `CACHE_NAME = llm-calc-v2-6` | 19/19 PASS |
| v2-7 | 2026-12-24 | `9f49a33` | 쉬운 모드 오류 문구 조사 수정(‘횟수를/횟수는’, ‘일수를/일수는’), 비교표 캡션 날짜를 데이터 검증일로 자동 표시, 가격 데이터 검증 테스트(`tests/prices-data-test.js`) 추가, `CACHE_NAME = llm-calc-v2-7` | 데이터 테스트 464/464 PASS · 브라우저 테스트 미실행(환경에서 브라우저 다운로드 차단) |
| v2-8 | 2026-12-24 | (이 커밋) | 점검 문구 5건 수정(`100k`→`100,000토큰`, `input/output/cacheRead` 한글화, 띄어쓰기 2곳, 비교표의 `tier`·`modelId`·`planId` 노출 제거), `CACHE_NAME = llm-calc-v2-8` | `verify.py` 19/19 · 데이터 테스트 471/471 PASS |
| v2-9 | 2026-12-27 | (이 커밋) | PC(≥1024px) 레이아웃 통일: `.wrap` 1280px·헤더 풀폭 sticky 56px·`.calc-grid` `minmax(0,1fr) 476px`(gap 20)·`.result-panel` `sticky top:68px; max-height:calc(100vh - 80px); overflow-y:auto`. 모바일(<1024) 무변경, 로직·prices.json 무변경, `CACHE_NAME = llm-calc-v2-9` | `verify.py` 19/19 · 데이터 테스트 475/475 PASS |
| v2-11 | 2026-12-28 | `51fdc4a` (작업 브랜치) | Dots 교차 검증 보완: SW 오프라인 문서 폴백 분리(문서별 캐시→앱 셸→미캐시 문서 503 안내, `index.html` 무조건 폴백 제거)·`llm-calc-` 접두사 캐시 필터 확인, `CACHE_NAME = llm-calc-v2-11` | `verify.py` 19/19 |
| v2-12 | 2026-12-29 | (이 커밋) | Numsmith 3대 무기 병합: `/tables/token-cost-matrix/`(KO·EN·JA), `/embed/`+`/embed/widget/`, `/changelog/`, 검증 배지, 결과 하단 Embed 박스, `_headers` `/embed/widget/*` 프레이밍 허용(detach)·v2-11 Dots 오프라인 문서 폴백 유지, `CACHE_NAME = llm-calc-v2-12` | `verify.py` 20/20 ×2 · 데이터 테스트·`predeploy_check` ×2 |
| v2-12 Dots 보완 | 2026-12-29 | (작업 브랜치 `audit/dots-polish-2026-12-29`, 배포 전) | 요약표 3장 `<caption>`(시각 숨김)·행 헤더 `th scope="row"`·열 헤더 `scope="col"`·100M 총량 안내 1문장, `/embed/widget/` `X-Robots-Tag: noindex` + `sitemap.xml` 제외(13 URL) | `verify.py` 20/20 ×2 · 데이터 테스트 475/475 · `predeploy_check` 84/0/0 ×2 · `site_verify` 9/9 ×2 (`--allow-missing-from-sitemap embed/widget/index.html`) |
| v2-13 | 2026-12-30 | (이 커밋) | 검증일 갱신: `prices.json` `verifiedDateDefault` 1 + `verifiedAt` 23 + ChatGPT 메모 3 = 27줄만 `2026-12-24` → `2026-12-30`(가격값 0줄, 23/23 변동 없음). 동반 갱신: `index.html` 배지, 정적 서브페이지 12장(검증일 2026-12-30 · 다음 재확인 2027-01-06, Gemini 3.8 Flash 특가 종료일 2026-12-31 유지), `changelog` 2026-12-30 행, `tests/verify.py` 기대값, `CLAUDE.md` 7일 규칙 문구. `CACHE_NAME`·`SW_CACHE_HINT = llm-calc-v2-13` | 데이터 테스트 · `predeploy_check` |
| v2-16 | 2026-12-31 | (작업 브랜치 `fix/a11y-v2-16`, 배포 전) | v2-15(`bc3c75c`)와 병합 + 접근성(Impeccable detect): `index.html` 11.5px 글자 → 12px, `.btn-primary` 그라데이션 시작색 `#3b82f6`→`#2563eb`(흰 글자 대비 3.7→5.2:1), `styles.css` 작은 글자 5곳 → `0.75rem`. 이미 배포된 v2-14·v2-15와 번호가 겹쳐 v2-16으로 올림. 캐시 `llm-calc-v2-16`. | `prices-data-test` 475 PASS · `verify.py` 20/20(⑯은 오프라인 안내 문서에서 Chrome이 자동 요청하는 `/favicon.ico` 504만 제외하도록 테스트 보정, 서비스 코드 변경 없음) · 배포 전 점검 82 통과·0 실패 · 로컬 detect 11.5px 경고 0건 |
| v2-17 | 2026-12-31 | (작업 브랜치 `impeccable/design-pass`, 배포 전) | 디자인 정리(Impeccable critique→layout→bolder→polish): 결과를 차콜 면으로 세우고 API·구독 금액 막대 추가(표시된 금액의 비율만 사용), 상자·알약 제거, 글자 13px 이상·터치 44px 이상, 하위 페이지 12장은 `pages.css`로 첫 화면과 같은 톤. 가격·계산·메타 무변경. `CACHE_NAME` llm-calc-v2-17. 브라우저 테스트 20/20 |
| 가격 재검증 | 2026-12-24 | (이 커밋) | 23건 모두 공식 페이지로 재확인, 값 변동 없음. `verifiedAt`·`verifiedDateDefault` = 2026-12-24(2026-12-31까지 유효). Google 캐시 읽기 4건(Carbon $0.20 · Neon $0.15 · Hydrogen $0.075 · 3.5 Flash-Lite $0.03) 공식값으로 채움(참고값, 계산 미반영) | 데이터 테스트 475/475 PASS |

## v2-4 변경 내용
- 앱을 열면 USD→KRW 환율을 비동기로 조회(제한 4.5초)해 입력칸과 계산을 갱신하고, 입력칸 아래에 환율과 기준일을 표시.
- 주소는 `https://api.frankfurter.dev/v1/latest?from=USD&to=KRW`. `.app` 주소는 CORS 헤더 없는 301이라 브라우저에서 실패.
- 성공값은 `localStorage`의 `llmcalc.fx`에 `{rate, date, fetchedAt}`로 저장.
- 서비스 워커는 외부 도메인 요청을 가로채지 않으며, 이전 캐시는 `llm-calc-` 접두사만 삭제.
- 테스트 정비: 검증일 경계 테스트(⑧)의 날짜 고정, 테스트 중 실제 환율 요청 차단.

## v2-5 변경 내용
- ChatGPT Go·Plus·Pro를 https://chatgpt.com/pricing/ 기준(2026-12-23 확인)으로 `verified` 처리. 금액과 표시 이름은 그대로.
- 가격 검증 현황: API 13/13 + 구독 10/10 = 23/23.
- FAQ 2열에서 한 칸을 펼쳐도 옆 칸이 늘어나지 않도록 `.faq-list`에 `align-items: start` 추가.

## v2-6 변경 내용
- 대표 주소는 https://llm-cost-calculator-9bv.pages.dev/. `canonical`과 `og:url`이 이 주소를 가리킴.
- GitHub Pages는 삭제·리다이렉트 없이 병존.
- `robots.txt`, `sitemap.xml`(URL 1개) 추가.
- 푸터에 ‘다른 계산기 보기’(https://tools-123.pages.dev, 새 탭, `noopener noreferrer`) 추가.
- Cloudflare Pages는 GitHub 푸시에 자동 재배포됨(v2-5에서 확인).

## v2-7 변경 내용
- 쉬운 모드 입력 오류 문구가 받침에 맞는 조사를 쓰도록 수정(‘하루 질문 횟수를 입력해 주세요.’ 등).
- 비교표 캡션의 하드코딩 날짜(2026-12-22)를 없애고 `prices.json` 검증일을 표시.
- 가격 값은 바꾸지 않음. 점검 기록은 `docs/audit-2026-12-24.md`.

## v2-8 변경 내용
- `prices.json`은 **가격값을 바꾸지 않고 표시 문구만** 고쳤다.
  - `Claude Haiku 5.5 (<=100k)` → `Claude Haiku 5.5 (100,000토큰 이하)` (본문 고지 두 곳도 `100,000토큰 이하`로 통일)
  - Gemini 3.8 Flash 메모 `input $1.50 / output $7.50 / cacheRead $0.15` → `입력 $1.50 / 출력 $7.50 / 캐시 읽기 $0.15`
  - `Claude Pro (월결제)` → `Claude Pro (월 결제)`, 자료팩 버튼 `알려주세요` → `알려 주세요`
- 비교표에서 내부 ID를 화면에 노출하지 않는다. API 모델 줄은 `OpenAI · 표준 · 요청당 272,000토큰 이하` 같은 사람 읽는 라벨(`tierLabel`), 구독 줄은 `planId` 줄을 뺐다. `tier`·`modelId`·`planId` 값은 검증·테스트용으로 `prices.json`과 `data-*` 속성에 그대로 둔다.
- 비교표 안내의 `Standard tier` → `표준 구간`.
- `CACHE_NAME`·`SW_CACHE_HINT`를 `llm-calc-v2-8`로 올려 서비스 워커가 새 앱 셸을 받게 했다.
- 테스트: `tests/prices-data-test.js` C10·C12 갱신 + H8~H14(문구·ID 비노출) 추가, `tests/verify.py` ⑮ 고지 문구·⑯ 캐시 이름 갱신 + ⑪ 화면 비노출 검사 추가.

## v2-9 변경 내용
- `@media (min-width: 1024px)` 블록을 `styles.css` 맨 끝에 추가: 6·7·8호 통일 기준(`--wrap: 1280px`, 헤더 풀폭 sticky, 2단 `minmax(0,1fr) 476px` gap 20px, 우측 `.result-panel` sticky `top: 68px` + `max-height: calc(100vh - 80px)` + `overflow-y: auto`).
- 모바일(<1024px) 규칙은 손대지 않았다.
- `CACHE_NAME`·`SW_CACHE_HINT`를 `llm-calc-v2-9`로 올렸다.

## 정한 것
- **가격 데이터**는 `prices.json`에 분리, 검증일을 함께 기록. OpenAI·Anthropic·Google 공식 문서에서 2026-12-22 조회.
  - API 13종: gpt-6.3-astra 등 4 / claude-fable-5-2 등 4 / gemini-4-carbon 등 5
  - 구독 10종: Claude Pro·Max·Ultra, Google AI Plus·Pro·Ultra 5x·Ultra 20x, ChatGPT Go·Plus·Pro
  - **ChatGPT 구독 3종(Go/Plus/Pro)** 은 2026-12-23 공식 요금 페이지 확인으로 `verified`. 전체 23/23 검증 완료
- **검증일(2026-12-23)에서 7일이 지나면**(2026-12-31부터) 자동으로 `재확인 필요` 배지로 바꿔 표시한다. 그 전에 `prices.json`을 갱신하는 것이 후속 과제.
- **유료 전환 없음** — 한도 초과 시 멈춘다는 원칙. 결제 연동 없음.
- **광고 심사 대비**: AI 티 나는 부연 설명 금지, 화면에서 내부 파일명·버전 문구 노출 금지.
- **Cloudflare Pages**가 무료·대역폭 무제한·광고/제휴 허용으로 가장 안전한 배포처. 실제 이전은 찬우님 계정 연결 후.
- **환율**: Frankfurter 무료 API(ECB 기준, 키 없음)로 자동 갱신. 실패하면 마지막 저장값, 저장값도 없으면 1,400원/USD. 사용자가 직접 입력한 값이 항상 우선.
- **다국어(i18n)**: v3에서 언어별 정적 빌드로 진행 예정(원본 JSON, 배포 HTML).
- **PWA**: 오프라인 캐시 `sw.js`, 홈 화면 설치 지원.

## 남은 일
- 2026-12-30까지 `prices.json` 재검증 (12-31부터 23건 모두 ‘재확인 필요’)
- (선택) `og:image` 1장, v3 다국어 정적 빌드
- v3 다국어 빌드 + 애드센스 필수 페이지(소개·개인정보처리방침·문의)

## 참여
파누(총괄) · Dots(스키마·테스트) · 뮤지(UX·카피·SEO) · Gem(체크리스트) · Claude(구현·배포)

## 2026-12-24 법적·공유 페이지 (찬우님 결정: 추천대로)
- `404.html`(없는 주소 안내, noindex)과 `privacy.html`(개인정보처리방침, 코드에서 확인한 브라우저 저장값·외부 요청만 기재, 문의는 GitHub Issues), `og-image.png`(1200×630 공유 이미지)와 `og:image` 태그, 첫 페이지 `<link rel="privacy-policy">` 추가.
- 계산 로직·기존 화면 문구는 그대로. 서비스 워커 캐시 이름은 올리지 않음(첫 페이지는 네트워크 우선이라 바로 반영).
- `ops/predeploy.json`의 `optional`을 비워 404·privacy·og:image를 필수 점검으로 올림.

## 2026-12-25 SEO Phase 2 서브페이지 6장 · GSC 인증 파일(2026-12-25 아침 GitHub 동기화)
- 라이브에 먼저 올라간(2026-12-25 07:30 KST Cloudflare Pages 직접 업로드 `59173582`) `/chatgpt-vs-api/` `/claude-vs-api/` `/gemini-vs-api/` `/token-price/` `/usage/` `/faq/` 6장과 `sitemap.xml`(7 URL, `lastmod` 2026-12-25)을 `main`·`gh-pages`에 같은 byte로 커밋했다. 화면 문구·계산 로직·서비스 워커 캐시(`llm-calc-v2-8`)는 바꾸지 않음.
- `google958add09e59c6094.html`(53B) + 같은 내용 `google958add09e59c6094.txt` + `_redirects`(GSC `.html` 주소만 `.txt`로 200 프록시 — Pages 기본 308 회피) + `_headers` 1항목 추가. Google Search Console `https://llm-cost-calculator-9bv.pages.dev/` 속성 HTML 파일 인증·`sitemap.xml` 제출용.
- 서브페이지 6장은 공유 이미지가 없다(`twitter:card` summary) → `ops/predeploy.json` `optional`에 `og:image`를 되돌려 이 항목만 경고로 둔다. 첫 페이지 `og:image`는 `tests/verify.py` ⑲에서 확인.
- `tests/verify.py` ⑲: sitemap 기대값을 7 URL·`lastmod 2026-12-25`로 갱신, 6장 200·noindex 없음·`<meta name="robots">` 없음·canonical, GSC 인증 파일 200·본문, `_redirects` 규칙 확인 추가.
- 상세: `docs/seo-phase2.md`.

## 2026-12-28 감사 TOP 10 패치 (작업 브랜치 `audit/top10-2026-12-28`, 배포 전)
- `_redirects`: 내부 작업 문서·스크립트(`/CLAUDE.md`·`/README.md`·`/docs/*`·`/ops/*`·`/tests/*`)를 첫 페이지로 302(Cloudflare Pages만 적용, GitHub Pages 사본은 그대로).
- canonical·og:url·sitemap·내부 링크를 `/privacy.html` → `/privacy`(Pages 308 회피). `sitemap.xml` lastmod 8개 모두 2026-12-28. `ops/predeploy_check.py`가 확장자 없는 주소를 로컬 파일(`privacy.html`)로 풀도록 보강.
- 서브페이지 6장·`privacy.html`에 `og:image`(1200×630, 기존 `og-image.png`)·`twitter:image` 추가, `twitter:card`를 `summary_large_image`로 통일. `ops/predeploy.json` `optional`을 비워 og:image를 필수로 되돌림.
- 스킵 링크 `#calcInput`(없는 id) → `<main id="main">` + `href="#main"`.
- 대비 4.5:1 미달 토큰 상향: `--muted #64748b → #5c6b80`(`.badge-retired` 배경 #f1f5f9 위 4.34→4.95), `--red #dc2626 → #c81e1e`(`.note-box.danger`·`.result-error` 배경 #fef2f2 위 4.41→5.24).
- `_headers`: 1호는 글꼴 파일이 없어(시스템 글꼴) `/fonts/*` 규칙 해당 없음 주석만 추가. `sw.js`는 프리캐시에 글꼴이 없어 이중 다운로드 해당 없음(앱 셸 `reload` 유지).
- `tests/verify.py` ⑲: sitemap URL `privacy`·lastmod 2026-12-28로 갱신.
- 앱 셸(`index.html`·`styles.css`)을 바꿨으므로 `CACHE_NAME`·`SW_CACHE_HINT`를 `llm-calc-v2-10`으로 올렸다(재방문자 캐시 갱신). `tests/verify.py` ⑯ 기대값도 `llm-calc-v2-10`으로 갱신.

## 2026-12-28 Dots 교차 검증 보완 (작업 브랜치 `audit/top10-2026-12-28`, 배포 전)
- `sw.js` `activate`는 `k.startsWith('llm-calc-') && k !== CACHE_NAME` 접두사 필터를 이미 쓰고 있음을 확인(같은 origin의 다른 앱 캐시 보존).
- `sw.js` 오프라인 문서 폴백 분리: 페이지 이동은 네트워크 우선 → 실패 시 문서별 캐시(`cache.put(new Request(req.url), ...)`) → 앱 셸(`/`·`/index.html`)만 사전 캐시 `index.html` → 캐시에 없는 문서(`/privacy` 등)는 계산기 대신 간결한 오프라인 안내(HTTP 503, 3개 언어). `prices.json` 오프라인 실패는 기존처럼 JSON 503 폴백.
- `CACHE_NAME = llm-calc-v2-11`, `SW_CACHE_HINT = llm-calc-v2-11`. `tests/verify.py` ⑯에 문서별 캐시(`/faq/`)·미캐시 문서 503 안내 검증 추가.

## 2026-12-29 Numsmith 3대 무기 병합 (v2-12 · `main` 머지·배포)
- **정적 요약표** `/tables/token-cost-matrix/`(KO) · `/en/tables/token-cost-matrix/`(EN) · `/ja/tables/token-cost-matrix/`(JA): `prices.json`의 13개 모델 입력·출력 비용을 100K·1M·10M·100M 토큰별로 정리. 세 언어 `hreflang`(ko/en/ja/x-default) 상호 연결, 각 페이지 BreadcrumbList·Article·FAQPage JSON-LD, 배지·출처(`#sources`)·FAQ 포함.
- **임베드**: `/embed/`(EN, 미리보기 iframe·1줄 코드·복사 버튼·프레이밍 안내) + `/embed/widget/`(EN, self-contained 경량 위젯: 입력 1M·출력 0.2M 기본 → $4.00, 최저가 모델 표시, 외부 요청 0, 입력값은 `textContent`/정규식 검증으로만 렌더). 계산기 첫 화면 결과 패널 하단에 `Embed on your site` 박스(코드 1줄 + 복사 버튼) 추가.
- **검증 배지·변경 이력**: `/changelog/`(가격 검증 상태 23/23·변경 이력 표·공식 출처·English summary). 첫 화면 상단과 새 페이지에 `최종 확인 2026-12-24 · 공식 출처 · 변경 이력` 배지.
- **`_headers`**: `/*` 뒤에 `/embed/widget/*` 블록을 두어 `! X-Frame-Options` + `Content-Security-Policy: frame-ancestors *`만 적용(다른 페이지는 `X-Frame-Options: DENY` 유지). Cloudflare Pages `_headers`는 파일 순서대로 적용되므로 순서가 중요하다.
- **`sitemap.xml`**: 14 URL(기존 8 + 6) `lastmod 2026-12-28`.
- 격리 사본 `work/numsmith-weapons-1-5-8/1-llm-cost-calculator/`(v2-10 기반)을 작업 브랜치 v2-11(Dots 보완)과 수동 병합했다. `sw.js`는 v2-11의 오프라인 문서 폴백을 유지하고 `CACHE_NAME`만 `llm-calc-v2-12`로 올렸고(양쪽 모두 v2-11을 쓰고 있어 충돌), `app.js`의 `SW_CACHE_HINT`도 `llm-calc-v2-12`로 맞췄다. `tests/verify.py`는 ⑳ Numsmith 테스트와 v2-11의 ⑯ 오프라인 문서 폴백 검증을 모두 포함한다.
- `tests/verify.py` ⑯ 기대값 갱신, ⑲ sitemap 14 URL, ⑳ Numsmith 무기 테스트 추가.
- 생성기: `work/numsmith-weapons-1-5-8/build/gen_1.py` (요약표 숫자는 `prices.json`에서 계산).

## 2026-12-29 Dots 1호 지적 보완 (작업 브랜치 `audit/dots-polish-2026-12-29`, 배포 전)
- Dots(`1587274900153045074`) 지적 반영. 라이브 CF 재배포·`main` 푸시 없음.
- **요약표 3장**(`tables/token-cost-matrix/`·`en/...`·`ja/...`): 표 2개(입력·출력)에 `<caption class="sr-only">` 추가(시각 숨김 — 화면 디자인 무변경), `<thead>` 열 헤더 5개에 `scope="col"`, 각 행 첫 칸을 `<td>` → `<th scope="row">`로 바꿈(`tbody th[scope="row"]`·`.sr-only` CSS 추가, 마지막 행 테두리 보정). 숫자·문구·가격은 무변경.
- **100M 열 오해 방지 1문장**(표 아래 small, 3개 언어): "100M 열은 1M 단가의 100배로 환산한 총량이며, 요청 하나에 1억 토큰을 넣는 단가가 아닙니다." (EN·JA 동일)
- **`/embed/widget/` 색인 제외**: `_headers`의 `/embed/widget/*` 블록에 `X-Robots-Tag: noindex` 추가 + 슬래시 없는 `/embed/widget` 블록도 추가(308 요청 경로 대비). HTML meta noindex는 쓰지 않는다(`site_verify.py` V04가 HTML 안 noindex 문자를 FAIL 처리). `sitemap.xml`에서 `/embed/widget/` URL 제거(14→13 URL), 표 3장 `lastmod` 2026-12-29. `/embed/`는 종전대로 색인·sitemap 포함.
- 앱 셸(`index.html`·`styles.css`·`app.js`) 무변경 → `CACHE_NAME`·`SW_CACHE_HINT`는 `llm-calc-v2-12` 유지(표·`_headers`는 페이지 이동이라 네트워크 우선으로 바로 반영).
- `tests/verify.py` ⑲ sitemap 13 URL·lastmod 혼합 기대값, ⑳ 행/열 헤더 `scope`·`caption`·100M 안내·`_headers` noindex·위젯 HTML noindex 없음 검증 추가.
- 검증: `site_verify.py`는 sitemap 예외를 `--allow-missing-from-sitemap embed/widget/index.html`로 명시해야 V05가 통과한다(noindex는 헤더로 보내므로 HTML 스캔은 여전히 색인 대상으로 셈).

## 2026-12-31 톤 통일 (작업 브랜치 `impeccable/unify-tone`, 배포 전)
- tools-123·4호와 같은 헤더·카드·버튼 톤(뉴트럴 바탕, 얇은 선, 카드 14px·컨트롤 10px, 먹색 버튼, 인디고 강조). 계산식·데이터·head 메타·id/data-* 무변경.
- 캐시명 `llm-calc-v2-18`. 테스트의 캐시명 기대값 갱신.
- 검증: 로직 테스트 + `tests/verify.py` 통과.
