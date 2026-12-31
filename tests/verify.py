#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LLM API 요금 계산기 — Dots 필수 테스트 9개 + 보너스 2개 + v2 테스트 6개 (Playwright, Python)

실행:
    python3 work/llm-calc/tests/verify.py

- 로컬 정적 서버(127.0.0.1 임의 포트)로 work/llm-calc 를 띄우고 headless Chromium으로 검증한다.
- 스크린샷은 기본으로 downloads/llm-cost-calculator/screenshots/ 에 저장한다(SCREENSHOT_DIR 환경변수로 변경 가능).
- 결과 요약은 stdout, 상세는 tests/last-run.json 에 남긴다.
- v2 추가 검증: 대화량(쉬운) 모드 환산·탭 전환·토큰 확인 가이드·Gemini 3.8 Flash 기준일 토글·팀 검수 4건 문구·
  PWA(manifest·아이콘·서비스 워커 등록 오류 0)·v2 UI 390/1280 가로 스크롤 0.
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import re
import socketserver
import struct
import sys
import threading
import time
import traceback
import xml.etree.ElementTree as ET
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE_DIR = HERE.parent                      # work/llm-calc
WORKSPACE = HERE.parents[2]                 # /workspace
SHOT_DIR = Path(os.environ.get('SCREENSHOT_DIR', str(WORKSPACE / 'downloads' / 'llm-cost-calculator' / 'screenshots')))
REPORT_PATH = HERE / 'last-run.json'
# 실제 prices.json의 검증일을 '오늘'로 써서, 가격 재검증 후에도 실데이터 테스트가 그대로 돌게 한다.
TODAY = json.loads((Path(__file__).resolve().parent.parent / 'prices.json').read_text(encoding='utf-8')).get('verifiedDateDefault') or '2026-12-22'
KST = timezone(timedelta(hours=9))


def _ensure_chrome_libs() -> str | None:
    """이 환경의 chromium_headless_shell 은 libnspr4 등이 시스템에 없어, 추출해 둔 chromedeps 경로를 LD_LIBRARY_PATH에 붙인다."""
    candidates = [
        os.environ.get('CHROME_DEPS_DIR', ''),
        str(WORKSPACE / 'tmp' / 'chromedeps' / 'root' / 'usr' / 'lib' / 'x86_64-linux-gnu'),
        '/workspace/tmp/chromedeps/root/usr/lib/x86_64-linux-gnu',
    ]
    cur = os.environ.get('LD_LIBRARY_PATH', '')
    for c in candidates:
        if c and Path(c).is_dir():
            parts = [p for p in cur.split(':') if p]
            if c not in parts:
                os.environ['LD_LIBRARY_PATH'] = c + (':' + cur if cur else '')
            return c
    return None


_ensure_chrome_libs()
from playwright.sync_api import sync_playwright  # noqa: E402


# ---------------------------------------------------------------------------
# 로컬 정적 서버
# ---------------------------------------------------------------------------
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):  # noqa: D401
        pass


