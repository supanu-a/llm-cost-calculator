# SEO Phase 2 — 서브페이지 6장 (2026-12-25)

- 대표 주소: `https://llm-cost-calculator-9bv.pages.dev/`
- 초안 근거: `work/seo-phase2-drafts/MANIFEST.md`(같은 날 로컬 초안 — 이 저장소 밖 작업 기록). 숫자는 라이브 `prices.json`(2026-12-24 검증)과 `app.js`의 `apiCost`·`subCost`·`breakEven`·표시 형식을 복제해 만들었고, 라이브 계산기 DOM과 15개 시나리오·요금표 13/13 모델·10/10 플랜을 대조했다.
- 6장 모두 자체 완결형 `index.html`(인라인 CSS·JSON-LD, 외부 JS 0, 시스템 폰트만 사용).
- 모든 페이지: `canonical` = `og:url` = 자기 주소, breadcrumb 3단(계산기 → 도구 홈 → 페이지), 상단 `← 계산기로`(`/`), 푸터에 허브 `https://tools-123.pages.dev/`. `aggregateRating`·`review` 없음, 광고·제휴 링크 0.
- 공통 가정: 환율 1,400원/USD · 가격 검증일 2026-12-24 · 다음 재확인 2026-12-31 · 기준일 2026-12-25 · "입력값은 서버로 전송되지 않습니다".
- 공유 이미지(`og:image`)는 두지 않았다 — `twitter:card` = `summary`. 그래서 `ops/predeploy.json`의 `optional`에 `og:image`가 있다.

| 슬러그 | `<title>` | H1 | JSON-LD | FAQ(화면=LD) |
|---|---|---|---|---|
| `/chatgpt-vs-api/` | ChatGPT Plus vs API 비용 — 내 사용량이면 뭐가 쌀까 | ChatGPT Plus 구독과 API, 내 사용량이면 뭐가 쌀까? | BreadcrumbList, WebApplication, FAQPage | 5 |
| `/claude-vs-api/` | Claude Pro vs API 비용 — Sonnet·Opus 단가로 비교 | Claude Pro와 API, 어느 쪽이 쌀까? | BreadcrumbList, WebApplication, FAQPage | 5 |
| `/gemini-vs-api/` | Google AI Pro vs Gemini API — 단가 인상 전후 비교 | Google AI Pro와 Gemini API, 지금 계산하면? | BreadcrumbList, WebApplication, FAQPage | 5 |
| `/token-price/` | LLM 토큰 단가 표 — GPT·Claude·Gemini 100만 토큰 가격 | 모델별 100만 토큰 가격 | BreadcrumbList, Article, FAQPage | 5 |
| `/usage/` | 내 API 토큰 사용량 확인하는 법 — OpenAI·Claude·Gemini | 내 토큰 사용량은 어디서 보나요? | BreadcrumbList, Article, FAQPage | 5 |
| `/faq/` | LLM API 요금 계산기 자주 묻는 질문 — 가정·환율·캐시·재확인 | 자주 묻는 질문 | BreadcrumbList, FAQPage | 8 |

- `sitemap.xml`: 본체 + 6장 = 7 URL, `lastmod` 2026-12-25.
- 배포 이력: 2026-12-25 07:30 KST Cloudflare Pages 직접 업로드(`59173582-d7f8-443d-afcb-1f1e5aacbb1f`)로 먼저 라이브에 올라갔고, 2026-12-25 아침 GitHub `main`에 동기화했다(같은 파일 byte 동일). GSC 소유권 인증 파일(`google958add09e59c6094.html`)과 `_redirects`(GSC `.html` → `.txt` 200 프록시)·`_headers` 항목을 같은 커밋에 넣었다.
