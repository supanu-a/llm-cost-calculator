# LLM 요금 계산기 — 결정·검수 기록

## 한눈에
구독제(월 정액)와 API 종량제 중 내 사용량에선 어느 쪽이 싼지 계산하는 정적 웹툴.
공개 주소: https://supanu-a.github.io/llm-cost-calculator/

## 버전 이력
| 버전 | 날짜(KST) | 커밋 | 내용 | 검증 |
| --- | --- | --- | --- | --- |
| v1 | 2026-12-22 | `9b376cd9` | 첫 배포. API 13개·구독 10개 단가, 손익분기 계산, 테스트 11/11 | 라이브 HTTP 200 |
| v2 | 2026-12-22 | `c0f61984` | 대화량으로 계산(쉬운 모드) 기본 탭, 토큰 확인 가이드, 팀 검수 4건, PWA(manifest·icons·sw), Cloudflare Pages 준비(`_headers`) | 17/17 PASS |
| v2-2 | 2026-12-22 | `72806236` | 화면에 새던 내부 문구(`prices.json`, `v2는`) 제거, `CACHE_NAME = llm-calc-v2-2` | 17/17 PASS |

## 정한 것
- **가격 데이터**는 `prices.json`에 분리, 검증일을 함께 기록. OpenAI·Anthropic·Google 공식 문서에서 2026-12-22 조회.
  - API 13종: gpt-6.3-astra 등 4 / claude-fable-5-2 등 4 / gemini-4-carbon 등 5
  - 구독 10종: Claude Pro·Max·Ultra, Google AI Plus·Pro·Ultra 5x·Ultra 20x, ChatGPT Go·Plus·Pro
  - **ChatGPT 구독 3종(Go/Plus/Pro)** 은 2026-12-06 기준 `unverified` → 화면에 `재확인 필요` 표시
- **검증일이 7일(2026-12-30)을 넘기면** 자동으로 `재확인 필요` 배지로 바꿔 표시한다. 그 전에 `prices.json`을 갱신하는 것이 후속 과제.
- **유료 전환 없음** — 한도 초과 시 멈춘다는 원칙. 결제 연동 없음.
- **광고 심사 대비**: AI 티 나는 부연 설명 금지, 화면에서 내부 파일명·버전 문구 노출 금지.
- **Cloudflare Pages**가 무료·대역폭 무제한·광고/제휴 허용으로 가장 안전한 배포처. 실제 이전은 찬우님 계정 연결 후.
- **환율**: 기본 1,400원/USD 고정. Frankfurter 무료 API(ECB 기준) 연동하여 실패 시 저장값 폴백 예정 — 아직 미구현.
- **다국어(i18n)**: v3에서 언어별 정적 빌드로 진행 예정(원본 JSON, 배포 HTML).
- **PWA**: 오프라인 캐시 `sw.js`, 홈 화면 설치 지원.

## 남은 일
- 2026-12-30 전 `prices.json` 갱신
- Cloudflare Pages 이전 + Frankfurter 실환율 연동
- v3 다국어 빌드 + 애드센스 필수 페이지(소개·개인정보처리방침·문의)

## 참여
파누(총괄) · Dots(스키마·테스트) · 뮤지(UX·카피·SEO) · Gem(체크리스트) · Claude(구현·배포)