class Server:
    def __init__(self, directory: Path):
        handler = functools.partial(QuietHandler, directory=str(directory))
        self.httpd = socketserver.ThreadingTCPServer(('127.0.0.1', 0), handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.base = f'http://127.0.0.1:{self.port}'
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


# ---------------------------------------------------------------------------
# 픽스처 (가상 단가 — 실제 가격 아님)
# ---------------------------------------------------------------------------
def api_rec(**kw):
    d = dict(
        provider='test', modelId='virt-model', displayName='가상 모델', tier='standard',
        currency='USD', unitTokens=1000000, input=2, output=10,
        cacheRead=None, cacheWrite=None, verifiedAt=TODAY,
        sourceUrl='https://example.com/pricing', status='verified',
    )
    d.update(kw)
    for k in [k for k, v in d.items() if v is _OMIT]:
        d.pop(k)
    return d


def sub_rec(**kw):
    d = dict(
        provider='test', planId='virt-sub', displayName='가상 구독', currency='USD',
        monthlyPrice=20, verifiedAt=TODAY, sourceUrl='https://example.com/plans', status='verified',
    )
    d.update(kw)
    for k in [k for k, v in d.items() if v is _OMIT]:
        d.pop(k)
    return d


class _Omit:
    pass


_OMIT = _Omit()


def dataset(api_list=None, sub_list=None, verified_default=TODAY):
    return {
        'schemaVersion': 1,
        'verifiedDateDefault': verified_default,
        'notes': 'Dots 테스트용 가상 단가 (실제 가격 아님)',
        'api': api_list if api_list is not None else [api_rec()],
        'subscriptions': sub_list if sub_list is not None else [sub_rec()],
    }


KEY_VIRT = 'test|virt-model|standard'
KEY_VIRT_B = 'test|virt-model-b|standard'
KEY_SUB = 'test|virt-sub'


# ---------------------------------------------------------------------------
# 결과 기록
# ---------------------------------------------------------------------------
RESULTS = []


class Checks:
    def __init__(self):
        self.items = []

    def check(self, name, ok, actual=None):
        self.items.append({'name': name, 'ok': bool(ok), 'actual': actual})
        return bool(ok)

    def eq(self, name, actual, expected):
        ok = actual == expected
        return self.check(name, ok, {'actual': actual, 'expected': expected})

    def close(self, name, actual, expected, tol=1e-6):
        ok = actual is not None and abs(actual - expected) <= tol
        return self.check(name, ok, {'actual': actual, 'expected': expected, 'tol': tol})

    def contains(self, name, text, needle):
        ok = needle in (text or '')
        return self.check(name, ok, {'text': (text or '')[:300], 'needle': needle})

    @property
    def failed(self):
        return [i for i in self.items if not i['ok']]


def run_test(num, title, fn, browser):
    c = Checks()
    shots = []
    t0 = time.time()
    err = None
    try:
        fn(browser, c, shots)
    except Exception as exc:  # noqa: BLE001
        err = f'{type(exc).__name__}: {exc}'
        c.check('테스트 실행 예외 없음', False, err)
        traceback.print_exc()
    passed = len(c.failed) == 0 and err is None
    RESULTS.append({
        'id': num, 'title': title, 'passed': passed,
        'checks': c.items, 'screenshots': shots,
        'duration_ms': int((time.time() - t0) * 1000), 'error': err,
    })
    mark = 'PASS' if passed else 'FAIL'
    print(f'[{mark}] {num}. {title}  ({len(c.items) - len(c.failed)}/{len(c.items)} checks)')
    for f in c.failed:
        print(f'        ✗ {f["name"]} → {f["actual"]}')
    if err:
        print(f'        ! {err}')


# ---------------------------------------------------------------------------
# 브라우저 헬퍼
# ---------------------------------------------------------------------------
BASE = ''


def open_page(browser, viewport=None, today=TODAY, abort_prices=False, abort_external=True):
    # t10처럼 라우트 차단으로 prices.json 로드 실패를 재현하는 테스트는 서비스 워커를 막는다
    # (서비스 워커의 자체 fetch 는 context.route 가 가로채지 않을 수 있기 때문).
    ctx = browser.new_context(
        viewport=viewport or {'width': 1280, 'height': 900}, locale='ko-KR',
        service_workers='block' if abort_prices else 'allow',
    )
    page = ctx.new_page()
    page_errors = []
    page.on('pageerror', lambda e: page_errors.append(str(e)))
    popups = []
    page.on('popup', lambda p: popups.append(p))
    if abort_external:
        ctx.route('https://**', lambda route: route.abort())
        ctx.route('http://**', lambda route: route.abort() if '127.0.0.1' not in route.request.url else route.continue_())
    if abort_external:
        ctx.route(FX_PATTERN, lambda route: route.abort())  # 실환율이 섞이지 않게 명시적으로 차단
    if abort_prices:
        ctx.route('**/prices.json', lambda route: route.abort())
    page.goto(f'{BASE}/?today={today}', wait_until='load')
    wait_ready(page)
    return ctx, page, page_errors, popups


def wait_ready(page):
    page.wait_for_function('window.LLMCalc && window.LLMCalc.ready === true', timeout=15000)


def load_fixture(page, data, today=TODAY, tokens_mode=True):
    if tokens_mode:
        page.evaluate("() => { if (window.LLMCalc.getState().mode !== 'tokens') window.LLMCalc.setMode('tokens'); }")
    page.evaluate("([d, t]) => window.LLMCalc.loadData(d, t)", [data, today])
    return page.evaluate('window.LLMCalc.getResult()')


def result(page):
    return page.evaluate('window.LLMCalc.getResult()')


def state(page):
    return page.evaluate('window.LLMCalc.getState()')


def events(page):
    return page.evaluate('window.LLMCalc.events')


def txt(page, sel):
    return page.locator(sel).inner_text().strip()


def trow(loc):
    """비교표 행/셀 내용은 접어둔 <details> 안에서도 DOM 텍스트 그대로 읽는다 (textContent).
    2026-12-31: 모델별 단가 비교표를 <details>로 접어두면서 inner_text가 빈 문자열이 되어
    표 내용 단언은 textContent로 읽는다 — 단언 기대값·계약은 그대로."""
    return (loc.text_content() or '').strip()


def shot(page, name, shots, full_page=True, selector=None):
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SHOT_DIR / name
    if selector:
        page.locator(selector).screenshot(path=str(path))
    else:
        page.screenshot(path=str(path), full_page=full_page)
    shots.append(str(path))
    return path


# ---------------------------------------------------------------------------
# ① 0/0 → 0원, 손익분기 비율 미정
# ---------------------------------------------------------------------------
def t1(browser, c, shots):
    ctx, page, errs, _ = open_page(browser)
    try:
        load_fixture(page, dataset())
        page.click('.unit-btn[data-target="input"][data-unit="count"]')
        page.click('.unit-btn[data-target="output"][data-unit="count"]')
        page.fill('#inputTokens', '0')
        page.fill('#outputTokens', '0')
        page.fill('#fxRate', '1400')
        r = result(page)
        c.eq('입력 0 토큰 파싱', r['inTokens'], 0)
        c.eq('출력 0 토큰 파싱', r['outTokens'], 0)
        c.eq('API USD 0', r['api']['usd'], 0)
        c.eq('API KRW 0', r['api']['krw'], 0)
        c.eq('입력값 오류 없음', r['validInputs'], True)
        c.eq('화면 예상 API 비용 "0원"', txt(page, '#apiCostKrw'), '0원')
        c.eq('화면 예상 API 비용 "$0.00"', txt(page, '#apiCostUsd'), '$0.00')
        c.eq('손익분기 상태 미정(undetermined)', r['breakEven']['status'], 'undetermined')
        c.eq('손익분기 토큰 null', r['breakEven']['tokens'], None)
        c.contains('화면 손익분기 "미정"', txt(page, '#breakEvenValue'), '미정')
        c.contains('손익분기 안내 문구', txt(page, '#breakEvenDetail'), '비율')
        # 차이 = 구독 $20 = 28,000원 (API 0원 → API가 28,000원 저렴)
        c.eq('차이 KRW +28,000원', txt(page, '#diffKrw'), '+28,000원')
        c.contains('판정: API가 월 28,000원 저렴', r['verdict'], 'API가 월 28,000원 저렴해요')
        c.eq('페이지 예외 없음', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ② 1M 입력 + 0.2M 출력(가상 단가 $2/$10) → $4, 환율 1,400 → 5,600원
# ---------------------------------------------------------------------------
def t2(browser, c, shots):
    ctx, page, errs, _ = open_page(browser)
    try:
        load_fixture(page, dataset())
        r = page.evaluate("() => window.LLMCalc.setInputs({in:'1', out:'0.2', inUnit:'M', outUnit:'M', fx:'1400'})")
        c.eq('입력 토큰 1,000,000', r['inTokens'], 1000000)
        c.eq('출력 토큰 200,000', r['outTokens'], 200000)
        c.eq('USD $4', r['api']['usd'], 4.0)
        c.eq('KRW 5,600원', r['api']['krw'], 5600.0)
        c.eq('화면 USD "$4.00"', txt(page, '#apiCostUsd'), '$4.00')
        c.eq('화면 KRW "5,600원"', txt(page, '#apiCostKrw'), '5,600원')
        # 중간 반올림 없음 확인: 같은 값이지만 비율이 다른 케이스도 정확해야 한다
        r2 = page.evaluate("() => window.LLMCalc.setInputs({in:'0.333333', out:'0.111111', fx:'1377.5'})")
        exp_usd = (333333 * 2 + 111111 * 10) / 1000000
        c.close('0.333333M/0.111111M USD 정확', r2['api']['usd'], exp_usd)
        c.close('환율 1377.5원 적용 KRW 정확', r2['api']['krw'], exp_usd * 1377.5)
        c.eq('페이지 예외 없음', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ③ 구독 $20, ② 비율 고정 → 총 6M 토큰 손익분기
# ---------------------------------------------------------------------------
def t3(browser, c, shots):
    ctx, page, errs, _ = open_page(browser)
    try:
        load_fixture(page, dataset())
        r = page.evaluate("() => window.LLMCalc.setInputs({in:'1', out:'0.2', inUnit:'M', outUnit:'M', fx:'1400'})")
        be = r['breakEven']
        c.eq('손익분기 상태 ok', be['status'], 'ok')
        c.close('손익분기 총 토큰 6,000,000', be['tokens'], 6000000.0, tol=1e-3)
        c.close('손익분기 입력 토큰 5,000,000', be['inTokens'], 5000000.0, tol=1e-3)
        c.close('손익분기 출력 토큰 1,000,000', be['outTokens'], 1000000.0, tol=1e-3)
        c.eq('화면 손익분기 "총 6,000,000 토큰"', txt(page, '#breakEvenValue'), '총 6,000,000 토큰')
        c.contains('화면 손익분기 상세(입력)', txt(page, '#breakEvenDetail'), '입력 5,000,000')
        c.contains('화면 손익분기 상세(비율 고정)', txt(page, '#breakEvenDetail'), '고정')
        # 현재 사용량 1.2M은 손익분기(6M)보다 적어 API 유리
        c.contains('손익분기 힌트', txt(page, '#breakEvenHint'), 'API가 유리')
        # 구독 $20 그대로면 다시 6M
        r2 = page.evaluate("() => window.LLMCalc.breakEven(1000000, 200000, {unitTokens:1000000, input:2, output:10, currency:'USD'}, 20, 1400)")
        c.close('breakEven() 직접 호출 6M', r2['tokens'], 6000000.0, tol=1e-3)
        c.eq('페이지 예외 없음', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ④ 음수·빈칸·NaN·무한대·환율≤0 차단
# ---------------------------------------------------------------------------
def t4(browser, c, shots):
    ctx, page, errs, _ = open_page(browser)
    try:
        load_fixture(page, dataset())
        page.click('.unit-btn[data-target="input"][data-unit="count"]')
        page.click('.unit-btn[data-target="output"][data-unit="count"]')
        page.fill('#inputTokens', '1000')
        page.fill('#outputTokens', '1000')
        page.fill('#fxRate', '1400')

        def blocked(label, field_input, field_value):
            page.fill(field_input, field_value)
            r = result(page)
            is_blocked = r['validInputs'] is False
            err_box_visible = page.locator('#resultError').is_visible()
            body_hidden = not page.locator('#resultBody').is_visible()
            aria_invalid = page.get_attribute(field_input, 'aria-invalid') == 'true'
            c.check(f'{label}: 계산 차단', is_blocked and err_box_visible and body_hidden,
                    {'validInputs': r['validInputs'], 'resultErrorVisible': err_box_visible, 'resultBodyHidden': body_hidden})
            c.check(f'{label}: 입력칸 aria-invalid', aria_invalid, aria_invalid)
            c.eq(f'{label}: API 비용 null', r['api'], None)
            return r

        r = blocked('음수 입력 토큰 -5', '#inputTokens', '-5')
        c.contains('음수 안내 문구', page.locator('#inputTokensError').inner_text(), '음수')
        r = blocked('빈칸 입력 토큰', '#inputTokens', '')
        c.contains('빈칸 안내 문구', page.locator('#inputTokensError').inner_text(), '입력해')
        blocked('문자 abc', '#inputTokens', 'abc')
        blocked('NaN', '#inputTokens', 'NaN')
        blocked('무한대 Infinity', '#inputTokens', 'Infinity')
        page.fill('#inputTokens', '1000')
        blocked('음수 출력 토큰 -1', '#outputTokens', '-1')
        page.fill('#outputTokens', '1000')
        blocked('환율 0', '#fxRate', '0')
        c.contains('환율 0 안내', page.locator('#fxRateError').inner_text(), '0보다 커야')
        blocked('환율 음수 -1400', '#fxRate', '-1400')
        blocked('환율 빈칸', '#fxRate', '')
        blocked('환율 NaN', '#fxRate', 'NaN')
        blocked('환율 Infinity', '#fxRate', 'Infinity')
        blocked('환율 0.0', '#fxRate', '0.0')

        # 복구하면 정상 계산
        page.fill('#fxRate', '1400')
        r = result(page)
        c.eq('정상값 복구 후 계산 재개', r['validInputs'], True)
        c.eq('정상값 복구 후 결과 표시', page.locator('#resultBody').is_visible(), True)
        c.eq('정상값 복구 후 오류 숨김', page.locator('#resultError').is_visible(), False)
        c.eq('API 비용 = (1000*2+1000*10)/1e6 USD', r['api']['usd'], 0.012)
        # 순수 파서 확인
        pure = page.evaluate("""() => {
          const C = window.LLMCalc;
          const cases = ['-1', '', 'NaN', 'Infinity', 'abc', '1e9', '--1'];
          return cases.map(s => ({s, count: C.parseTokenField(s, 'count').ok, m: C.parseTokenField(s, 'M').ok}));
        }""")
        c.check('파서: 음수·빈칸·NaN·Infinity·문자 모두 거부', all(not x['count'] and not x['m'] for x in pure), pure)
        fx_pure = page.evaluate("""() => ['0','-1','','NaN','Infinity','abc'].map(s => window.LLMCalc.parseFx(s).ok)""")
        c.check('환율 파서: ≤0·빈칸·NaN·Infinity 모두 거부', all(v is False for v in fx_pure), fx_pure)
        c.eq('페이지 예외 없음', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑤ 소수 토큰은 개수 입력에서 차단, 백만 단위(M) 입력 시 정확히 변환
# ---------------------------------------------------------------------------
def t5(browser, c, shots):
    ctx, page, errs, _ = open_page(browser)
    try:
        load_fixture(page, dataset())
        page.click('.unit-btn[data-target="input"][data-unit="count"]')
        page.fill('#outputTokens', '0')
        page.click('.unit-btn[data-target="output"][data-unit="count"]')

        page.fill('#inputTokens', '1.5')
        r = result(page)
        c.eq('개 단위 소수 1.5 차단', r['validInputs'], False)
        c.contains('개 단위 소수 안내', page.locator('#inputTokensError').inner_text(), '소수')
        c.eq('개 단위 소수 API 비용 null', r['api'], None)

        page.fill('#inputTokens', '2.0')
        r = result(page)
        c.eq('개 단위 "2.0"(소수 표기) 차단', r['validInputs'], False)

        page.fill('#inputTokens', '1234567')
        r = result(page)
        c.eq('개 단위 정수 1234567 허용', r['validInputs'], True)
        c.eq('개 단위 정수 토큰 그대로', r['inTokens'], 1234567)

        # M 단위로 전환해 정확 변환 확인
        page.click('.unit-btn[data-target="input"][data-unit="M"]')
        checks = [
            ('0.2', 200000), ('1', 1000000), ('2.5', 2500000),
            ('0.000001', 1), ('12.345678', 12345678), ('0.3', 300000), ('1.000000', 1000000),
        ]
        for raw, expected in checks:
            page.fill('#inputTokens', raw)
            r = result(page)
            c.check(f'M "{raw}" → {expected:,} 토큰 정확', r['validInputs'] and r['inTokens'] == expected,
                    {'valid': r['validInputs'], 'tokens': r['inTokens'], 'expected': expected})
        page.fill('#inputTokens', '0.0000001')
        r = result(page)
        c.eq('M 소수점 7자리(1토큰 미만) 차단', r['validInputs'], False)
        c.contains('M 자릿수 안내', page.locator('#inputTokensError').inner_text(), '6자리')
        page.fill('#inputTokens', '1.0000000')
        r = result(page)
        c.eq('M 뒤쪽 0은 허용', r['inTokens'], 1000000)
        # 출력 M 변환도 확인
        page.click('.unit-btn[data-target="output"][data-unit="M"]')
        page.fill('#outputTokens', '0.2')
        r = result(page)
        c.eq('출력 M 0.2 → 200,000', r['outTokens'], 200000)
        c.eq('페이지 예외 없음', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑥ 단가 0과 null 구별, 서로 다른 통화(KRW 구독 시 환율 중복 적용 금지) 처리
# ---------------------------------------------------------------------------
def t6(browser, c, shots):
    ctx, page, errs, _ = open_page(browser)
    try:
        pure = page.evaluate("""() => {
          const C = window.LLMCalc;
          const base = {provider:'t', modelId:'m0', displayName:'Z', tier:'s', currency:'USD', unitTokens:1000000,
            input:0, output:0, cacheRead:0, cacheWrite:null, verifiedAt:'2026-12-22', sourceUrl:'https://example.com', status:'verified'};
          const zero = C.validateRecords([base], 'api', '2026-12-22')[0];
          const nullIn = C.validateRecords([Object.assign({}, base, {modelId:'m1', input:null})], 'api', '2026-12-22')[0];
          const zeroCost = C.apiCost(zero, 1000000, 1000000, 1400);
          const krwEntry = {currency:'KRW', unitTokens:1000000, input:1000, output:2000};
          const krwCost = C.apiCost(krwEntry, 1000000, 200000, 1400);
          return {zeroValid: zero.valid, zeroReasons: zero.reasons, zeroCost,
                  nullValid: nullIn.valid, nullReasons: nullIn.reasons, krwCost};
        }""")
        c.eq('단가 0인 모델 유효', pure['zeroValid'], True)
        c.eq('단가 0 비용 USD 0', pure['zeroCost']['usd'], 0)
        c.eq('단가 0 비용 KRW 0', pure['zeroCost']['krw'], 0)
        c.eq('단가 null인 모델 무효(0원 취급 안 함)', pure['nullValid'], False)
        c.check('null 사유에 "입력 단가 누락·오류"', any('입력 단가' in x for x in pure['nullReasons']), pure['nullReasons'])
        c.eq('KRW 단가 API: KRW 직접 계산(1000+2000*0.2=1,400원)', pure['krwCost']['krw'], 1400)
        c.eq('KRW 단가 API: USD = 1400/1400 = $1', pure['krwCost']['usd'], 1.0)

        data = dataset(
            api_list=[
                api_rec(),
                api_rec(provider='test', modelId='zero-model', displayName='무료 모델', input=0, output=0),
                api_rec(provider='test', modelId='null-model', displayName='미확인 단가 모델', input=None, output=5),
            ],
            sub_list=[
                sub_rec(),
                sub_rec(provider='krwco', planId='krw-sub', displayName='원화 구독', currency='KRW', monthlyPrice=15000),
            ],
        )
        load_fixture(page, data)

        zero_row = page.locator('tr[data-model-key="test|zero-model|standard"]')
        c.eq('표: 단가 0 입력 셀은 "$0"', trow(zero_row.locator('td[data-label="입력 ($/1M)"]')), '$0')
        c.eq('표: 단가 0 출력 셀은 "$0"', trow(zero_row.locator('td[data-label="출력 ($/1M)"]')), '$0')
        c.check('표: 단가 0은 "미확인" 아님(입력·출력 셀)', '미확인' not in trow(zero_row.locator('td[data-label="입력 ($/1M)"]')) + trow(zero_row.locator('td[data-label="출력 ($/1M)"]')), trow(zero_row))
        c.contains('표: 단가 0 모델 검증 완료', trow(zero_row), '검증 완료')
        null_row = page.locator('tr[data-model-key="test|null-model|standard"]')
        null_txt = trow(null_row)
        c.eq('표: null 입력 단가는 "미확인" 셀', trow(null_row.locator('td[data-label="입력 ($/1M)"]')), '미확인')
        c.eq('표: null 모델도 출력 단가는 "$5"', trow(null_row.locator('td[data-label="출력 ($/1M)"]')), '$5')
        c.contains('표: null 단가 모델 재확인 필요', null_txt, '재확인 필요')
        c.contains('표: null 단가 모델 사용량 비용 제외', null_txt, '제외')
        c.check('표: null 단가를 0원으로 표시하지 않음', '0원' not in null_txt, null_txt)

        # KRW 구독 선택: 환율 중복 적용 금지
        page.select_option('#planSelect', 'krwco|krw-sub')
        page.evaluate("() => window.LLMCalc.setInputs({in:'1', out:'0.2', inUnit:'M', outUnit:'M', fx:'1400'})")
        r = result(page)
        c.eq('KRW 구독 KRW = 15,000원 (환율 미적용)', r['sub']['krw'], 15000)
        c.close('KRW 구독 USD = 15000/1400', r['sub']['usd'], 15000 / 1400, tol=1e-9)
        c.eq('화면 구독 KRW "15,000원"', txt(page, '#subCostKrw'), '15,000원')
        c.eq('API KRW 5,600원 유지', r['api']['krw'], 5600)
        c.eq('차이 KRW = 15,000 − 5,600 = +9,400원', txt(page, '#diffKrw'), '+9,400원')
        c.contains('판정: API가 월 9,400원 저렴', r['verdict'], 'API가 월 9,400원 저렴해요')
        c.contains('구독 플랜 출처 표시', txt(page, '#resultSources'), '검증일')
        c.eq('페이지 예외 없음', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑦ 모델 변경·중복 ID·단종(retired) 및 가격 검증 실패(unverified) 처리
# ---------------------------------------------------------------------------
def t7(browser, c, shots):
    ctx, page, errs, _ = open_page(browser)
    try:
        data = dataset(
            api_list=[
                api_rec(),
                api_rec(modelId='virt-model-b', displayName='가상 모델 B', input=4, output=20),
                api_rec(provider='dupco', modelId='dup-model', displayName='중복 A', input=1, output=2),
                api_rec(provider='dupco', modelId='dup-model', displayName='중복 B', input=3, output=4),
                api_rec(provider='oldco', modelId='old-model', displayName='단종 모델', input=5, output=15, status='retired'),
                api_rec(provider='newco', modelId='new-model', displayName='미검증 모델', input=1, output=1, status='unverified'),
            ],
            sub_list=[
                sub_rec(),
                sub_rec(provider='newco', planId='new-sub', displayName='미검증 구독', status='unverified'),
            ],
        )
        load_fixture(page, data)
        r = result(page)
        c.eq('기본 모델: 첫 유효 모델', state(page)['modelKey'], KEY_VIRT)
        c.eq('기본 결과: API $11 = 15,400원', r['api']['krw'], 15400)
        c.eq('기본 결과: 구독 $20 = 28,000원', r['sub']['krw'], 28000)
        c.contains('기본 판정: API가 월 12,600원 저렴', r['verdict'], 'API가 월 12,600원 저렴해요')
        c.eq('기본 결과 확정 비교 가능', r['confirmed'], True)

        # 모델 변경 → 결과가 즉시 바뀌고 compare_switch 이벤트
        page.select_option('#modelSelect', KEY_VIRT_B)
        r = result(page)
        c.eq('모델 B 선택 반영', state(page)['modelKey'], KEY_VIRT_B)
        c.eq('모델 B: API 3M*4+0.5M*20 = $22 = 30,800원', r['api']['krw'], 30800)
        c.contains('모델 B 판정: 구독이 월 2,800원 저렴', r['verdict'], '구독이 월 2,800원 저렴해요')
        c.eq('화면 API 비용 "30,800원"', txt(page, '#apiCostKrw'), '30,800원')
        c.eq('화면 구독 플랜 이름', txt(page, '#subPlanName'), '가상 구독')
        evs = [e for e in events(page) if e['name'] == 'compare_switch']
        c.check('compare_switch(model) 이벤트 발생', any(e['params'].get('type') == 'model' and e['params'].get('value') == KEY_VIRT_B for e in evs), evs[-2:])

        # 표: 중복 ID 두 행 모두 재확인 필요
        dup_rows = page.locator('tr[data-model-key="dupco|dup-model|standard"]')
        c.eq('중복 ID 행 2개', dup_rows.count(), 2)
        for i in range(dup_rows.count()):
            t = trow(dup_rows.nth(i))
            c.contains(f'중복 ID 행 {i + 1}: 재확인 필요', t, '재확인 필요')
            c.contains(f'중복 ID 행 {i + 1}: 사유 ID 중복', t, 'ID 중복')
        # 표: 단종
        retired_txt = trow(page.locator('tr[data-model-key="oldco|old-model|standard"]'))
        c.contains('단종 모델: 재확인 필요', retired_txt, '재확인 필요')
        c.contains('단종 모델: 단종 표기', retired_txt, '단종')
        # 표: 미검증
        unv_txt = trow(page.locator('tr[data-model-key="newco|new-model|standard"]'))
        c.contains('미검증 모델: 재확인 필요', unv_txt, '재확인 필요')
        c.contains('미검증 모델: 사유 미검증', unv_txt, '미검증')

        # 미검증 모델 선택 → 확정 비교 제외
        page.select_option('#modelSelect', 'newco|new-model|standard')
        r = result(page)
        c.eq('미검증 모델: confirmed=false', r['confirmed'], False)
        c.contains('미검증 모델: 판정 문구 확정 비교 제외', r['verdict'], '확정 비교에서 제외')
        c.contains('미검증 모델: 사유 미검증', r['verdict'], '미검증')
        c.eq('미검증 모델: 손익분기 제외', r['breakEven']['status'], 'excluded')
        c.contains('미검증 모델: 숫자 참고용 표시', txt(page, '#diffLabel'), '참고용 숫자 · 확정 비교 제외')
        c.eq('미검증 모델: figures 참고용 클래스', 'is-reference' in (page.get_attribute('#figures', 'class') or ''), True)
        c.eq('미검증 모델: 화면 verdict excluded 클래스', 'excluded' in (page.get_attribute('#verdict', 'class') or ''), True)
        c.eq('미검증 모델: resultBadges 표시', page.locator('#resultBadges').is_visible(), True)
        c.contains('미검증 모델: 재확인 필요 배지 표시', txt(page, '#resultBadges'), '재확인 필요')
        c.contains('모델 선택 메모에 재확인 필요 표시', txt(page, '#modelNote'), '재확인 필요')

        # 다시 유효 모델로 바꾸고 미검증 구독 선택 → 확정 비교 제외
        page.select_option('#modelSelect', KEY_VIRT)
        page.select_option('#planSelect', 'newco|new-sub')
        r = result(page)
        c.eq('미검증 구독: confirmed=false', r['confirmed'], False)
        c.contains('미검증 구독: 판정 문구 확정 비교 제외', r['verdict'], '확정 비교에서 제외')
        c.contains('미검증 구독: 사유에 구독 플랜', r['verdict'], '구독 플랜')
        c.contains('구독 선택 메모에 재확인 필요 표시', txt(page, '#planNote'), '재확인 필요')

        # 유효 조합으로 돌리면 확정 비교 복귀
        page.select_option('#planSelect', KEY_SUB)
        r = result(page)
        c.eq('유효 조합 복귀: confirmed=true', r['confirmed'], True)
        c.eq('확정 비교 복귀 시 resultBadges 숨김', page.locator('#resultBadges').is_visible(), False)
        c.eq('페이지 예외 없음', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑧ 검증일 7일 경계·미래 날짜·출처 누락 확인
# ---------------------------------------------------------------------------
def t8(browser, c, shots):
    ctx, page, errs, _ = open_page(browser, today='2026-12-22')
    try:
        data = dataset(
            api_list=[
                api_rec(modelId='age-model', displayName='날짜 검증 모델', verifiedAt='2026-12-22'),
                api_rec(modelId='future-model', displayName='미래 날짜 모델', verifiedAt='2026-12-31'),
                api_rec(modelId='no-source', displayName='출처 누락 모델', sourceUrl=_OMIT),
                api_rec(modelId='bad-source', displayName='출처 형식 오류 모델', sourceUrl='ftp://example.com/x'),
                api_rec(modelId='no-date', displayName='검증일 누락 모델', verifiedAt=_OMIT),
                api_rec(modelId='bad-date', displayName='검증일 형식 오류 모델', verifiedAt='2026/12/22'),
            ],
            sub_list=[sub_rec(verifiedAt='2026-12-22')],
            verified_default='2026-12-22',  # 이 테스트의 경계일은 12-22 기준
        )
        load_fixture(page, data, today='2026-12-22')

        # 경계: 7일째(2026-12-29) 유효, 8일째(2026-12-30) 무효, 미래(2026-12-21 기준) 무효
        boundary = page.evaluate("""() => {
          const C = window.LLMCalc;
          const rec = [{provider:'t', modelId:'m', displayName:'M', tier:'s', currency:'USD', unitTokens:1000000,
            input:2, output:10, cacheRead:null, cacheWrite:null, verifiedAt:'2026-12-22',
            sourceUrl:'https://example.com', status:'verified'}];
          const out = {};
          for (const today of ['2026-12-21','2026-12-22','2026-12-29','2026-12-30','2027-01-05']) {
            const e = C.validateRecords(rec, 'api', today)[0];
            out[today] = {valid: e.valid, reasons: e.reasons, badge: e.badge};
          }
          return out;
        }""")
        c.eq('검증일 전날(미래 날짜) 무효', boundary['2026-12-21']['valid'], False)
        c.check('미래 날짜 사유 포함', any('미래' in r for r in boundary['2026-12-21']['reasons']), boundary['2026-12-21'])
        c.eq('검증 당일(0일) 유효', boundary['2026-12-22']['valid'], True)
        c.eq('7일째(2026-12-29) 경계 유효', boundary['2026-12-29']['valid'], True)
        c.eq('8일째(2026-12-30) 경계 무효', boundary['2026-12-30']['valid'], False)
        c.check('8일째 사유 "7일 초과"', any('7일 초과' in r for r in boundary['2026-12-30']['reasons']), boundary['2026-12-30'])
        c.eq('8일째 배지 재확인 필요', boundary['2026-12-30']['badge'], '재확인 필요')
        c.eq('14일 경과 무효', boundary['2027-01-05']['valid'], False)

        # UI: 7일째에는 검증 완료, 8일째에는 재확인 필요 + 확정 비교 제외
        page.evaluate("() => window.LLMCalc.setToday('2026-12-29')")
        row = page.locator('tr[data-model-key="test|age-model|standard"]')
        c.contains('UI 7일째: 검증 완료', trow(row), '검증 완료')
        c.check('UI 7일째: 재확인 필요 없음', '재확인 필요' not in trow(row), trow(row))
        c.check('헤더 배지 7일째 정상', '재확인 필요' not in txt(page, '#dataBadge'), txt(page, '#dataBadge'))

        page.evaluate("() => window.LLMCalc.setToday('2026-12-30')")
        row_txt = trow(row)
        c.contains('UI 8일째: 재확인 필요', row_txt, '재확인 필요')
        c.contains('UI 8일째: 사유 8일 경과', row_txt, '8일 경과')
        c.contains('헤더 배지 8일째 경고', txt(page, '#dataBadge'), '재확인 필요')
        r = result(page)
        c.eq('UI 8일째: 선택 모델이 무효가 되어 확정 비교 제외', r['confirmed'], False)
        c.contains('UI 8일째: 판정 확정 비교 제외', r['verdict'], '확정 비교에서 제외')

        # 미래 날짜·출처 누락·검증일 누락/형식 오류
        page.evaluate("() => window.LLMCalc.setToday('2026-12-22')")
        fut = trow(page.locator('tr[data-model-key="test|future-model|standard"]'))
        c.contains('미래 날짜 행 재확인 필요', fut, '재확인 필요')
        c.contains('미래 날짜 사유', fut, '미래')
        ns = trow(page.locator('tr[data-model-key="test|no-source|standard"]'))
        c.contains('출처 누락 행 재확인 필요', ns, '재확인 필요')
        c.contains('출처 누락 사유', ns, '출처 누락')
        c.contains('출처 누락 셀 표시', ns, '출처 누락')
        bs = trow(page.locator('tr[data-model-key="test|bad-source|standard"]'))
        c.contains('출처 형식 오류(ftp) 재확인 필요', bs, '출처 누락')
        nd = trow(page.locator('tr[data-model-key="test|no-date|standard"]'))
        c.contains('검증일 누락 재확인 필요', nd, '검증일 누락')
        bd = trow(page.locator('tr[data-model-key="test|bad-date|standard"]'))
        c.contains('검증일 형식 오류 재확인 필요', bd, '검증일 누락')
        slim = page.evaluate("""() => window.LLMCalc.validateRecords([
            {provider:'t', modelId:'a', tier:'s', currency:'USD', unitTokens:1000000, input:1, output:1,
             verifiedAt:'2026-12-22', sourceUrl:'', status:'verified'}
          ], 'api', '2026-12-22')[0].reasons""")
        c.check('빈 문자열 출처도 출처 누락', any('출처 누락' in x for x in slim), slim)
        c.eq('페이지 예외 없음', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑨ 모바일(390px)·데스크톱(1280px): 계산·비교 고지·관심 클릭 + 스크린샷
# ---------------------------------------------------------------------------
GEMINI_KEY = 'google|gemini-3.8-flash|standard-paid-promo'
DEFAULT_MODEL = 'anthropic|claude-sonnet-5-6|standard-global'
DEFAULT_PLAN = 'anthropic|claude-pro'


def _responsive_checks(page, c, label):
    # 가로 스크롤 없음
    dims = page.evaluate("""() => ({
      iw: window.innerWidth,
      dw: document.documentElement.scrollWidth,
      bw: document.body.scrollWidth
    })""")
    c.check(f'{label}: 가로 스크롤 없음 (scrollWidth ≤ innerWidth)',
            dims['dw'] <= dims['iw'] and dims['bw'] <= dims['iw'], dims)

    # 실데이터 로드 및 기본 계산
    st = state(page)
    c.eq(f'{label}: prices.json 로드', st['hasData'], True)
    c.eq(f'{label}: API 모델 13개', st['apiCount'], 13)
    c.eq(f'{label}: 구독 플랜 10개', st['subCount'], 10)
    c.eq(f'{label}: 기본 모델 Claude Sonnet 5.6', st['modelKey'], DEFAULT_MODEL)
    c.eq(f'{label}: 기본 구독 Claude Pro', st['planKey'], DEFAULT_PLAN)
    r = result(page)
    c.eq(f'{label}: 기본 API 3M*2+0.5M*10=$11=15,400원', r['api']['krw'], 15400)
    c.eq(f'{label}: 기본 구독 $20=28,000원', r['sub']['krw'], 28000)
    c.eq(f'{label}: 화면 예상 API 비용', txt(page, '#apiCostKrw'), '15,400원')
    c.eq(f'{label}: 화면 구독 비용', txt(page, '#subCostKrw'), '28,000원')
    c.eq(f'{label}: 화면 차이', txt(page, '#diffKrw'), '+12,600원')
    c.contains(f'{label}: 판정 문구', txt(page, '#verdict'), 'API가 월 12,600원 저렴해요')
    c.contains(f'{label}: 단순 가격 비교 명시', txt(page, '.verdict-note'), '단순 가격 비교')

    # 고지 3항목 보임
    c.eq(f'{label}: 비교 고지 박스 표시', page.locator('#noticeBox').is_visible(), True)
    notice = txt(page, '#noticeBox')
    c.contains(f'{label}: 고지 ① 별도 청구', notice, '구독과 API는 별도 청구 상품')
    c.contains(f'{label}: 고지 ② 검증일·출처·재확인 필요', notice, '재확인 필요')
    c.contains(f'{label}: 고지 ② 확정 비교 제외', notice, '확정 비교에서 제외')
    c.contains(f'{label}: 고지 ③ 텍스트 일반 과금 기준', notice, '텍스트 일반 과금 기준')
    c.contains(f'{label}: 고지 ③ 제외 항목', notice, '추론 토큰')

    # 내부/AI 티 문구 비노출 (화면·푸터)
    visible = page.evaluate('() => document.body.innerText')
    footer = txt(page, '.site-footer')
    for leaked in ['prices.json', '데이터 파일', 'v2는']:
        c.check(f'{label}: 화면에 "{leaked}" 비노출', leaked not in visible, leaked)
        c.check(f'{label}: 푸터에 "{leaked}" 비노출', leaked not in footer, footer[:300])
    c.contains(f'{label}: 푸터 가격 기준 라벨 유지', footer, '가격 기준:')
    c.contains(f'{label}: 푸터 텍스트 일반 과금 기준', footer, '텍스트 일반 과금 기준입니다.')

    # 표 13행 + 상태 배지
    c.eq(f'{label}: 모델별 비교표 13행', page.locator('#priceTableBody tr').count(), 13)
    c.eq(f'{label}: 구독 플랜 표 10행', page.locator('#planTableBody tr').count(), 10)
    c.check(f'{label}: 표에 검증 완료 배지', page.locator('#priceTableBody .badge-ok').count() >= 13, page.locator('#priceTableBody .badge-ok').count())

    # gemini-3.8-flash 메모
    page.select_option('#modelSelect', GEMINI_KEY)
    c.eq(f'{label}: modelNote 표시', page.locator('#modelNote').is_visible(), True)
    note = txt(page, '#modelNote')
    c.contains(f'{label}: gemini 메모 2027-01-01', note, '2027-01-01')
    c.contains(f'{label}: gemini 메모 인상 예정', note, '인상 예정')
    c.contains(f'{label}: gemini 메모 2배 단가', note, '$1.50')
    r = result(page)
    c.close(f'{label}: gemini API 3M*0.75+0.5M*3.75=$4.125', r['api']['usd'], 4.125)
    c.close(f'{label}: gemini KRW 5,775원', r['api']['krw'], 5775.0)
    c.eq(f'{label}: 화면 gemini API 비용', txt(page, '#apiCostKrw'), '5,775원')
    c.check(f'{label}: compare_switch 이벤트 기록', any(e['name'] == 'compare_switch' for e in events(page)), [e['name'] for e in events(page)])

    # 기본으로 되돌리기
    page.select_option('#modelSelect', DEFAULT_MODEL)

    # source_click: 출처 링크 클릭 이벤트
    before = len([e for e in events(page) if e['name'] == 'source_click'])
    link = page.locator('#resultSources a.source-link').first
    c.check(f'{label}: 출처 링크 존재', link.count() == 1, link.count())
    try:
        link.click(no_wait_after=True)
    except Exception:
        pass
    page.wait_for_timeout(150)
    after_events = [e for e in events(page) if e['name'] == 'source_click']
    c.check(f'{label}: source_click 이벤트 기록', len(after_events) > before, after_events[-1:] if after_events else None)

    # pack_interest_click: 버튼 클릭 → 감사 메시지 + 이벤트
    page.locator('#packBtn').scroll_into_view_if_needed()
    c.eq(f'{label}: 자료팩 버튼 보임', page.locator('#packBtn').is_visible(), True)
    c.contains(f'{label}: 자료팩 제목', txt(page, '#packSection h2'), '계산 결과를 실무에 바로 쓰고 싶다면')
    c.contains(f'{label}: 자료팩 문구', txt(page, '.pack-desc'), 'LLM 비용 비교표·토큰 사용량 기록표·모델 선택 체크리스트')
    c.contains(f'{label}: 자료팩 보조문구', txt(page, '.pack-sub'), '결제나 이메일 수집은 하지 않아요')
    c.eq(f'{label}: 감사 메시지 처음엔 숨김', page.locator('#packThanks').is_visible(), False)
    page.click('#packBtn')
    c.eq(f'{label}: 감사 메시지 표시', page.locator('#packThanks').is_visible(), True)
    c.contains(f'{label}: 감사 메시지 문구', txt(page, '#packThanks'), '관심 감사해요')
    c.eq(f'{label}: 버튼 비활성화', page.locator('#packBtn').is_disabled(), True)
    pack_ev = [e for e in events(page) if e['name'] == 'pack_interest_click']
    c.check(f'{label}: pack_interest_click 이벤트 기록', len(pack_ev) == 1 and pack_ev[0]['params'].get('source') == 'pack_section', pack_ev)
    c.check(f'{label}: calc_run 이벤트 기록', any(e['name'] == 'calc_run' for e in events(page)), None)
    return r


def t9(browser, c, shots):
    # ---- 모바일 390px ----
    ctx, page, errs, popups = open_page(browser, viewport={'width': 390, 'height': 844}, today=TODAY)
    try:
        c.eq('모바일 뷰포트 390px', page.evaluate('window.innerWidth'), 390)
        shot(page, 'mobile-390-top.png', shots, full_page=False)
        # v2: 기본 탭은 쉬운 모드이므로, v1 토큰 계산 검증은 토큰 직접 입력 탭에서 수행한다
        page.click('#tabTokens')
        _responsive_checks(page, c, '모바일 390')
        page.evaluate('window.scrollTo(0, 0)')
        page.locator('#resultPanel').scroll_into_view_if_needed()
        page.evaluate('window.scrollBy(0, -70)')
        shot(page, 'mobile-390-result.png', shots, full_page=False)
        page.locator('#compareSection').scroll_into_view_if_needed()
        shot(page, 'mobile-390-table.png', shots, full_page=False)
        shot(page, 'mobile-390-full.png', shots, full_page=True)
        page.select_option('#modelSelect', GEMINI_KEY)
        c.eq('모바일 gemini 메모 상태 가로 스크롤 없음',
             page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), True)
        page.locator('#modelNote').scroll_into_view_if_needed()
        shot(page, 'mobile-390-gemini-note.png', shots, full_page=False)
        shot(page, 'mobile-390-gemini-full.png', shots, full_page=True)
        page.select_option('#modelSelect', DEFAULT_MODEL)
        page.locator('#packBtn').scroll_into_view_if_needed()
        shot(page, 'mobile-390-pack-clicked.png', shots, full_page=False)
        c.eq('모바일: 페이지 예외 없음', errs, [])
    finally:
        for p in popups:
            try: p.close()
            except Exception: pass
        ctx.close()

    # ---- 데스크톱 1280px ----
    ctx, page, errs, popups = open_page(browser, viewport={'width': 1280, 'height': 900}, today=TODAY)
    try:
        c.eq('데스크톱 뷰포트 1280px', page.evaluate('window.innerWidth'), 1280)
        cols = page.evaluate("getComputedStyle(document.querySelector('.calc-grid')).gridTemplateColumns")
        c.eq('데스크톱: 2컬럼 레이아웃', len(cols.split()), 2)
        page.click('#tabTokens')
        shot(page, 'desktop-1280-top.png', shots, full_page=False)
        _responsive_checks(page, c, '데스크톱 1280')
        page.evaluate('window.scrollTo(0, 0)')
        shot(page, 'desktop-1280-full.png', shots, full_page=True)
        page.select_option('#modelSelect', GEMINI_KEY)
        page.evaluate('window.scrollTo(0, 0)')
        shot(page, 'desktop-1280-gemini-note.png', shots, full_page=False)
        page.select_option('#modelSelect', DEFAULT_MODEL)
        page.locator('#compareSection').scroll_into_view_if_needed()
        shot(page, 'desktop-1280-table.png', shots, full_page=False)
        page.locator('#packSection').scroll_into_view_if_needed()
        shot(page, 'desktop-1280-pack-clicked.png', shots, full_page=False)

        # 실데이터: ChatGPT Plus(verified)는 정상 비교 (미검증 제외 경로는 ⑦ 픽스처가 검증)
        page.select_option('#planSelect', 'openai|chatgpt-plus')
        r = result(page)
        c.eq('실데이터 ChatGPT Plus: confirmed=true', r['confirmed'], True)
        c.eq('실데이터 ChatGPT Plus: 구독 $20', r['sub']['usd'], 20)
        c.check('실데이터 ChatGPT Plus: 확정 비교 제외 아님', '확정 비교에서 제외' not in r['verdict'], r['verdict'])
        c.check('실데이터 ChatGPT Plus: 구독 메모에 재확인 필요 없음', '재확인 필요' not in txt(page, '#planNote'), txt(page, '#planNote'))
        c.eq('실데이터 ChatGPT Plus: 결과 배지 없음', page.locator('#resultBadges').is_visible(), False)
        shot(page, 'desktop-1280-chatgpt-plus.png', shots, selector='#resultPanel')

        # FAQ 2열: 한 칸을 펼쳐도 옆 칸 높이는 그대로
        c.eq('FAQ .faq-list align-items: start', page.evaluate("getComputedStyle(document.querySelector('.faq-list')).alignItems"), 'start')
        items = page.locator('.faq-list > details')
        closed = items.nth(1).bounding_box()['height']
        items.nth(0).locator('summary').click()
        c.eq('FAQ 첫 칸 펼침', items.nth(0).get_attribute('open') is not None, True)
        c.close('FAQ 옆 칸 높이 유지', items.nth(1).bounding_box()['height'], closed, tol=0.5)
        c.eq('데스크톱: 페이지 예외 없음', errs, [])
    finally:
        for p in popups:
            try: p.close()
            except Exception: pass
        ctx.close()


# ---------------------------------------------------------------------------
# 보너스 ⑩ prices.json 로드 실패 → 재확인 필요 + 확정 비교 제외
# ---------------------------------------------------------------------------
def t10(browser, c, shots):
    ctx, page, errs, _ = open_page(browser, abort_prices=True)
    try:
        c.eq('로드 실패 배너 표시', page.locator('#loadError').is_visible(), True)
        c.contains('로드 실패 배너 문구', txt(page, '#loadError'), '재확인 필요')
        c.contains('로드 실패 배너 새 문구', txt(page, '#loadError'), '가격 정보를 불러오지 못했어요')
        c.check('로드 실패 배너에 prices.json 비노출', 'prices.json' not in txt(page, '#loadError'), txt(page, '#loadError')[:300])
        c.contains('헤더 배지 재확인 필요', txt(page, '#dataBadge'), '재확인 필요')
        r = result(page)
        c.eq('로드 실패: 데이터 없음', state(page)['hasData'], False)
        c.eq('로드 실패: validInputs는 true(입력은 정상)', r['validInputs'], True)
        c.eq('로드 실패: confirmed=false', r['confirmed'], False)
        c.contains('로드 실패: 판정 확정 비교 제외', txt(page, '#verdict'), '확정 비교에서 제외')
        c.eq('로드 실패: 결과 배지 표시', page.locator('#resultBadges').is_visible(), True)
        c.contains('로드 실패: 배지에 재확인 필요', txt(page, '#resultBadges'), '재확인 필요')
        c.contains('로드 실패: 손익분기 재확인 필요', txt(page, '#breakEvenValue'), '재확인 필요')
        c.eq('로드 실패: 표 본문 비어 있음', page.locator('#priceTableBody tr').count(), 0)
        c.eq('로드 실패: 페이지 예외 없음', errs, [])
        shot(page, 'desktop-1280-load-failed.png', shots, full_page=False)
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# 보너스 ⑪ 실데이터 무결성 · 카피/메타 계약 · GA4 훅
# ---------------------------------------------------------------------------
def t11(browser, c, shots):
    ctx, page, errs, _ = open_page(browser, today=TODAY)
    try:
        # 메타 · 문구 계약
        c.eq('<title> 계약',
             page.title(),
             'LLM API 요금 계산기 | ChatGPT·Claude·Gemini 구독 vs API, 내 사용량으론 뭐가 쌀까?')
        desc = page.get_attribute('meta[name="description"]', 'content')
        c.eq('description 계약', desc,
             '월 입력·출력 토큰과 환율을 넣으면 모델별 예상 API 비용을 원화로 계산하고, 구독 플랜 가격과 같은 사용량 가정으로 비교합니다. 가격 검증일과 공식 출처를 함께 표시합니다.')
        c.eq('H1 계약', txt(page, 'h1'), '내 사용량으론, 구독이 쌀까 API가 쌀까?')
        c.eq('보조문구 계약', txt(page, '.lede'), '한 달에 쓰는 토큰량을 넣으면 모델별 예상 비용을 원화로 바로 계산해요.')
        c.eq('html lang=ko', page.get_attribute('html', 'lang'), 'ko')
        c.eq('프리셋 3개', page.locator('.chip.preset').count(), 3)
        c.eq('프리셋 이름', [t.strip() for t in page.locator('.chip.preset').all_inner_texts()], ['가벼운 개인', '매일 코딩', '헤비 에이전트'])
        c.eq('GA4_ID 빈 자리', page.evaluate('window.LLMCalc.GA4_ID'), '')
        c.eq('GA4 외부 스크립트 미로드', page.locator('script[src*="googletagmanager"]').count(), 0)
        c.eq('dataLayer 초기화됨', page.evaluate('Array.isArray(window.dataLayer)'), True)
        c.eq('gtag 함수 훅 존재', page.evaluate('typeof window.gtag'), 'function')
        c.contains('로드 성공 시 배너 숨김', str(page.locator('#loadError').is_visible()), 'False')

        # 내부/AI 티 문구가 화면에 노출되지 않음 (푸터 포함)
        visible = page.evaluate('() => document.body.innerText')
        footer = txt(page, '.site-footer')
        for leaked in ['prices.json', '데이터 파일', 'v2는', '가격 데이터(']:
            c.check(f'화면 텍스트에 "{leaked}" 비노출', leaked not in visible, leaked)
            c.check(f'푸터에 "{leaked}" 비노출', leaked not in footer, footer[:300])
        c.contains('푸터 가격 기준 라벨 유지', footer, '가격 기준:')
        c.contains('푸터 텍스트 일반 과금 기준', footer, '텍스트 일반 과금 기준입니다.')

        # v2-8: 내부 ID·이전 표기가 화면에 보이지 않는다 (modelId·tier·planId, 100k, input/output/cacheRead 등)
        for leaked in ['standard-short-272k', 'standard-global', 'standard-paid', 'gpt-6.3-astra',
                       'claude-haiku-5-5', 'chatgpt-go', 'claude-pro', 'google-ai-plus',
                       '100k', '<=', 'input $', 'output $', 'cacheRead', '월결제', '알려주세요', 'Standard tier']:
            c.check(f'화면 텍스트에 "{leaked}" 비노출', leaked not in visible, leaked)
        meta_rows = page.evaluate("""() => {
          const q = (k) => document.querySelector('tr[data-model-key="' + k + '"] .model-meta');
          const api = q('openai|gpt-6.3-astra|standard-short-272k');
          const haikuMeta = q('anthropic|claude-haiku-5-5|standard-global-100k');
          const plan = document.querySelector('tr[data-plan-key="openai|chatgpt-go"]');
          return {api: api ? api.textContent : null, haiku: haikuMeta ? haikuMeta.textContent : null,
                  planMeta: plan ? plan.querySelectorAll('.model-meta').length : -1};
        }""")
        c.eq('비교표 API 메타 사람 읽는 라벨', meta_rows['api'], 'OpenAI · 표준 · 요청당 272,000토큰 이하')
        c.eq('비교표 Haiku 메타 사람 읽는 라벨', meta_rows['haiku'], 'Anthropic · 표준 · 요청당 100,000토큰 이하')
        c.eq('비교표 구독 줄 내부 planId 미표시', meta_rows['planMeta'], 0)

        # 실데이터 검증: 13개 API 전부 유효, 구독 10개 전부 유효
        real = page.evaluate("""() => {
          const st = window.LLMCalc.getState();
          return st;
        }""")
        c.eq('실데이터 hasData', real['hasData'], True)
        valid = page.evaluate("""() => {
          const C = window.LLMCalc;
          const out = {apiValid: 0, apiInvalid: [], subValid: 0, subInvalid: []};
          document.querySelectorAll('#priceTableBody tr').forEach(tr => {
            const k = tr.getAttribute('data-model-key');
            tr.querySelectorAll('.badge-ok').length ? out.apiValid++ : out.apiInvalid.push(k);
          });
          document.querySelectorAll('#planTableBody tr').forEach(tr => {
            const k = tr.getAttribute('data-plan-key');
            tr.querySelectorAll('.badge-ok').length ? out.subValid++ : out.subInvalid.push(k);
          });
          const noteRow = document.querySelector('tr[data-model-key="google|gemini-3.8-flash|standard-paid-promo"]');
          return Object.assign(out, {noteRow: noteRow ? noteRow.textContent : null});
        }""")
        c.eq('실데이터: API 13개 모두 검증 완료', valid['apiValid'], 13)
        c.eq('실데이터: API 무효 0개', valid['apiInvalid'], [])
        c.eq('실데이터: 구독 10개 모두 검증 완료', valid['subValid'], 10)
        c.eq('실데이터: 구독 재확인 필요 0개', valid['subInvalid'], [])
        c.contains('실데이터: gemini-3.8-flash 메모 표시', valid['noteRow'] or '', '2027-01-01')

        # 프리셋 동작: 매일 코딩 → 30M/5M → API $110=154,000원, 구독이 126,000원 저렴
        page.click('#tabTokens')
        page.click('.chip.preset[data-preset="coding"]')
        r = result(page)
        c.eq('프리셋 매일 코딩: 입력 30M', r['inTokens'], 30000000)
        c.eq('프리셋 매일 코딩: 출력 5M', r['outTokens'], 5000000)
        c.eq('프리셋 매일 코딩: API $110=154,000원', r['api']['krw'], 154000)
        c.contains('프리셋 매일 코딩: 구독이 126,000원 저렴', r['verdict'], '구독이 월 126,000원 저렴해요')
        page.click('.chip.preset[data-preset="agent"]')
        r = result(page)
        c.eq('프리셋 헤비 에이전트: 입력 150M', r['inTokens'], 150000000)
        c.eq('프리셋 헤비 에이전트: API $500=700,000원', r['api']['krw'], 700000)
        page.click('.chip.preset[data-preset="light"]')
        r = result(page)
        c.eq('프리셋 가벼운 개인: API 15,400원 복귀', r['api']['krw'], 15400)

        # 환율 직접 수정: 1400 → 1500이면 원화만 비례
        page.fill('#fxRate', '1500')
        r = result(page)
        c.eq('환율 1500: API 3M*2+0.5M*10=$11 → 16,500원', r['api']['krw'], 16500)
        c.eq('환율 1500: 구독 $20 → 30,000원', r['sub']['krw'], 30000)
        c.eq('환율 1500: 차이 +13,500원', txt(page, '#diffKrw'), '+13,500원')
        page.fill('#fxRate', '1400')

        # FAQ 소제목 3개 이상
        faq = txt(page, '.faq')
        for q in ['토큰 100만 개는 얼마인가요?', '구독하면 API도 무료인가요?', '환율이 바뀌면 비용은 어떻게 달라지나요?']:
            c.contains(f'FAQ "{q}"', faq, q)

        # 이벤트 파라미터 확인: dataLayer에도 쌓이는지
        dl_events = page.evaluate("""() => window.dataLayer.filter(a => a && a[0] === 'event').map(a => a[1])""")
        c.check('gtag 이벤트가 dataLayer에 기록됨', 'calc_run' in dl_events, dl_events[-5:])
        c.eq('페이지 예외 없음', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑫(v2) 쉬운 모드(대화량으로 계산) 기본 탭 · 환산 정확도 · 탭 전환 · 토큰으로 미세 조정
# ---------------------------------------------------------------------------
def t12(browser, c, shots):
    ctx, page, errs, _ = open_page(browser, today=TODAY)
    try:
        st0 = state(page)
        c.eq('기본 입력 모드 easy', st0['mode'], 'easy')
        c.eq('기본 탭 aria-selected true', page.get_attribute('#tabEasy', 'aria-selected'), 'true')
        c.eq('토큰 탭 aria-selected false', page.get_attribute('#tabTokens', 'aria-selected'), 'false')
        c.eq('쉬운 모드 패널 보임', page.locator('#panelEasy').is_visible(), True)
        c.eq('토큰 패널 숨김', page.locator('#panelTokens').is_visible(), False)
        c.eq('탭 1 라벨', txt(page, '#tabEasy'), '대화량으로 계산 (쉬운 모드)')
        c.eq('탭 2 라벨', txt(page, '#tabTokens'), '토큰 직접 입력')
        c.eq('하루 질문 횟수 기본 20', page.input_value('#dailyQuestions'), '20')
        c.eq('한 달 사용 일수 기본 25', page.input_value('#daysPerMonth'), '25')
        c.eq('기본 대화 길이 short', page.evaluate("document.querySelector('input[name=chatLength]:checked').value"), 'short')
        c.eq('하루 질문 슬라이더 0~200', [page.get_attribute('#dailyQuestionsRange', 'min'), page.get_attribute('#dailyQuestionsRange', 'max')], ['0', '200'])
        c.eq('한 달 사용 일수 슬라이더 1~31', [page.get_attribute('#daysPerMonthRange', 'min'), page.get_attribute('#daysPerMonthRange', 'max')], ['1', '31'])

        ltxt = page.locator('.length-field').inner_text()
        for needle in ['짧은 채팅', '질문 ~300 토큰 · 답변 ~400 토큰', '긴 글·요약', '질문 ~1,500 토큰 · 답변 ~800 토큰', '코딩·문서 작업', '질문 ~4,000 토큰 · 답변 ~1,500 토큰']:
            c.contains(f'대화 길이 옵션 "{needle}"', ltxt, needle)
        c.contains('가정치 고지', txt(page, '#easyAssumption'), '가정치')
        c.contains('실제 사용량·컨텍스트 누적 고지', txt(page, '#easyAssumption'), '컨텍스트 누적')

        # 기본 환산: 20회 × 25일 × 300/400 = 150,000 / 200,000
        prev = txt(page, '#easyPreview')
        c.contains('미리보기 월 예상 입력', prev, '월 예상 입력 150,000 토큰')
        c.contains('미리보기 출력 200,000', prev, '출력 200,000 토큰')
        c.eq('미리보기 data-in-tokens', page.get_attribute('#easyPreview', 'data-in-tokens'), '150000')
        c.eq('미리보기 data-out-tokens', page.get_attribute('#easyPreview', 'data-out-tokens'), '200000')
        c.eq('버튼 라벨', txt(page, '#toTokenModeBtn'), '토큰 직접 입력으로 넘겨서 미세 조정')

        load_fixture(page, dataset(), tokens_mode=False)
        r = result(page)
        c.eq('쉬운 모드 결과 mode=easy', r['mode'], 'easy')
        c.eq('기본 환산 입력 150,000', r['inTokens'], 150000)
        c.eq('기본 환산 출력 200,000', r['outTokens'], 200000)
        c.close('기본 API $2.30', r['api']['usd'], 2.3)
        c.close('기본 API 3,220원', r['api']['krw'], 3220.0)
        c.eq('화면 API 비용 3,220원', txt(page, '#apiCostKrw'), '3,220원')
        c.contains('판정 API가 월 24,780원 저렴', r['verdict'], 'API가 월 24,780원 저렴해요')

        # 하루 질문 10, 30일, 긴 글·요약 (1,500/800) → 450,000 / 240,000
        page.fill('#dailyQuestions', '10')
        page.fill('#daysPerMonth', '30')
        page.check('input[name="chatLength"][value="long"]')
        r = result(page)
        c.eq('10회·30일·긴글 입력 450,000', r['inTokens'], 450000)
        c.eq('10회·30일·긴글 출력 240,000', r['outTokens'], 240000)
        c.close('긴글 API $3.30', r['api']['usd'], 3.3)
        c.eq('긴글 API 4,620원', r['api']['krw'], 4620.0)
        prev = txt(page, '#easyPreview')
        c.contains('긴글 미리보기 입력 450,000', prev, '450,000')
        c.contains('긴글 미리보기 출력 240,000', prev, '240,000')

        # 슬라이더 → 숫자 입력 동기화
        page.evaluate("() => { const el = document.getElementById('dailyQuestionsRange'); el.value = '25'; el.dispatchEvent(new Event('input', {bubbles: true})); }")
        c.eq('슬라이더 → 질문 횟수 동기화', page.input_value('#dailyQuestions'), '25')
        c.eq('슬라이더 변경 반영 25×30×1500=1,125,000', result(page)['inTokens'], 1125000)

        # 코딩·문서 작업 20회 × 25일 → 2,000,000 / 750,000
        page.fill('#dailyQuestions', '20')
        page.fill('#daysPerMonth', '25')
        page.check('input[name="chatLength"][value="coding"]')
        r = result(page)
        c.eq('코딩 20회·25일 입력 2,000,000', r['inTokens'], 2000000)
        c.eq('코딩 20회·25일 출력 750,000', r['outTokens'], 750000)
        c.close('코딩 API $11.50', r['api']['usd'], 11.5)
        c.eq('코딩 API 16,100원', txt(page, '#apiCostKrw'), '16,100원')

        # "토큰 직접 입력으로 넘겨서 미세 조정" 버튼
        page.click('#toTokenModeBtn')
        c.eq('탭 전환 → 토큰 모드', state(page)['mode'], 'tokens')
        c.eq('토큰 패널 보임', page.locator('#panelTokens').is_visible(), True)
        c.eq('쉬운 패널 숨김', page.locator('#panelEasy').is_visible(), False)
        c.eq('inputTokens 로 넘김 = 2 (M)', page.input_value('#inputTokens'), '2')
        c.eq('outputTokens 로 넘김 = 0.75 (M)', page.input_value('#outputTokens'), '0.75')
        r2 = result(page)
        c.eq('넘긴 뒤 입력 토큰 동일', r2['inTokens'], 2000000)
        c.eq('넘긴 뒤 출력 토큰 동일', r2['outTokens'], 750000)
        c.eq('넘긴 뒤 API 비용 동일', r2['api']['krw'], r['api']['krw'])

        # 토큰 직접 미세 조정
        page.fill('#inputTokens', '3')
        c.eq('미세 조정 후 입력 3,000,000', result(page)['inTokens'], 3000000)

        # 탭 클릭으로 쉬운 모드 복귀 (쉬운 입력값 유지)
        page.click('#tabEasy')
        c.eq('탭 클릭 복귀 easy', state(page)['mode'], 'easy')
        c.eq('복귀 시 easy 값 유지 2,000,000', result(page)['inTokens'], 2000000)

        # 쉬운 모드 검증: 한 달 사용 일수 32 → 차단
        page.fill('#daysPerMonth', '32')
        r3 = result(page)
        c.eq('일수 32 범위 초과 차단', r3['validInputs'], False)
        c.eq('결과 오류 표시', page.locator('#resultError').is_visible(), True)
        c.contains('일수 오류 안내', page.locator('#daysPerMonthError').inner_text(), '1~31')
        c.eq('미세조정 버튼 비활성', page.locator('#toTokenModeBtn').is_disabled(), True)
        page.fill('#daysPerMonth', '25')
        c.eq('일수 복구 후 계산 재개', result(page)['validInputs'], True)
        c.eq('미세조정 버튼 재활성', page.locator('#toTokenModeBtn').is_disabled(), False)
        c.eq('쉬운 모드 pageerror 0', errs, [])
        shot(page, 'v2-easy-desktop-1280.png', shots, full_page=False)
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑬(v2) "내 토큰 사용량 어디서 보나요?" 접이식 가이드 렌더링 + FAQ 연결
# ---------------------------------------------------------------------------
def t13(browser, c, shots):
    ctx, page, errs, _ = open_page(browser, today=TODAY)
    try:
        c.eq('가이드가 입력 패널 안에 있음', page.locator('.inputs-panel #tokenUsageGuide').count(), 1)
        c.eq('가이드 summary 문구', txt(page, '#tokenUsageGuide summary'), '내 토큰 사용량 어디서 보나요?')
        c.eq('가이드 기본 접힘(open=false)', page.evaluate("document.getElementById('tokenUsageGuide').open"), False)
        c.eq('접힌 상태 본문 안 보임', page.locator('#tokenUsageGuide .token-guide-body').is_visible(), False)

        page.click('#tokenUsageGuide summary')
        c.eq('클릭 후 펼쳐짐', page.evaluate("document.getElementById('tokenUsageGuide').open"), True)
        c.eq('펼친 본문 보임', page.locator('#tokenUsageGuide .token-guide-body').is_visible(), True)
        body = txt(page, '#tokenUsageGuide')
        for needle in ['OpenAI API', 'Anthropic API', 'Google AI Studio', '로그인 필요', '구독만', 'API 사용량이 0원', '숫자가 안 뜹니다', '대화량으로 계산']:
            c.contains(f'가이드 문구 "{needle}"', body, needle)

        links = page.eval_on_selector_all('#tokenUsageGuide a', "els => els.map(a => ({href: a.getAttribute('href'), text: a.innerText.trim(), target: a.target, rel: a.rel}))")
        hrefs = [l['href'] for l in links]
        for url in ['https://platform.openai.com/usage', 'https://platform.claude.com/settings/usage', 'https://console.anthropic.com/', 'https://aistudio.google.com/']:
            c.check(f'공식 사용량 링크 {url}', url in hrefs, hrefs)
        ext = [l for l in links if l['href'].startswith('https://')]
        c.check('외부 링크 모두 새 탭 + noopener', all(l['target'] == '_blank' and 'noopener' in (l['rel'] or '') for l in ext), ext)
        c.contains('가이드에서 쉬운 모드로 연결', body, '대화량으로 계산')

        # FAQ 연결
        faq_summaries = [t.strip() for t in page.locator('.faq summary').all_inner_texts()]
        c.check('FAQ에 "내 토큰 사용량 어디서 보나요?" 질문', '내 토큰 사용량 어디서 보나요?' in faq_summaries, faq_summaries)
        c.check('FAQ에서 가이드로 가는 링크', page.locator('.faq a[href="#tokenUsageGuide"]').count() >= 1, page.locator('.faq a[href="#tokenUsageGuide"]').count())
        faq_txt = page.locator('.faq').text_content()
        for needle in ['내 토큰 사용량 어디서 보나요?', 'platform.openai.com/usage', 'platform.claude.com/settings/usage', 'aistudio.google.com']:
            c.contains(f'FAQ 토큰 안내 "{needle}"', faq_txt, needle)
        c.eq('가이드 pageerror 0', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑭(v2) Gemini 3.8 Flash 기준일 단가 토글 (2026-12-31까지 특가 ↔ 2027-01-01부터 정상가)
# ---------------------------------------------------------------------------
def t14(browser, c, shots):
    ctx, page, errs, _ = open_page(browser, today=TODAY)
    try:
        page.evaluate("() => window.LLMCalc.setInputs({in:'3', out:'0.5', inUnit:'M', outUnit:'M', fx:'1400'})")
        page.select_option('#modelSelect', GEMINI_KEY)
        c.eq('기준일 토글 표시', page.locator('#geminiBasisToggle').is_visible(), True)
        c.eq('기본 기준일 auto → promo (2026-12-22)', state(page)['resolvedBasisId'], 'promo')
        c.eq('promo 버튼 aria-pressed true', page.get_attribute('#geminiBasisToggle .basis-btn[data-basis="promo"]', 'aria-pressed'), 'true')
        c.eq('기준일 버튼 2개', page.locator('#geminiBasisToggle .basis-btn').count(), 2)
        btxt = page.locator('#geminiBasisToggle').inner_text()
        for needle in ['2026-12-31까지 특가', '입 $0.75 / 출 $3.75', '2027-01-01부터 정상가', '입 $1.5 / 출 $7.5', '선택 기준일 단가의 월 환산']:
            c.contains(f'기준일 토글 문구 "{needle}"', btxt, needle)

        r = result(page)
        c.close('특가 API 3M*0.75+0.5M*3.75=$4.125', r['api']['usd'], 4.125)
        c.eq('특가 화면 5,775원', txt(page, '#apiCostKrw'), '5,775원')

        # 2027-01-01부터 정상가로 전환
        page.click('#geminiBasisToggle .basis-btn[data-basis="regular"]')
        c.eq('regular 선택 state', state(page)['priceBasis'], 'regular')
        c.eq('regular 버튼 aria-pressed true', page.get_attribute('#geminiBasisToggle .basis-btn[data-basis="regular"]', 'aria-pressed'), 'true')
        r = result(page)
        c.close('정상가 API 3M*1.5+0.5M*7.5=$8.25', r['api']['usd'], 8.25)
        c.eq('정상가 KRW 11,550원', r['api']['krw'], 11550.0)
        c.eq('정상가 화면 11,550원', txt(page, '#apiCostKrw'), '11,550원')
        c.contains('결과 출처에 적용 단가', txt(page, '#resultSources'), '2027-01-01부터 정상가')
        c.contains('결과 출처에 선택 기준일 단가의 월 환산', txt(page, '#resultSources'), '선택 기준일 단가의 월 환산')
        row = page.locator('tr[data-model-key="google|gemini-3.8-flash|standard-paid-promo"]')
        c.eq('표 입력 단가 $1.5 반영', trow(row.locator('td[data-label="입력 ($/1M)"]')), '$1.5')
        c.eq('표 출력 단가 $7.5 반영', trow(row.locator('td[data-label="출력 ($/1M)"]')), '$7.5')

        # 다시 특가로 전환
        page.click('#geminiBasisToggle .basis-btn[data-basis="promo"]')
        r = result(page)
        c.close('특가 복귀 API $4.125', r['api']['usd'], 4.125)
        c.eq('특가 복귀 화면 5,775원', txt(page, '#apiCostKrw'), '5,775원')
        row = page.locator('tr[data-model-key="google|gemini-3.8-flash|standard-paid-promo"]')
        c.eq('표 입력 단가 $0.75 복귀', trow(row.locator('td[data-label="입력 ($/1M)"]')), '$0.75')

        # 다른 모델 선택 시 토글 숨김
        page.select_option('#modelSelect', DEFAULT_MODEL)
        c.eq('다른 모델에서 기준일 토글 숨김', page.locator('#geminiBasisToggle').is_visible(), False)

        # auto 기준일: 2027-01-01 → regular, 2026-12-31 → promo
        page.evaluate("() => window.LLMCalc.setPriceBasis('auto')")
        page.select_option('#modelSelect', GEMINI_KEY)
        page.evaluate("() => window.LLMCalc.setToday('2027-01-01')")
        c.eq('2027-01-01 auto → regular', state(page)['resolvedBasisId'], 'regular')
        c.close('2027-01-01 기본 정상가 $8.25', result(page)['api']['usd'], 8.25)
        page.evaluate("() => window.LLMCalc.setToday('2026-12-31')")
        c.eq('2026-12-31 auto → promo', state(page)['resolvedBasisId'], 'promo')
        c.close('2026-12-31 기본 특가 $4.125', result(page)['api']['usd'], 4.125)

        # datePricing 검증: 잘못된 기준일 단가는 재확인 필요
        bad = page.evaluate("""() => {
          const base = {provider:'t', modelId:'dp-model', displayName:'DP', tier:'s', currency:'USD', unitTokens:1000000,
            input:1, output:2, cacheRead:null, cacheWrite:null, verifiedAt:'2026-12-22', sourceUrl:'https://example.com', status:'verified'};
          const badRec = Object.assign({}, base, {datePricing:[{id:'a', label:'A', input:1, output:2}]});
          const badRec2 = Object.assign({}, base, {datePricing:[{id:'a', label:'A', from:'2026-13-99', input:1, output:2},{id:'b', label:'B', input:2, output:4}]});
          return [window.LLMCalc.validateRecords([badRec], 'api', '2026-12-22')[0],
                  window.LLMCalc.validateRecords([badRec2], 'api', '2026-12-22')[0]].map(e => ({valid: e.valid, reasons: e.reasons}));
        }""")
        c.eq('datePricing 항목 1개 → 무효', bad[0]['valid'], False)
        c.check('datePricing 오류 사유', any('datePricing' in r for r in bad[0]['reasons']), bad[0]['reasons'])
        c.eq('datePricing 날짜 형식 오류 → 무효', bad[1]['valid'], False)
        c.eq('기준일 토글 pageerror 0', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑮(v2) 팀 검수 4건 문구 — Short/100k 가정 · 출력 라벨 · 구독 API 크레딧 차감 전 비교
# ---------------------------------------------------------------------------
def t15(browser, c, shots):
    ctx, page, errs, _ = open_page(browser, today=TODAY)
    try:
        # ③ 출력 토큰 라벨
        page.click('#tabTokens')
        c.eq('출력 토큰 라벨 정확히', txt(page, 'label[for="outputTokens"]'), '월 과금 출력 토큰 (추론 포함 시 합산)')

        # ① 모든 요청이 Short / 100k 이하 가정 (입력 영역 바로 아래, 눈에 띄게)
        c.eq('Short/100k 고지 표시', page.locator('#shortContextNotice').is_visible(), True)
        c.eq('Short/100k 고지가 입력 패널 안', page.locator('.inputs-panel #shortContextNotice').count(), 1)
        notice = txt(page, '#shortContextNotice')
        for needle in ['모든 요청이 Short', '100,000토큰 이하', '가정', 'Long', '초과 구간']:
            c.contains(f'Short/100k 고지 "{needle}"', notice, needle)

        # ④ 구독 API 크레딧 차감 전 비교 + ① 결과 고지 (결과 패널 하단 noticeBox)
        c.eq('고지 박스가 결과 패널 안', page.locator('#resultPanel #noticeBox').count(), 1)
        nbox = txt(page, '#noticeBox')
        for needle in ['구독 API 크레딧 차감 전 비교', 'Claude Max', 'Claude Ultra', '$100', '$200', '100,000토큰 이하', 'Short', '추론 포함 시 합산', 'Long']:
            c.contains(f'결과 고지 "{needle}"', nbox, needle)
        c.eq('결과 고지 박스 표시', page.locator('#noticeBox').is_visible(), True)
        c.eq('문구 4건 pageerror 0', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑯(v2) PWA — manifest·아이콘·서비스 워커 등록 오류 0 · _headers(Cloudflare Pages)
# ---------------------------------------------------------------------------
def t16(browser, c, shots):
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, locale='ko-KR')
    page = ctx.new_page()
    page_errors = []
    console_errors = []
    page.on('pageerror', lambda e: page_errors.append(str(e)))
    # 오프라인 안내 문서에서 Chrome이 자동 요청하는 /favicon.ico 의 504만 제외한다(글꼴 등 다른 504는 실패로 잡는다)
    page.on('console', lambda m: console_errors.append(m.text) if m.type == 'error' and not (
        '504 (Offline)' in m.text and m.location.get('url') == f'{BASE}/favicon.ico') else None)
    ctx.route(FX_PATTERN, lambda route: fulfill_fx(route))  # 테스트는 실제 외부 호출을 하지 않는다
    try:
        page.goto(f'{BASE}/?today={TODAY}', wait_until='load')
        wait_ready(page)

        c.eq('theme-color meta #2563eb', page.get_attribute('meta[name="theme-color"]', 'content'), '#2563eb')
        manifest_href = page.evaluate("document.querySelector('link[rel=\"manifest\"]').href")
        c.check('manifest 링크 연결', manifest_href.endswith('/manifest.json'), manifest_href)
        apple_href = page.evaluate("document.querySelector('link[rel=\"apple-touch-icon\"]').href")
        c.check('apple-touch-icon 연결', apple_href.endswith('/icons/apple-touch-icon.png'), apple_href)
        c.eq('apple-mobile-web-app-capable', page.get_attribute('meta[name="apple-mobile-web-app-capable"]', 'content'), 'yes')

        m = page.evaluate("async () => (await fetch(document.querySelector('link[rel=\"manifest\"]').href)).json()")
        c.eq('manifest name', m.get('name'), 'LLM API 요금 계산기')
        c.eq('manifest short_name', m.get('short_name'), 'LLM 계산기')
        c.eq('manifest display', m.get('display'), 'standalone')
        c.eq('manifest theme_color', m.get('theme_color'), '#2563eb')
        c.eq('manifest background_color', m.get('background_color'), '#ffffff')
        c.eq('manifest start_url 상대경로', m.get('start_url'), './')
        c.eq('manifest scope 상대경로', m.get('scope'), './')
        icons = m.get('icons') or []
        c.eq('manifest 아이콘 4개', len(icons), 4)
        c.eq('manifest 아이콘 사이즈 192/512', sorted({i.get('sizes') for i in icons}), ['192x192', '512x512'])
        purposes = sorted({i.get('purpose') for i in icons})
        c.check('manifest 아이콘 purpose any+maskable', 'any' in purposes and 'maskable' in purposes, purposes)
        c.check('manifest 아이콘 src 상대경로 icons/', all(str(i.get('src', '')).startswith('icons/') for i in icons), [i.get('src') for i in icons])

        for ic in icons:
            with urllib.request.urlopen(BASE + '/' + ic['src'], timeout=15) as r:
                data = r.read()
                status = r.status
            w, h = struct.unpack('>II', data[16:24]) if data[:8] == b'\x89PNG\r\n\x1a\n' else (0, 0)
            c.check(f"아이콘 {ic['src']} 200·PNG {ic['sizes']}", status == 200 and f'{w}x{h}' == ic['sizes'], {'status': status, 'dim': f'{w}x{h}'})
        with urllib.request.urlopen(BASE + '/icons/apple-touch-icon.png', timeout=15) as r:
            adata = r.read()
        aw, ah = struct.unpack('>II', adata[16:24])
        c.eq('apple-touch-icon 180x180', (aw, ah), (180, 180))

        headers_txt = urllib.request.urlopen(BASE + '/_headers', timeout=15).read().decode('utf-8')
        for needle in ['X-Content-Type-Options: nosniff', 'X-Frame-Options: DENY', 'Referrer-Policy:', 'Permissions-Policy:', '/prices.json', 'Cache-Control: no-cache, must-revalidate']:
            c.contains(f'_headers "{needle}"', headers_txt, needle)

        # 서비스 워커 등록
        page.wait_for_function("() => window.LLMCalc.getState().swRegistered === true", timeout=15000)
        st = state(page)
        c.eq('서비스 워커 등록 성공', st['swRegistered'], True)
        c.eq('서비스 워커 등록 오류 없음', st['swError'], None)
        c.eq('앱 SW 캐시 힌트 = llm-calc-v2-18', page.evaluate('window.LLMCalc.constants.SW_CACHE_HINT'), 'llm-calc-v2-18')
        sw_txt = urllib.request.urlopen(BASE + '/sw.js', timeout=15).read().decode('utf-8')
        c.contains('sw.js CACHE_NAME = llm-calc-v2-18', sw_txt, "const CACHE_NAME = 'llm-calc-v2-18';")
        regs = page.evaluate("async () => (await navigator.serviceWorker.getRegistrations()).map(r => ({scope: r.scope, ok: !!(r.active || r.waiting || r.installing)}))")
        c.check('getRegistrations ≥ 1', len(regs) >= 1, regs)
        c.check('SW scope = 로컬 루트', any(r['scope'].rstrip('/') == BASE.rstrip('/') for r in regs), regs)
        page.wait_for_function("async () => { const r = await navigator.serviceWorker.ready; return !!(r && (r.active || r.waiting)); }", timeout=15000)
        cache_info = page.evaluate("""async () => {
          const keys = await caches.keys();
          const out = {keys, urls: []};
          if (keys.length) {
            const cache = await caches.open(keys[0]);
            const reqs = await cache.keys();
            out.urls = reqs.map(r => new URL(r.url).pathname);
          }
          return out;
        }""")
        urls = cache_info['urls']
        c.check('SW 캐시 생성', len(cache_info['keys']) >= 1, cache_info['keys'])
        c.check('SW 캐시 이름 llm-calc-v2-18 포함', 'llm-calc-v2-18' in cache_info['keys'], cache_info['keys'])
        for asset in ['/index.html', '/styles.css', '/app.js', '/manifest.json', '/icons/icon-192.png', '/icons/icon-512.png', '/icons/icon-maskable-192.png', '/icons/icon-maskable-512.png']:
            c.check(f'사전 캐시에 {asset}', any(u.endswith(asset) for u in urls), urls)
        c.check('prices.json은 사전 캐시에 없음(네트워크 우선)', not any(u.endswith('/prices.json') for u in urls), urls)

        # 새로고침(서비스 워커 제어) 후 prices.json 성공 시 캐시에 저장되는지 확인
        page.reload(wait_until='load')
        wait_ready(page)
        page.wait_for_timeout(800)
        cached_after = page.evaluate("""async () => {
          const keys = await caches.keys();
          for (const k of keys) {
            const cache = await caches.open(k);
            const reqs = await cache.keys();
            if (reqs.some(r => new URL(r.url).pathname.endsWith('/prices.json'))) return true;
          }
          return false;
        }""")
        c.eq('SW가 prices.json을 네트워크에서 가져와 캐시함', cached_after, True)

        # 오프라인 문서 폴백: 문서별 캐시 → 앱 셸(/) → 미캐시 문서는 간결한 오프라인 안내(index.html 계산기 아님)
        c.contains('sw.js: 오프라인 안내 문서', sw_txt, 'function offlineDocument()')
        c.check('sw.js: 미캐시 문서에 index.html 무조건 폴백 없음', 'networkFirst(req, ' not in sw_txt, None)
        page.goto(f'{BASE}/faq/', wait_until='load')
        page.wait_for_timeout(400)
        active_cache = page.evaluate("async () => (await caches.keys()).filter((k) => k.startsWith('llm-calc-'))[0]")
        c.check('활성 llm-calc 캐시 1개', bool(active_cache), active_cache)
        cached_paths = page.evaluate("async (n) => (await (await caches.open(n)).keys()).map((r) => new URL(r.url).pathname)", active_cache)
        c.check('온라인에서 연 문서를 개별 캐시 /faq/', any(p in ('/faq/', '/faq/index.html') for p in cached_paths), cached_paths)
        ctx.set_offline(True)
        page.reload(wait_until='load')
        c.eq('오프라인 문서별 캐시: FAQ 문서 그대로', page.locator('h1').first.inner_text().strip(), '자주 묻는 질문')
        page.goto(f'{BASE}/?today={TODAY}', wait_until='load')
        wait_ready(page)
        c.eq('오프라인 앱 셸: 계산기 열림', page.locator('#tabTokens').count(), 1)
        resp = page.goto(f'{BASE}/privacy', wait_until='load')
        c.eq('미캐시 문서 오프라인 응답 503', resp.status if resp else None, 503)
        notice = page.locator('body').inner_text()
        c.contains('미캐시 문서: 간결한 오프라인 안내', notice, '오프라인 상태예요')
        c.eq('미캐시 문서: 계산기 미제공', page.locator('#tabTokens').count(), 0)
        c.check('미캐시 문서: 앱 면책 문구 없음', '비공식 독립 도구' not in notice, notice[:300])
        ctx.set_offline(False)

        c.eq('페이지 예외 0건', page_errors, [])
        c.eq('콘솔 오류 0건 (오프라인 503 문서 응답 로그 제외)', [e for e in console_errors if '503 (Offline)' not in e], [])
        c.check('콘솔 503 로그는 오프라인 안내 문서 응답뿐', all('503 (Offline)' in e for e in console_errors), console_errors)
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑰(v2) v2 UI 모바일 390·데스크톱 1280 가로 스크롤 0 (쉬운 모드·가이드 펼침·기준일 토글)
# ---------------------------------------------------------------------------
def t17(browser, c, shots):
    def dims(page):
        return page.evaluate("() => ({iw: window.innerWidth, dw: document.documentElement.scrollWidth, bw: document.body.scrollWidth})")

    # ---- 모바일 390px ----
    ctx, page, errs, _ = open_page(browser, viewport={'width': 390, 'height': 844}, today=TODAY)
    try:
        page.evaluate('window.scrollTo(0, 0)')
        shot(page, 'v2-mobile-390-top.png', shots, full_page=False)
        d = dims(page)
        c.check('v2 모바일 390 쉬운 모드: 가로 스크롤 없음', d['dw'] <= d['iw'] and d['bw'] <= d['iw'], d)
        c.eq('v2 모바일 390: 쉬운 모드 패널 보임', page.locator('#panelEasy').is_visible(), True)
        page.click('#tokenUsageGuide summary')
        page.wait_for_timeout(100)
        d = dims(page)
        c.check('v2 모바일 390 가이드 펼침: 가로 스크롤 없음', d['dw'] <= d['iw'] and d['bw'] <= d['iw'], d)
        page.click('#tokenUsageGuide summary')
        page.click('#tabTokens')
        page.select_option('#modelSelect', GEMINI_KEY)
        page.wait_for_timeout(100)
        c.eq('v2 모바일 390: 기준일 토글 보임', page.locator('#geminiBasisToggle').is_visible(), True)
        d = dims(page)
        c.check('v2 모바일 390 기준일 토글: 가로 스크롤 없음', d['dw'] <= d['iw'] and d['bw'] <= d['iw'], d)
        page.click('#geminiBasisToggle .basis-btn[data-basis="regular"]')
        page.wait_for_timeout(100)
        d = dims(page)
        c.check('v2 모바일 390 정상가 전환: 가로 스크롤 없음', d['dw'] <= d['iw'] and d['bw'] <= d['iw'], d)
        page.locator('#geminiBasisToggle').scroll_into_view_if_needed()
        shot(page, 'v2-mobile-390-gemini-toggle.png', shots, full_page=False)
        page.evaluate('window.scrollTo(0, 0)')
        shot(page, 'v2-mobile-390-full.png', shots, full_page=True)
        c.eq('v2 모바일 390: pageerror 0', errs, [])
    finally:
        ctx.close()

    # ---- 데스크톱 1280px ----
    ctx, page, errs, _ = open_page(browser, viewport={'width': 1280, 'height': 900}, today=TODAY)
    try:
        page.evaluate('window.scrollTo(0, 0)')
        shot(page, 'v2-desktop-1280-top.png', shots, full_page=False)
        d = dims(page)
        c.check('v2 데스크톱 1280 쉬운 모드: 가로 스크롤 없음', d['dw'] <= d['iw'] and d['bw'] <= d['iw'], d)
        page.click('#tokenUsageGuide summary')
        page.wait_for_timeout(100)
        d = dims(page)
        c.check('v2 데스크톱 1280 가이드 펼침: 가로 스크롤 없음', d['dw'] <= d['iw'] and d['bw'] <= d['iw'], d)
        page.click('#tokenUsageGuide summary')
        page.click('#tabTokens')
        page.select_option('#modelSelect', GEMINI_KEY)
        page.wait_for_timeout(100)
        d = dims(page)
        c.check('v2 데스크톱 1280 기준일 토글: 가로 스크롤 없음', d['dw'] <= d['iw'] and d['bw'] <= d['iw'], d)
        shot(page, 'v2-desktop-1280-gemini-toggle.png', shots, full_page=False)
        page.evaluate('window.scrollTo(0, 0)')
        shot(page, 'v2-desktop-1280-full.png', shots, full_page=True)
        c.eq('v2 데스크톱 1280: pageerror 0', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑱(v2-4) 환율 자동 갱신 · 폴백 · 수동 우선 · SW 비캐시
# ---------------------------------------------------------------------------
FX_PATTERN = 'https://api.frankfurter.dev/**'
FX_URL = 'https://api.frankfurter.dev/v1/latest?from=USD&to=KRW'
FX_OK = {'amount': 1, 'base': 'USD', 'date': '2026-12-22', 'rates': {'KRW': 1338.88}}
FX_CACHE = {'rate': 1350.4, 'date': '2026-12-19', 'fetchedAt': '2026-12-19T00:00:00.000Z'}


def fulfill_fx(route, body=None, status=200):
    route.fulfill(status=status, content_type='application/json',
                  headers={'Access-Control-Allow-Origin': '*'},
                  body=body if isinstance(body, str) else json.dumps(body or FX_OK))


def open_fx(browser, handler, cache=None):
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, locale='ko-KR')
    if cache is not None:
        ctx.add_init_script(f"localStorage.setItem('llmcalc.fx', {json.dumps(json.dumps(cache))})")
    requests = []

    def route(r):
        requests.append(r.request.url)
        handler(r)

    ctx.route(FX_PATTERN, route)
    page = ctx.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(f'{BASE}/?today={TODAY}', wait_until='load')
    wait_ready(page)
    return ctx, page, errors, requests


def fx_view(page):
    return page.evaluate("""() => ({
      value: document.querySelector('#fxRate').value,
      note: document.querySelector('#fxNote').textContent,
      fx: window.LLMCalc.getResult().fx,
      cache: JSON.parse(localStorage.getItem('llmcalc.fx')),
    })""")


def t18(browser, c, shots):
    # 성공
    ctx, page, errs, reqs = open_fx(browser, fulfill_fx)
    try:
        page.wait_for_function("document.querySelector('#fxRate').value === '1338.88'", timeout=8000)
        v = fx_view(page)
        c.eq('요청 URL', reqs[:1], [FX_URL])
        c.eq('성공: 입력값', v['value'], '1338.88')
        c.eq('성공: 계산에 반영', v['fx'], 1338.88)
        c.eq('성공: 안내 줄', v['note'], '환율 1,339원/USD · 2026-12-22 기준')
        c.eq('성공: 캐시 rate', v['cache']['rate'], 1338.88)
        c.eq('성공: 캐시 date', v['cache']['date'], '2026-12-22')
        c.check('성공: 캐시 fetchedAt', str(v['cache'].get('fetchedAt', '')).endswith('Z'), v['cache'])
        r = result(page)
        c.close('성공: 원화 = USD × 환율', r['api']['krw'], r['api']['usd'] * 1338.88)
        shot(page, 'v2-4-fx-live-390.png', shots, full_page=True)

        # SW 제어 상태에서도 외부 환율 응답은 캐시에 남지 않는다
        page.wait_for_function("() => window.LLMCalc.getState().swRegistered === true", timeout=15000)
        page.reload(wait_until='load')
        wait_ready(page)
        page.wait_for_timeout(800)
        c.eq('SW가 페이지를 제어', page.evaluate('!!navigator.serviceWorker.controller'), True)
        c.check('SW 제어 상태에서 환율 재요청', len(reqs) >= 2, reqs)
        urls = page.evaluate("""async () => {
          const out = [];
          for (const k of await caches.keys()) for (const r of await (await caches.open(k)).keys()) out.push(r.url);
          return out;
        }""")
        c.check('SW 캐시에 환율 요청 없음', len(urls) > 0 and not any('frankfurter' in u for u in urls), urls)
        c.eq('페이지 예외 0건', errs, [])
    finally:
        ctx.close()

    abort = lambda r: r.abort()
    failures = [
        ('네트워크 오류', abort),
        ('HTTP 500', lambda r: fulfill_fx(r, status=500)),
        ('JSON 아님', lambda r: fulfill_fx(r, body='<html>')),
        ('KRW 문자열', lambda r: fulfill_fx(r, body={'date': '2026-12-22', 'rates': {'KRW': '1338'}})),
        ('KRW 음수', lambda r: fulfill_fx(r, body={'date': '2026-12-22', 'rates': {'KRW': -1}})),
        ('rates 없음', lambda r: fulfill_fx(r, body={'date': '2026-12-22'})),
        ('날짜 형식 오류', lambda r: fulfill_fx(r, body={'date': '22/12/2026', 'rates': {'KRW': 1338.88}})),
    ]
    for label, handler in failures:
        for cache in (FX_CACHE, None):
            ctx, page, errs, _ = open_fx(browser, handler, cache)
            try:
                page.wait_for_timeout(500)
                v = fx_view(page)
                if cache:
                    c.eq(f'{label}+캐시: 값·안내', (v['value'], v['note']), ('1350.4', '저장 환율 1,350원/USD · 2026-12-19 기준'))
                    c.eq(f'{label}+캐시: 캐시 보존', v['cache'], FX_CACHE)
                else:
                    c.eq(f'{label}: 기본값·안내', (v['value'], v['note'], v['fx']), ('1400', '기본 환율 1,400원/USD', 1400))
                    c.eq(f'{label}: 캐시 저장 안 함', v['cache'], None)
                c.eq(f'{label}: 예외 0건', errs, [])
            finally:
                ctx.close()

    # 손상된 저장값은 무시
    ctx, page, errs, _ = open_fx(browser, abort, {'rate': 'x', 'date': 'y'})
    try:
        c.eq('손상 캐시: 기본값', fx_view(page)['value'], '1400')
    finally:
        ctx.close()

    # 타임아웃: 응답을 붙잡아 두면 4~5초 뒤 요청이 중단된다
    held, failed = [], []
    ctx = browser.new_context()
    try:
        ctx.route(FX_PATTERN, lambda r: held.append(r))
        page = ctx.new_page()
        t0 = time.time()
        page.on('requestfailed', lambda q: failed.append(time.time() - t0) if 'frankfurter' in q.url else None)
        page.goto(f'{BASE}/?today={TODAY}', wait_until='load')
        wait_ready(page)
        c.eq('응답 대기 중에도 계산 표시', result(page)['fx'], 1400)
        page.wait_for_timeout(6000)
        c.check('타임아웃 4~5초에 중단', len(failed) == 1 and 4.0 <= failed[0] <= 5.8, failed)
        c.eq('타임아웃: 기본값 유지', txt(page, '#fxNote') if page.locator('#fxNote').is_visible() else page.text_content('#fxNote'), '기본 환율 1,400원/USD')
    finally:
        ctx.close()

    # 수동 입력 우선: 늦게 도착한 응답이 덮어쓰지 않는다
    held = []
    ctx, page, errs, _ = open_fx(browser, lambda r: held.append(r), FX_CACHE)
    try:
        c.eq('응답 전: 저장 환율 먼저 표시', fx_view(page)['value'], '1350.4')
        page.click('#tabTokens')
        page.fill('#fxRate', '1420')
        with page.expect_response(FX_PATTERN):
            fulfill_fx(held[0])
        page.wait_for_timeout(300)
        v = fx_view(page)
        c.eq('수동: 입력값 유지', v['value'], '1420')
        c.eq('수동: 계산 반영', v['fx'], 1420)
        c.eq('수동: 안내 줄', v['note'], '직접 입력 1,420원/USD')
        c.eq('수동: 새 환율은 캐시에만 저장', v['cache']['rate'], 1338.88)
        page.fill('#fxRate', '')
        c.eq('수동 빈칸: 안내 숨김', page.locator('#fxNote').is_visible(), False)
    finally:
        ctx.close()

    # activate 는 llm-calc- 접두사 캐시만 지우고, 새 버전 적용 시 새로고침은 1회
    ctx, page, errs, _ = open_fx(browser, fulfill_fx)
    try:
        page.evaluate("async () => { await navigator.serviceWorker.ready; }")
        page.wait_for_timeout(500)
        c.eq('첫 방문: 자동 새로고침 없음', page.evaluate("Object.keys(sessionStorage).filter(k => k.startsWith('llmcalc.swReload')).length"), 0)
        page.reload(wait_until='load')
        wait_ready(page)
        page.evaluate("async () => { await caches.open('other-tool-v1'); await caches.open('llm-calc-v2-3'); }")
        loads = []
        page.on('load', lambda _: loads.append(1))
        sw_src = (SITE_DIR / 'sw.js').read_text(encoding='utf-8')
        # 다른 URL의 워커를 등록해 업데이트(제어자 교체)를 재현
        page.evaluate("navigator.serviceWorker.register('./sw.js?update=1', {scope: './'})")
        page.wait_for_timeout(4000)
        keys = page.evaluate('caches.keys()')
        c.check('다른 앱 캐시 유지', 'other-tool-v1' in keys, keys)
        c.check('이전 llm-calc 캐시 삭제', 'llm-calc-v2-3' not in keys, keys)
        c.eq('업데이트 시 새로고침 1회', len(loads), 1)
        c.check('sw.js 접두사 필터', "k.startsWith('llm-calc-')" in sw_src, None)
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑲(v2-6) 대표 주소(canonical·og:url·sitemap·robots) · 푸터 허브 링크
# ---------------------------------------------------------------------------
CF_URL = 'https://llm-cost-calculator-9bv.pages.dev/'
# 2026-12-25 SEO Phase 2 서브페이지 6장 + Google Search Console 소유권 인증 파일
SEO_SUBPAGES = ['chatgpt-vs-api', 'claude-vs-api', 'gemini-vs-api', 'token-price', 'usage', 'faq']
# 2026-12-28 Numsmith 3대 무기: 정적 요약표(KO/EN/JA) · 임베드 · 변경 이력
# 2026-12-29 Dots 보완: /embed/widget/ 은 응답 헤더 X-Robots-Tag: noindex 로 색인 제외 → sitemap 에서 뺐다(13 URL).
WEAPON_PAGES = ['tables/token-cost-matrix/', 'en/tables/token-cost-matrix/', 'ja/tables/token-cost-matrix/', 'embed/', 'changelog/']
NOINDEX_WIDGET = 'embed/widget/'
GSC_FILE = 'google958add09e59c6094.html'
GSC_BODY = 'google-site-verification: google958add09e59c6094.html'


def t19(browser, c, shots):
    ctx, page, errs, _ = open_page(browser, viewport={'width': 390, 'height': 844})
    try:
        c.eq('canonical 1개·정확한 URL', page.eval_on_selector_all('link[rel="canonical"]', 'els => els.map(e => e.getAttribute("href"))'), [CF_URL])
        c.eq('og:url 1개·정확한 URL', page.eval_on_selector_all('meta[property="og:url"]', 'els => els.map(e => e.getAttribute("content"))'), [CF_URL])

        for name, needle in [('robots.txt', f'Sitemap: {CF_URL}sitemap.xml'), ('sitemap.xml', f'<loc>{CF_URL}</loc>')]:
            with urllib.request.urlopen(f'{BASE}/{name}', timeout=15) as r:
                status, body = r.status, r.read().decode('utf-8')
            c.eq(f'{name} HTTP 200', status, 200)
            c.contains(f'{name} CF URL', body, needle)
        robots = (SITE_DIR / 'robots.txt').read_text(encoding='utf-8')
        c.contains('robots.txt 전체 허용', robots, 'User-agent: *\nAllow: /\n')
        root = ET.fromstring((SITE_DIR / 'sitemap.xml').read_bytes())
        ns = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
        c.eq('sitemap URL 13개 (embed/widget 제외)', [u.findtext(f'{ns}loc') for u in root.findall(f'{ns}url')],
             [CF_URL] + [CF_URL + s + '/' for s in SEO_SUBPAGES] + [CF_URL + 'privacy'] + [CF_URL + p for p in WEAPON_PAGES])
        c.check('sitemap에 embed/widget 없음', NOINDEX_WIDGET not in (SITE_DIR / 'sitemap.xml').read_text(encoding='utf-8'), NOINDEX_WIDGET)
        c.eq('sitemap lastmod (표 3장 2026-12-29)', [u.findtext(f'{ns}lastmod') for u in root.findall(f'{ns}url')],
             ['2026-12-28'] * 8 + ['2026-12-29'] * 3 + ['2026-12-28'] * 2)
        c.eq('og:image', page.eval_on_selector_all('meta[property="og:image"]', 'els => els.map(e => e.getAttribute("content"))'),
             [CF_URL + 'og-image.png'])
        red = (SITE_DIR / '_redirects').read_text(encoding='utf-8')
        c.contains('_redirects: GSC 인증 파일 200 프록시', red, f'/{GSC_FILE} /google958add09e59c6094.txt 200')
        g = page.request.get(BASE + '/' + GSC_FILE)
        c.eq('GSC 인증 파일 200', g.status, 200)
        c.eq('GSC 인증 파일 본문', g.text(), GSC_BODY)
        for s in SEO_SUBPAGES:
            r = page.request.get(BASE + f'/{s}/')
            sub = r.text() if r.status == 200 else ''
            c.eq(f'/{s}/ 200', r.status, 200)
            c.check(f'/{s}/ noindex 없음', 'noindex' not in sub, 'noindex')
            c.eq(f'/{s}/ robots 메타 없음', re.findall(r'<meta name="robots"', sub), [])
            c.eq(f'/{s}/ canonical', re.findall(r'<link rel="canonical" href="([^"]+)"', sub), [CF_URL + s + '/'])

        link = page.locator('.site-footer a.hub-link')
        c.eq('푸터 허브 링크 1개', link.count(), 1)
        c.eq('허브 href', link.get_attribute('href'), 'https://tools-123.pages.dev')
        c.eq('허브 target', link.get_attribute('target'), '_blank')
        rel = (link.get_attribute('rel') or '').split()
        c.check('허브 rel noopener·noreferrer', 'noopener' in rel and 'noreferrer' in rel, rel)
        c.eq('허브 라벨', link.inner_text().strip(), '다른 계산기 보기')
        link.scroll_into_view_if_needed()
        c.eq('모바일 390에서 보임', link.is_visible(), True)
        box = link.bounding_box()
        c.check('터치 높이 44px 이상', box['height'] >= 44, box)
        c.check('화면 안에 배치', box['x'] >= 0 and box['x'] + box['width'] <= 390, box)
        c.contains('가격 기준 라벨 유지', txt(page, '.site-footer'), '가격 기준:')
        d = page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
        c.check('가로 스크롤 없음', d[0] <= d[1], d)
        shot(page, 'v2-6-footer-390.png', shots, selector='.site-footer')
        c.eq('페이지 예외 없음', errs, [])
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# ⑳(v2-11) Numsmith 3대 무기 — 정적 요약표(EN/KO/JA) · 임베드 위젯 · 검증 배지·변경 이력
# ---------------------------------------------------------------------------
def t20(browser, c, shots):
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, locale='ko-KR', service_workers='block')
    page = ctx.new_page()
    page_errors = []
    console_errors = []
    page.on('pageerror', lambda e: page_errors.append(str(e)))
    page.on('console', lambda m: console_errors.append(m.text) if m.type == 'error' else None)
    ctx.route('https://**', lambda route: route.abort())
    ctx.route('http://**', lambda route: route.abort() if '127.0.0.1' not in route.request.url else route.continue_())
    try:
        # 1) 세 언어 요약표: 200 · canonical · hreflang · 표 13행 × 2 · 배지
        for path, lang, badge_txt, note_needle in [
            ('tables/token-cost-matrix/', 'ko', '최종 확인 2026-12-30', '100M 열은 1M 단가의 100배로 환산한 총량이며'),
            ('en/tables/token-cost-matrix/', 'en', 'Last verified 2026-12-30', 'The 100M column is 100× the 1M rate for total volume'),
            ('ja/tables/token-cost-matrix/', 'ja', '最終確認 2026-12-30', '100M列は1M単価を100倍した総量換算で'),
        ]:
            r = page.request.get(f'{BASE}/{path}')
            body = r.text() if r.status == 200 else ''
            c.eq(f'/{path} 200', r.status, 200)
            c.eq(f'/{path} canonical', re.findall(r'<link rel="canonical" href="([^"]+)"', body), [CF_URL + path])
            c.eq(f'/{path} hreflang 4개', sorted(re.findall(r'hreflang="([^"]+)"', body)), ['en', 'ja', 'ko', 'x-default'])
            c.eq(f'/{path} html lang', re.findall(r'<html lang="([^"]+)"', body), [lang])
            # 2026-12-29 Dots 보완: 행 헤더 th scope=row 13+13 · 열 헤더 scope=col 5+5 · caption 2
            c.eq(f'/{path} 표 행 헤더 13+13 (th scope=row)', body.count('<th scope="row">'), 26)
            c.eq(f'/{path} 표 열 헤더 5+5 (scope=col)', body.count('scope="col"'), 10)
            c.eq(f'/{path} 표 caption 2개', body.count('<caption'), 2)
            c.check(f'/{path} caption 시각 숨김(.sr-only)', 'caption class="sr-only"' in body and '.sr-only {' in body, 'sr-only')
            c.eq(f'/{path} 표 4토큰 열', [body.count(f'>{x}</th>') for x in ('100K', '1M', '10M', '100M')], [2, 2, 2, 2])
            c.eq(f'/{path} 100M 총량 안내 문구 2회', body.count(note_needle), 2)
            c.check(f'/{path} 배지', badge_txt in re.sub(r'<[^>]+>', '', body), badge_txt)
            c.check(f'/{path} 변경 이력 링크', 'href="/changelog/"' in body, 'changelog')
        ko = page.request.get(f'{BASE}/tables/token-cost-matrix/').text()
        c.check('KO 표 GPT-6.2 Sol 1M 입력 $2', re.search(r'GPT-6\.2 Sol.*?<td class="num">\$0\.20</td><td class="num">\$2</td><td class="num">\$20</td><td class="num">\$200</td>', ko, re.S) is not None, 'row')
        c.check('KO 표 GPT-6 Luna 100K 입력 $0.01', re.search(r'GPT-6 Luna.*?<td class="num">\$0\.01</td><td class="num">\$0\.10</td><td class="num">\$1</td><td class="num">\$10</td>', ko, re.S) is not None, 'row')
        c.check('KO 표 Claude Fable 입력 1억 $800 · 출력 1억 $4,000', '$800' in ko and '$4,000' in ko, '$800/$4,000')
        en = page.request.get(f'{BASE}/en/tables/token-cost-matrix/').text()
        c.check('EN 표 Haiku 번역', 'Claude Haiku 5.5 (≤100K prompt)' in en and 'Gemini 3.8 Flash (promo until 2026-12-31)' in en, 'en labels')
        ja = page.request.get(f'{BASE}/ja/tables/token-cost-matrix/').text()
        c.check('JA 표 번역', 'プロンプト10万トークン以下' in ja and '特別価格' in ja, 'ja labels')

        # 2) /embed/ — 프리뷰 iframe + 1줄 코드(절대주소) + 복사 버튼
        page.goto(f'{BASE}/embed/', wait_until='load')
        c.eq('/embed/ canonical', page.get_attribute('link[rel="canonical"]', 'href'), CF_URL + 'embed/')
        code_txt = page.locator('#embedCode').inner_text()
        c.check('임베드 코드 1줄', '\n' not in code_txt and code_txt.startswith('<iframe ') and code_txt.endswith('</iframe>'), code_txt[:60])
        c.check('임베드 코드 절대주소', 'src="https://llm-cost-calculator-9bv.pages.dev/embed/widget/"' in code_txt, code_txt[:120])
        c.check('임베드 코드 상대경로 없음', 'src="/' not in code_txt, code_txt[:120])
        c.check('임베드 코드 height 440', 'height="440"' in code_txt, code_txt[:120])
        pv = page.locator('#widgetPreview')
        c.eq('미리보기 iframe 존재', pv.count(), 1)
        c.eq('미리보기 iframe src', pv.get_attribute('src'), '/embed/widget/')
        fr = page.frame_locator('#widgetPreview')
        c.check('미리보기 위젯 렌더', fr.locator('#wCost').inner_text().strip().startswith('$4.00'), fr.locator('#wCost').inner_text())
        page.locator('#copyBtn').click()
        page.wait_for_function("() => document.getElementById('copyStatus') && !document.getElementById('copyStatus').hidden", timeout=3000)
        c.check('복사 버튼 → 상태 표시', ('복사' in page.locator('#copyStatus').inner_text()) or ('Copied' in page.locator('#copyStatus').inner_text()), page.locator('#copyStatus').inner_text())
        shot(page, 'v2-11-embed-390.png', shots, full_page=True)

        # 3) /embed/widget/ — 경량 위젯: 계산 · XSS 안전 · 390/1280 넘침 0
        for w in (390, 1280):
            pg2 = ctx.new_page()
            errs2 = []
            pg2.on('pageerror', lambda e: errs2.append(str(e)))
            pg2.set_viewport_size({'width': w, 'height': 800})
            pg2.goto(f'{BASE}/embed/widget/', wait_until='load')
            c.eq(f'위젯 {w}px 기본값 $4.00', pg2.locator('#wCost').inner_text().strip(), '$4.00 / month')
            c.check(f'위젯 {w}px 최저가 라인', 'GPT-6 Luna' in pg2.locator('#wCheap').inner_text(), pg2.locator('#wCheap').inner_text())
            d = pg2.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
            c.check(f'위젯 {w}px 가로 넘침 0', d[0] <= d[1], d)
            if w == 390:
                pg2.select_option('#modelSel', '3')
                pg2.fill('#inTok', '0.5')
                pg2.fill('#outTok', '0')
                c.eq('위젯 재계산 $0.05', pg2.locator('#wCost').inner_text().strip(), '$0.05 / month')
                pg2.fill('#inTok', '<img src=x onerror="window.__xss=1">')
                pg2.wait_for_timeout(150)
                c.check('위젯 잘못된 입력 → 오류 안내', pg2.locator('#wErr').is_visible() and pg2.locator('#wCost').inner_text().strip() == '—', pg2.locator('#wErr').inner_text())
                c.eq('위젯 XSS 실행 안됨', pg2.evaluate('window.__xss ?? null'), None)
                c.eq('위젯 입력값이 HTML로 주입 안 됨', pg2.locator('#wErr img').count(), 0)
                shot(pg2, 'v2-11-widget-390.png', shots, full_page=False)
            c.eq(f'위젯 {w}px 예외 0', errs2, [])
            pg2.close()

        # 4) /changelog/ — 배지·출처 섹션·변경 이력 표
        page.goto(f'{BASE}/changelog/', wait_until='load')
        c.eq('/changelog/ canonical', page.get_attribute('link[rel="canonical"]', 'href'), CF_URL + 'changelog/')
        c.eq('changelog 출처 앵커', page.locator('#sources').count(), 1)
        c.check('changelog 배지', '최종 확인 2026-12-30' in page.locator('.verify-badge').inner_text(), page.locator('.verify-badge').inner_text())
        c.check('changelog 2026-12-30 검증 기록', '2026-12-30' in page.locator('table').inner_text() and '23건' in page.locator('main').inner_text(), 'rows')
        c.check('changelog 공식 출처 링크', page.locator('#sources a').count() >= 5, page.locator('#sources a').count())
        c.check('changelog English summary', 'English summary' in page.locator('main').inner_text() and 'Last verified' in page.locator('main').inner_text(), 'en')
        shot(page, 'v2-11-changelog-390.png', shots, full_page=True)

        # 5) index — 상단 검증 배지 + 결과 하단 Embed 버튼 + 푸터 링크
        page.goto(f'{BASE}/', wait_until='load')
        wait_ready(page)
        c.check('index 검증 배지', '최종 확인 2026-12-30' in txt(page, '.verify-badge'), txt(page, '.verify-badge'))
        c.check('index 배지 출처·변경이력 링크', page.locator('.verify-badge a[href="./changelog/#sources"]').count() == 1 and page.locator('.verify-badge a[href="./changelog/"]').count() == 1, 'links')
        c.check('index 결과 하단 Embed 버튼', page.locator('#embedBox').count() == 1 and page.locator('#embedCopyBtn').count() == 1, 'embedBox')
        c.check('index Embed 코드 절대주소', 'https://llm-cost-calculator-9bv.pages.dev/embed/widget/' in page.locator('#embedCode').inner_text(), page.locator('#embedCode').inner_text()[:80])
        page.locator('#embedCopyBtn').scroll_into_view_if_needed()
        page.locator('#embedCopyBtn').click()
        page.wait_for_function("() => document.getElementById('embedStatus') && !document.getElementById('embedStatus').hidden", timeout=3000)
        c.check('index 복사 버튼 → 상태 표시', '복사' in page.locator('#embedStatus').inner_text(), page.locator('#embedStatus').inner_text())
        c.eq('index 푸터 새 링크 3개', [page.locator('.site-footer a').nth(i).get_attribute('href') for i in range(3)], ['./tables/token-cost-matrix/', './embed/', './changelog/'])
        d = page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
        c.check('index 390px 가로 넘침 0', d[0] <= d[1], d)
        shot(page, 'v2-11-index-embedbox-390.png', shots, selector='#embedBox')

        # 6) _headers: 임베드 위젯만 프레이밍 허용 (/* 뒤에서 detach) + 2026-12-29 Dots 보완: 위젯만 X-Robots-Tag: noindex
        hdr = page.request.get(f'{BASE}/_headers').text()
        c.check('_headers: /embed/widget/* detach + noindex', '/embed/widget/*\n  ! X-Frame-Options\n  Content-Security-Policy: frame-ancestors *\n  X-Robots-Tag: noindex' in hdr, 'detach')
        c.check('_headers: /embed/widget (슬래시 없음) detach + noindex', '\n/embed/widget\n  ! X-Frame-Options\n  Content-Security-Policy: frame-ancestors *\n  X-Robots-Tag: noindex' in hdr, 'noslash')
        c.check('_headers: /* 뒤에 위치', hdr.index('X-Frame-Options: DENY') < hdr.index('/embed/widget/*'), 'order')
        c.eq('_headers: 나머지 페이지 DENY 유지', hdr.count('X-Frame-Options: DENY'), 1)
        c.eq('_headers: X-Robots-Tag: noindex 헤더 줄 2개(위젯 블록만)', hdr.count('\n  X-Robots-Tag: noindex'), 2)
        wg = page.request.get(f'{BASE}/embed/widget/').text()
        c.check('위젯 HTML 에 meta noindex 없음(헤더 담당)', 'noindex' not in wg and '<meta name="robots"' not in wg, 'meta robots')

        c.eq('페이지 예외 없음', page_errors, [])
        c.eq('콘솔 오류 없음', console_errors, [])
    finally:
        ctx.close()


def main():
    global BASE
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    server = Server(SITE_DIR)
    BASE = server.base
    print(f'[verify] serving {SITE_DIR} at {BASE}')
    print(f'[verify] screenshots → {SHOT_DIR}')
    tests = [
        ('① 0/0 → 0원, 손익분기 비율 미정', t1),
        ('② 1M 입력+0.2M 출력($2/$10) → $4, 환율 1,400 → 5,600원', t2),
        ('③ 구독 $20, ② 비율 고정 → 총 6M 토큰 손익분기', t3),
        ('④ 음수·빈칸·NaN·무한대·환율≤0 차단', t4),
        ('⑤ 소수 토큰 개수 입력 차단, M 입력 정확 변환', t5),
        ('⑥ 단가 0/null 구별, 다른 통화(KRW 구독 환율 중복 금지)', t6),
        ('⑦ 모델 변경·중복 ID·단종(retired)·미검증(unverified)', t7),
        ('⑧ 검증일 7일 경계·미래 날짜·출처 누락', t8),
        ('⑨ 모바일 390·데스크톱 1280 계산·고지·관심 클릭 + 스크린샷', t9),
        ('⑩(보너스) prices.json 로드 실패 → 재확인 필요·확정 비교 제외', t10),
        ('⑪(보너스) 실데이터 무결성·메타/카피 계약·GA4 훅·프리셋·환율', t11),
        ('⑫(v2) 쉬운 모드 대화량 환산·기본 탭·탭 전환·토큰으로 미세 조정', t12),
        ('⑬(v2) 내 토큰 사용량 가이드 렌더링·접이식·FAQ 연결', t13),
        ('⑭(v2) Gemini 3.8 Flash 기준일 토글(특가↔정상가)·날짜 기본값', t14),
        ('⑮(v2) 팀 검수 4건 문구(Short/100k·출력 라벨·크레딧 차감 전)', t15),
        ('⑯(v2) PWA manifest·아이콘·서비스 워커 등록 오류 0 + _headers', t16),
        ('⑰(v2) v2 UI 모바일 390·데스크톱 1280 가로 스크롤 0', t17),
        ('⑱(v2-4) 환율 자동 갱신·폴백·수동 우선·타임아웃·SW 비캐시', t18),
        ('⑲(v2-6) canonical·og:url·sitemap·robots·푸터 허브 링크', t19),
        ('⑳(v2-11) Numsmith 3대 무기 — 요약표 EN/KO/JA·임베드 위젯·검증 배지·변경 이력', t20),
    ]
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                for idx, (title, fn) in enumerate(tests, start=1):
                    run_test(idx, title, fn, browser)
            finally:
                browser.close()
    finally:
        server.close()

    required = RESULTS[:9]
    passed = sum(1 for r in RESULTS if r['passed'])
    required_passed = sum(1 for r in required if r['passed'])
    report = {
        'generatedAt': datetime.now(KST).isoformat(timespec='seconds'),
        'siteDir': str(SITE_DIR),
        'screenshotDir': str(SHOT_DIR),
        'total': len(RESULTS),
        'passed': passed,
        'failed': len(RESULTS) - passed,
        'requiredTestsPassed': f'{required_passed}/9',
        'results': RESULTS,
    }
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print()
    print(f'[verify] 결과: 필수 9개 중 {required_passed}/9 통과 · 전체 {passed}/{len(RESULTS)} 통과')
    print(f'[verify] 상세 리포트: {REPORT_PATH}')
    if SHOT_DIR.exists():
        files = sorted(p.name for p in SHOT_DIR.glob('*.png'))
        print(f'[verify] 스크린샷 {len(files)}장: {", ".join(files)}')
    return 0 if required_passed == 9 and passed == len(RESULTS) else 1


if __name__ == '__main__':
    sys.exit(main())
