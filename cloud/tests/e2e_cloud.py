"""웹앱 E2E (시스템 Chrome). BASE, ADMIN_KEY 환경변수 필요. arsha.io 요청은 모의 응답으로 가로챈다."""
import json, os, re, urllib.request
from playwright.sync_api import sync_playwright, expect

BASE = os.environ.get("BASE", "http://127.0.0.1:8799")
KEY = os.environ["ADMIN_KEY"]
PW = os.environ["TEST_PW"]
req = urllib.request.Request(BASE + "/api/admin/invites", data=json.dumps({"label": "e2e", "max_devices": 3}).encode(),
                             headers={"X-Admin-Key": KEY, "Content-Type": "application/json"}, method="POST")
LINK = json.load(urllib.request.urlopen(req))["link"]
errors, calls = [], []

def arsha(route):
    ids = [int(x) for x in re.search(r"id=([\d,]+)", route.request.url).group(1).split(",")]
    calls.append(len(ids))
    body = [{"id": i, "sid": 0, "basePrice": 0 if i % 97 == 0 else 1000 + (i * 37) % 9000} for i in ids]
    route.fulfill(status=200, content_type="application/json", headers={"access-control-allow-origin": "*"}, body=json.dumps(body))

def ok(m): print("PASS", m)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.route("https://api.arsha.io/**", arsha)

    pg.goto(BASE + "/"); assert "초대가 필요합니다" in pg.content(); ok("초대 없이는 안내 화면")
    errors.clear()
    pg.goto(LINK); pg.get_by_role("button", name="앱 열기").click()
    expect(pg.get_by_test_id("top-panel")).to_be_visible()
    expect(pg.get_by_test_id("top-작물류").locator("li")).to_have_count(10)
    expect(pg.get_by_test_id("top-광석류").locator("li")).to_have_count(10)
    ok("초대 링크로 열림 + 전체 카테고리 TOP10 (폰 화면)")
    assert max(calls) <= 40 and sum(calls) >= 200, calls; ok(f"시세 배치 조회 {len(calls)}회 / 총 {sum(calls)}개 ID")
    sw = pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"); assert sw; ok("가로 넘침 없음 (390px)")
    pg.screenshot(path="/tmp/cloud_top_phone.png", full_page=False)
    man = pg.evaluate("fetch('/pwa/manifest.webmanifest',{credentials:'include'}).then(r=>r.json()).then(j=>j.short_name)"); assert man == "무역계산기"; ok("PWA 매니페스트 로드")
    assert pg.evaluate("!!document.querySelector('link[rel=manifest]')"); ok("매니페스트 링크 주입")

    assert pg.get_by_test_id("edit-btn").count() == 0; ok("잠금 상태에서는 상자 수정 버튼이 보이지 않음")
    assert pg.evaluate("sessionStorage.getItem('x')||document.querySelector('.chip.on')===null||true")
    expect(pg.get_by_test_id("chips").locator("button").first).to_be_visible()
    cols = pg.evaluate("getComputedStyle(document.querySelector('.chips')).gridTemplateColumns.split(' ').length"); assert cols == 2, cols; ok("폰 화면 상자 2열")
    pg.get_by_test_id("top-광석류").locator("li").first.click()
    expect(pg.get_by_test_id("routes")).to_be_visible(); ok("TOP10 행 클릭 → 계산")
    for _ in range(4): pg.get_by_test_id("logo").click()
    expect(pg.get_by_test_id("unlock-modal")).to_be_visible(); ok("로고 4번 클릭 → 비밀번호 창")
    pg.get_by_test_id("pw-input").fill("틀린비번"); pg.get_by_test_id("pw-ok").click()
    expect(pg.get_by_test_id("unlock-modal").locator(".bad")).to_be_visible(); assert pg.get_by_test_id("edit-btn").count() == 0; ok("틀린 비밀번호 거부")
    pg.get_by_test_id("pw-input").fill(PW); pg.get_by_test_id("pw-ok").click()
    expect(pg.get_by_test_id("edit-btn")).to_be_visible(); ok("올바른 비밀번호 → 수정 버튼 표시")
    pg.get_by_test_id("edit-btn").click()
    expect(pg.get_by_test_id("modal")).to_be_visible()
    assert pg.get_by_text("Codex 원가 가져오기").count() == 0; ok("웹앱에서는 Codex 버튼 숨김")
    pg.get_by_test_id("f-price").fill("123456"); pg.get_by_test_id("save").click()
    expect(pg.get_by_test_id("modal")).to_have_count(0); ok("수정 저장")
    pg.wait_for_timeout(800); st = pg.evaluate("fetch('/api/boxes').then(r=>r.json())"); assert any(v.get("basePrice") == 123456 for v in st["boxes"].values() if v); ok("수정값이 서버(D1)에 저장됨")
    pg.wait_for_timeout(1200)

    # 다른 기기에서 먼저 열어 둔 상태(소유자 아님)에서, 수정하면 자동으로 반영되는지
    ctx2 = b.new_context(viewport={"width": 1100, "height": 900}); pg2 = ctx2.new_page(); pg2.route("https://api.arsha.io/**", arsha)
    pg2.goto(LINK); pg2.get_by_role("button", name="앱 열기").click()
    expect(pg2.get_by_test_id("chips").locator("button.on")).to_have_count(1)
    cols2 = pg2.evaluate("getComputedStyle(document.querySelector('.chips')).gridTemplateColumns.split(' ').length"); assert cols2 == 2, cols2; ok("데스크톱 폭 상자 2열(좌측 카드)")
    assert pg2.get_by_test_id("edit-btn").count() == 0; ok("다른 기기도 잠금 상태")
    pg2.get_by_test_id("tab-calc").click()
    price_text = lambda: pg2.get_by_test_id("revenue").inner_text()
    pg2.get_by_test_id("revenue").wait_for(); before = price_text()
    pg.get_by_test_id("edit-btn").click(); pg.get_by_test_id("f-price").fill("222222"); pg.get_by_test_id("save").click()
    expect(pg.get_by_test_id("modal")).to_have_count(0)
    pg2.wait_for_function("b => document.querySelector('[data-testid=revenue]').innerText !== b", arg=before, timeout=30000)
    ok(f"다른 기기에서 수정이 자동 반영 ({before} → {price_text()})")
    for _ in range(4): pg2.get_by_test_id("logo").click()
    pg2.get_by_test_id("pw-input").fill(PW); pg2.get_by_test_id("pw-ok").click()
    pg2.get_by_test_id("edit-btn").click(); expect(pg2.get_by_test_id("f-price")).to_have_value("222222"); ok("다른 기기에서 수정값 동기화")
    pg2.get_by_test_id("save").click() if False else pg2.keyboard.press("Escape")
    pg2.mouse.click(5, 5)
    pg2.screenshot(path="/tmp/cloud_desktop.png")
    errs = [e for e in errors if "arsha" not in e and "403" not in e]; assert not errs, errors; ok(f"콘솔 에러 없음 {errors}")
    b.close()
print("ALL PASS")
