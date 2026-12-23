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
| v2-7 | 2026-12-24 | (이 커밋) | 쉬운 모드 오류 문구 조사 수정(‘횟수를/횟수는’, ‘일수를/일수는’), 비교표 캡션 날짜를 데이터 검증일로 자동 표시, 가격 데이터 검증 테스트(`tests/prices-data-test.js`) 추가, `CACHE_NAME = llm-calc-v2-7` | 데이터 테스트 464/464 PASS · 브라우저 테스트 미실행(환경에서 브라우저 다운로드 차단) |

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
- 2026-12-30까지 `prices.json` 재검증
- v3 다국어 빌드 + 애드센스 필수 페이지(소개·개인정보처리방침·문의)

## 참여
파누(총괄) · Dots(스키마·테스트) · 뮤지(UX·카피·SEO) · Gem(체크리스트) · Claude(구현·배포)
