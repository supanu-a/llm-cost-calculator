#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LLM API 요금 계산기 — Dots 필수 테스트 9개 + 보너스 검증 (Playwright, Python)

실행:
    python3 work/llm-calc/tests/verify.py

- 로컬 정적 서버(127.0.0.1 임의 포트)로 work/llm-calc 를 띄우고 headless Chromium으로 검증한다.
- 스크린샷은 기본으로 downloads/llm-cost-calculator/screenshots/ 에 저장한다(SCREENSHOT_DIR 환경변수로 변경 가능).
- 결과 요약은 stdout, 상세는 tests/last-run.json 에 남긴다.
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import socketserver
import sys
import threading
import time
import traceback
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE_DIR = HERE.parent                      # work/llm-calc
WORKSPACE = HERE.parents[2]                 # /workspace
SHOT_DIR = Path(os.environ.get('SCREENSHOT_DIR', str(WORKSPACE / 'downloads' / 'llm-cost-calculator' / 'screenshots')))
REPORT_PATH = HERE / 'last-run.json'
TODAY = '2026-12-22'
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
    ctx = browser.new_context(viewport=viewport or {'width': 1280, 'height': 900}, locale='ko-KR')
    page = ctx.new_page()
    page_errors = []
    page.on('pageerror', lambda e: page_errors.append(str(e)))
    popups = []
    page.on('popup', lambda p: popups.append(p))
    if abort_external:
        ctx.route('https://**', lambda route: route.abort())
        ctx.route('http://**', lambda route: route.abort() if '127.0.0.1' not in route.request.url else route.continue_())
    if abort_prices:
        ctx.route('**/prices.json', lambda route: route.abort())
    page.goto(f'{BASE}/?today={today}', wait_until='load')
    wait_ready(page)
    return ctx, page, page_errors, popups


def wait_ready(page):
    page.wait_for_function('window.LLMCalc && window.LLMCalc.ready === true', timeout=15000)


