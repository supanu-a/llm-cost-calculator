# 💰 LLM API 요금 계산기 (llm-cost-calculator)

한국어 **LLM API·구독 플랜 손익분기 계산기** 정적 웹앱입니다.
월 입력·출력 토큰과 환율을 넣으면 모델별 예상 API 비용을 원화로 계산하고, 구독 플랜 가격과 **같은 사용량 가정**으로 비교합니다. 가격 데이터는 UI와 완전히 분리된 `prices.json`에서 불러오며, 검증일·공식 출처를 함께 표시합니다.

- 라이브: https://supanu-a.github.io/llm-cost-calculator/
- 저장소: `supanu-a/llm-cost-calculator` (공개, GitHub Pages 활성 — **배포 원본: `gh-pages` 브랜치**)
- 데이터 기준일: **2026-12-22** (`prices.json`의 `verifiedDateDefault`, 모델별 `verifiedAt`)

## 파일 구성

| 파일 | 설명 |
| --- | --- |
| `index.html` | 정적 페이지 (SEO 메타, 입력/결과/비교표/FAQ/자료팩 관심 클릭) |
| `styles.css` | 화이트·슬레이트·블루 핀테크/개발자 툴 스타일. 모바일 우선(390px 가로 스크롤 없음), 980px 이상 2컬럼 |
| `app.js` | 파싱·검증·계산·렌더링, GA4 이벤트 훅, 테스트용 `window.LLMCalc` API |
| `prices.json` | 가격 데이터 (API 13개 모델 + 구독 10개 플랜, 2026-12-22 기준) |
| `tests/verify.py` | Dots 필수 테스트 9개 + 보너스 2개 자동 검증 (Playwright, Python) |
| `tests/last-run.json` | 마지막 테스트 실행 리포트 (테스트가 생성) |
| `README.md` | 이 문서 |

## 로컬 실행

```bash
# 저장소 루트(또는 로컬 작업 폴더 work/llm-calc)에서
python3 -m http.server 8000
# 브라우저에서 http://127.0.0.1:8000/ 열기
```

`prices.json`은 `fetch('./prices.json')`로 불러오므로 `file://`이 아니라 **HTTP 서버**로 열어야 합니다.

### 테스트 (Dots 필수 9개 + 보너스 2개)

```bash
python3 tests/verify.py            # 저장소 루트 기준
# 로컬 작업 폴더에서는: python3 work/llm-calc/tests/verify.py
```

- 로컬 정적 서버를 임의 포트로 띄우고 headless Chromium(Playwright)으로 검사합니다.
- 스크린샷: `downloads/llm-cost-calculator/screenshots/` (환경변수 `SCREENSHOT_DIR`로 변경 가능)
- 상세 리포트: `tests/last-run.json` (저장소 루트 기준, 로컬에서는 `work/llm-calc/tests/last-run.json`)
- 이 환경의 chromium은 시스템에 `libnspr4` 등이 없어 `tmp/chromedeps/root/usr/lib/x86_64-linux-gnu`를 `LD_LIBRARY_PATH`에 자동으로 붙입니다(스크립트 내 처리). 다른 환경에서는 일반 Playwright 설치(`python3 -m playwright install chromium`) 후 그대로 실행하면 됩니다.
- 테스트 날짜는 `?today=YYYY-MM-DD` 쿼리 또는 `window.LLMCalc.setToday('YYYY-MM-DD')`로 고정할 수 있습니다(기본은 Asia/Seoul 오늘).

## 계산 공식 (Dots 명세)

- `API 원가(USD) = (월 입력 토큰 × 입력 단가 + 월 출력 토큰 × 출력 단가) / unitTokens(기본 1,000,000)`
- `원화 = USD × 환율` (통화가 `KRW`인 항목은 환율을 다시 곱하지 않음)
- `차이 = 구독 − API` (양수면 구독이 비쌈 = API가 저렴)
- `손익분기 총 토큰 = 구독 USD × unitTokens / (입력 비율 × 입력 단가 + 출력 비율 × 출력 단가)`
  - 현재 입력/출력 비율 고정. 입력·출력이 모두 0이면 비율을 정할 수 없어 **손익분기 미정**. 단가가 0이면 손익분기 없음.