def load_fixture(page, data, today=TODAY):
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
        c.eq('표: 단가 0 입력 셀은 "$0"', zero_row.locator('td[data-label="입력 ($/1M)"]').inner_text().strip(), '$0')
        c.eq('표: 단가 0 출력 셀은 "$0"', zero_row.locator('td[data-label="출력 ($/1M)"]').inner_text().strip(), '$0')
        c.check('표: 단가 0은 "미확인" 아님(입력·출력 셀)', '미확인' not in zero_row.locator('td[data-label="입력 ($/1M)"]').inner_text() + zero_row.locator('td[data-label="출력 ($/1M)"]').inner_text(), zero_row.inner_text())
        c.contains('표: 단가 0 모델 검증 완료', zero_row.inner_text(), '검증 완료')
        null_row = page.locator('tr[data-model-key="test|null-model|standard"]')
        null_txt = null_row.inner_text()
        c.eq('표: null 입력 단가는 "미확인" 셀', null_row.locator('td[data-label="입력 ($/1M)"]').inner_text().strip(), '미확인')
        c.eq('표: null 모델도 출력 단가는 "$5"', null_row.locator('td[data-label="출력 ($/1M)"]').inner_text().strip(), '$5')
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
            t = dup_rows.nth(i).inner_text()
            c.contains(f'중복 ID 행 {i + 1}: 재확인 필요', t, '재확인 필요')
            c.contains(f'중복 ID 행 {i + 1}: 사유 ID 중복', t, 'ID 중복')
        # 표: 단종
        retired_txt = page.locator('tr[data-model-key="oldco|old-model|standard"]').inner_text()
        c.contains('단종 모델: 재확인 필요', retired_txt, '재확인 필요')
        c.contains('단종 모델: 단종 표기', retired_txt, '단종')
        # 표: 미검증
        unv_txt = page.locator('tr[data-model-key="newco|new-model|standard"]').inner_text()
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
            sub_list=[sub_rec()],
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
        c.contains('UI 7일째: 검증 완료', row.inner_text(), '검증 완료')
        c.check('UI 7일째: 재확인 필요 없음', '재확인 필요' not in row.inner_text(), row.inner_text())
        c.check('헤더 배지 7일째 정상', '재확인 필요' not in txt(page, '#dataBadge'), txt(page, '#dataBadge'))

        page.evaluate("() => window.LLMCalc.setToday('2026-12-30')")
        row_txt = row.inner_text()
        c.contains('UI 8일째: 재확인 필요', row_txt, '재확인 필요')
        c.contains('UI 8일째: 사유 8일 경과', row_txt, '8일 경과')
        c.contains('헤더 배지 8일째 경고', txt(page, '#dataBadge'), '재확인 필요')
        r = result(page)
        c.eq('UI 8일째: 선택 모델이 무효가 되어 확정 비교 제외', r['confirmed'], False)
        c.contains('UI 8일째: 판정 확정 비교 제외', r['verdict'], '확정 비교에서 제외')

        # 미래 날짜·출처 누락·검증일 누락/형식 오류
        page.evaluate("() => window.LLMCalc.setToday('2026-12-22')")
        fut = page.locator('tr[data-model-key="test|future-model|standard"]').inner_text()
        c.contains('미래 날짜 행 재확인 필요', fut, '재확인 필요')
        c.contains('미래 날짜 사유', fut, '미래')
        ns = page.locator('tr[data-model-key="test|no-source|standard"]').inner_text()
        c.contains('출처 누락 행 재확인 필요', ns, '재확인 필요')
        c.contains('출처 누락 사유', ns, '출처 누락')
        c.contains('출처 누락 셀 표시', ns, '출처 누락')
        bs = page.locator('tr[data-model-key="test|bad-source|standard"]').inner_text()
        c.contains('출처 형식 오류(ftp) 재확인 필요', bs, '출처 누락')
        nd = page.locator('tr[data-model-key="test|no-date|standard"]').inner_text()
        c.contains('검증일 누락 재확인 필요', nd, '검증일 누락')
        bd = page.locator('tr[data-model-key="test|bad-date|standard"]').inner_text()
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
    c.contains(f'{label}: 고지 ③ 텍스트 일반 과금만', notice, '텍스트 일반 과금만')
    c.contains(f'{label}: 고지 ③ 제외 항목', notice, '추론 토큰')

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

        # 실데이터: ChatGPT Plus(unverified) 선택 시 확정 비교 제외
        page.select_option('#planSelect', 'openai|chatgpt-plus')
        r = result(page)
        c.eq('실데이터 ChatGPT Plus: confirmed=false', r['confirmed'], False)
        c.contains('실데이터 ChatGPT Plus: 확정 비교 제외', r['verdict'], '확정 비교에서 제외')
        c.contains('실데이터 ChatGPT Plus: 사유 미검증', r['verdict'], '미검증')
        c.contains('실데이터 ChatGPT Plus: 구독 메모 재확인 필요', txt(page, '#planNote'), '재확인 필요')
        c.contains('실데이터 ChatGPT Plus: 결과 배지', txt(page, '#resultBadges'), '재확인 필요')
        shot(page, 'desktop-1280-unverified-excluded.png', shots, selector='#resultPanel')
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

        # 실데이터 검증: 13개 API 전부 유효, 구독 10개 중 ChatGPT 3개만 미검증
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
          return Object.assign(out, {noteRow: noteRow ? noteRow.innerText : null,
            chatgptUnverified: ['openai|chatgpt-go','openai|chatgpt-plus','openai|chatgpt-pro-100']});
        }""")
        c.eq('실데이터: API 13개 모두 검증 완료', valid['apiValid'], 13)
        c.eq('실데이터: API 무효 0개', valid['apiInvalid'], [])
        c.eq('실데이터: 구독 검증 완료 7개', valid['subValid'], 7)
        c.eq('실데이터: 구독 재확인 필요 3개 = ChatGPT 3종', sorted(valid['subInvalid']), sorted(valid['chatgptUnverified']))
        c.contains('실데이터: gemini-3.8-flash 메모 표시', valid['noteRow'] or '', '2027-01-01')

        # 프리셋 동작: 매일 코딩 → 30M/5M → API $110=154,000원, 구독이 126,000원 저렴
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