- 중간 반올림 없음. 마지막 원 단위 표시에서만 `Math.round`.

### 검증 규칙 — ‘재확인 필요’ 배지 + 확정 비교 제외

`prices.json` 항목은 아래 중 하나라도 해당하면 `재확인 필요`로 표시되고 **확정 비교(판정·손익분기)에서 제외**됩니다.

- `status`가 `verified`가 아님: `unverified`(미검증), `retired`(단종), 그 외
- `verifiedAt` 누락·형식 오류, **미래 날짜**, 또는 기준일로부터 **7일 초과**(7일째는 유효, 8일째부터 무효)
- `sourceUrl` 누락 또는 `http(s)` URL 형식 오류
- `currency`가 `USD`/`KRW`가 아님
- API: `input`/`output`이 0 이상의 유한한 숫자가 아님(`null`은 0원이 아니라 오류), `cacheRead`/`cacheWrite`가 null도 숫자도 아님, `unitTokens` 오류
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
    "provider": "anthropic",
    "modelId": "claude-sonnet-5-6",
    "displayName": "Claude Sonnet 5.6",
    "tier": "standard-global",
    "currency": "USD",
    "unitTokens": 1000000,
    "input": 2.0,
    "output": 10.0,
    "cacheRead": 0.1,
    "cacheWrite": 2.5,
    "verifiedAt": "2026-12-22",
    "sourceUrl": "https://platform.claude.com/docs/en/about-claude/pricing",
    "status": "verified",
    "note": "선택: 가격 변동 예정 등 눈에 띄게 표시할 메모"
  }],
  "subscriptions": [{
    "provider": "anthropic",
    "planId": "claude-pro",
    "displayName": "Claude Pro (월결제)",
    "currency": "USD",
    "monthlyPrice": 20,
    "verifiedAt": "2026-12-22",
    "sourceUrl": "https://claude.com/pricing",
    "status": "verified",
    "note": "선택"
  }]
}
```

- `note`가 있는 모델은 선택 시 선택 상자 아래 노란 메모 상자에 눈에 띄게 표시됩니다(예: `gemini-3.8-flash` — 2027-01-01부터 input $1.50 / output $7.50 / cacheRead $0.15 인상 예정). 비교표에도 `⚠ 메모`로 표시됩니다.
- 현재 `status: "unverified"`인 항목: ChatGPT Go / Plus / Pro(시작가) — 2026-12-06 확인본(재확인 필요).

### 운영 규칙 (가격 갱신)

1. **주 1회(7일 이내)** 공식 가격표에서 단가를 확인하고 `verifiedAt`·`sourceUrl`·`status`를 갱신합니다.
2. 7일이 지나면 앱이 자동으로 해당 가격을 `재확인 필요`로 바꾸고 확정 비교에서 제외합니다(코드 수정 불필요).
3. 가격을 확인하지 못했거나 공식 출처가 불명확하면 `status: "unverified"` 또는 `retired`로 둡니다.
4. 공식 가격표와 다른 제3자 집계만 있는 플랜은 `unverified` + `note`에 근거를 적습니다.

## 화면 구성 · 카피 (뮤지 안)

- `<title>`: `LLM API 요금 계산기 | ChatGPT·Claude·Gemini 구독 vs API, 내 사용량으론 뭐가 쌀까?`
- H1: `내 사용량으론, 구독이 쌀까 API가 쌀까?` / 보조문구: `한 달에 쓰는 토큰량을 넣으면 모델별 예상 비용을 원화로 바로 계산해요.`
- 입력: 월 입력 토큰·월 출력 토큰(각각 `M (백만)` / `개` 토글), 환율(원/달러, 기본 1400, 직접 수정), API 모델 선택, 비교할 구독 플랜, 빠른 프리셋 3개(가벼운 개인 3M/0.5M · 매일 코딩 30M/5M · 헤비 에이전트 150M/20M)
- 결과: 예상 API 비용(원·달러), 구독 플랜(원·달러), 차이(구독−API), 손익분기 총 토큰, 판정 문구(단순 가격 비교 명시)
- 결과 바로 아래 고정 고지 3항목: 별도 청구·동일 사용량 가정 / 검증일·공식 출처·`재확인 필요` 제외 / v1은 텍스트 일반 과금만(캐시·배치·도구 호출·추론 토큰·세금 제외)
- 모델별 비교표: API 13개 모델의 입력·출력·캐시 단가, 내 사용량 월 비용, 검증일, 출처 링크, 상태 배지 + 구독 10개 플랜 표
- FAQ 4개, 하단 자료팩 관심 클릭 섹션: 제목 `계산 결과를 실무에 바로 쓰고 싶다면` / 버튼 `자료팩 나오면 알려주세요` / 보조문구 `지금은 관심 여부만 확인합니다. 결제나 이메일 수집은 하지 않아요.`

## GA4 이벤트 훅

`app.js` 상단 `const GA4_ID = "";` — 비어 있으면 외부 스크립트를 불러오지 않고 이벤트만 `window.dataLayer`와 `window.LLMCalc.events`에 기록합니다. ID를 넣으면 gtag가 자동 로드됩니다.

| 이벤트 | 발생 시점 | 주요 파라미터 |
| --- | --- | --- |
| `calc_run` | 유효한 입력으로 계산이 갱신될 때(같은 입력 중복 제외) | `model`, `plan`, `input_tokens`, `output_tokens`, `fx_rate`, `api_usd`, `sub_usd`, `confirmed` |
| `compare_switch` | 모델·구독 플랜·프리셋 변경 | `type`(model/plan/preset), `value`, `model`, `plan` |
| `source_click` | 비교표·결과의 공식 가격표 출처 링크 클릭 | `url`, `kind`(api/sub), `key`, `placement` |
| `pack_interest_click` | 자료팩 관심 버튼 클릭 | `source`, `first_click` |

## 테스트 9개 매핑 (`tests/verify.py`)

| # | Dots 필수 테스트 | 구현 |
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

## 배포 (GitHub Pages) — 2026-12-22 배포 완료

- 정적 파일만으로 동작합니다(빌드 단계 없음).
- **Pages가 서빙하는 원본은 `gh-pages` 브랜치(루트)** 입니다. 2026-12-22 GitHub Pages API가 Claude Code 프록시에서 403으로 막히고 Actions `GITHUB_TOKEN`으로는 Pages 사이트를 처음 생성할 수 없어(`Resource not accessible by integration`), `gh-pages` 브랜치 푸시로 Pages를 활성화했습니다.
- **수정 반영 방법:** `main`을 고친 뒤 `git push origin main:gh-pages`로 두 브랜치를 같게 유지합니다. (`main`만 고치면 라이브에 반영되지 않음)
- `main`과 `gh-pages`는 같은 커밋을 가리킵니다(초기 배포: `f402ba8`). Pages는 `Deploy from a branch` · `gh-pages` · `/ (root)` 설정으로 동작합니다.
- 실패한 `.github/workflows/pages.yml`은 제거했습니다(Pages 활성화 후에는 필요 없음).
- Pickle의 `@supanu-a` GitHub 연결은 읽기 전용(Code 쓰기 권한 없음)이라 직접 `git push`/`gh repo create`는 하지 않았고, 배포는 Claude Code(`https://claude.ai/code`) 클라우드 세션에서 진행했습니다.
- 기존 `supanu-a/whiriny-site`, `supanu-a/ai-study-note` 저장소와는 무관하며 건드리지 않았습니다.

## 한계 · 고지

- 구독과 API는 **별도 청구 상품**입니다. 이 계산기는 기능·한도·사용량이 같다고 가정한 **단순 가격 비교**입니다.
- v1은 **텍스트 일반 과금만** 계산합니다. 캐시·배치·도구 호출·추론 토큰·세금은 제외합니다.
- 표시 단가는 미국 달러(USD) 정가, Standard tier(짧은 컨텍스트) 기준이며 실제 청구액과 다를 수 있습니다.
- 자료팩 버튼은 **관심 여부만** 기록합니다(결제·이메일 수집 없음).
