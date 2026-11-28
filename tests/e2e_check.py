"""E2E: 서버(BDO_MOCK=1, 포트 8765) 실행 후 `python tests/e2e_check.py` — 시스템 Chrome 사용"""
import os, sys
from playwright.sync_api import sync_playwright, expect

URL = os.environ.get("BDO_URL", "http://127.0.0.1:8765")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
errors = []

def ok(name): print("PASS", name)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": 820, "height": 1000})
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(URL); pg.evaluate("localStorage.clear()"); pg.reload()

    expect(pg.get_by_test_id("top-panel")).to_be_visible()   # 실행 시 TOP10 탭이 기본
    expect(pg.get_by_test_id("top-작물류").locator("li.toprow")).to_have_count(10)
    expect(pg.get_by_test_id("top-광석류").locator("li.toprow").first).to_be_visible(); ok("실행 시 카테고리별 TOP10 표시")
    pg.get_by_test_id("top-작물류").locator("li.toprow").first.click()
    expect(pg.get_by_test_id("routes")).to_be_visible(); ok("TOP10 행 클릭 → 계산 이동")
    pg.get_by_test_id("tab-top").click(); expect(pg.get_by_test_id("top-panel")).to_be_visible()
    pg.get_by_test_id("tab-calc").click()
    pg.get_by_test_id("cat").get_by_role("button", name="광석류").click()
    expect(pg.get_by_test_id("dept").locator("button")).to_have_count(10); ok("출발 마을 10개")
    expect(pg.get_by_test_id("chips").locator("button").first).to_have_text("설원 비취 상자"); ok("광석류 첫 상자")
    imgs = pg.eval_on_selector_all(".icon img", "els => els.map(e => e.complete && e.naturalWidth > 0)")
    assert all(imgs) and len(imgs) == 16, imgs; ok("아이콘 16개 로드")

    pg.get_by_test_id("cat").get_by_role("button", name="작물류").click()
    expect(pg.get_by_test_id("chips").locator("button").first).to_have_text("특상품 마늘 상자"); ok("작물류 순서")
    names = pg.get_by_test_id("chips").locator("button").all_inner_texts()
    assert names.index("고급 당근 상자") == names.index("당근 상자") + 1 == names.index("특상품 당근 상자") - 1, names   # 일반 → 고급 → 특상품
    pg.get_by_test_id("chips").get_by_role("button", name="고급 당근 상자", exact=True).click()
    expect(pg.get_by_test_id("routes").locator("tbody tr")).to_have_count(1); ok("작물·버섯은 가공 경로 없이 1개(상자별 등급)")
    expect(pg.get_by_test_id("status")).to_contain_text("시세 갱신")
    rows = pg.get_by_test_id("routes").locator("tbody tr")
    assert "ID/시세 필요" not in rows.nth(0).inner_text() and "★" in rows.nth(0).inner_text()
    ok("고급 당근 상자 정상 계산")
    pg.screenshot(path="/tmp/shot_calc.png", full_page=True)

    pg.get_by_test_id("dept").get_by_role("button", name="벨리아").click()
    expect(pg.get_by_test_id("bonus")).to_contain_text("115.3%"); ok("거리 보너스 갱신")
    rev_before = pg.get_by_test_id("revenue").inner_text()
    expect(pg.get_by_test_id("lv-title")).to_have_count(0); ok("무역 레벨 카드는 기본 접힘")
    pg.get_by_test_id("lv-toggle").click()                      # 접혀 있는 레벨 카드 펼치기
    expect(pg.get_by_test_id("lv-title")).to_be_visible()
    pg.get_by_test_id("lv-title").get_by_role("button", name="명장", exact=True).click()
    expect(pg.get_by_test_id("lv-sub").locator("button")).to_have_count(30); ok("레벨 칩 선택(등급 → 숫자)")
    pg.get_by_test_id("lv-sub").get_by_role("button", name="12", exact=True).click()
    pg.wait_for_function("t => document.querySelector('[data-testid=revenue]').innerText !== t", arg=rev_before); ok("레벨 변경 자동 재계산")

    pg.get_by_test_id("tab-rank").click()
    expect(pg.get_by_test_id("rank-table").locator("tbody tr").first).to_be_visible()
    n = pg.get_by_test_id("rank-table").locator("tbody tr").count(); assert n > 20, n; ok(f"순위 {n}행")
    vals = pg.eval_on_selector_all("[data-testid=rank-table] tbody tr.good td:nth-child(9), [data-testid=rank-table] tbody tr.bad td:nth-child(9)",
                                   "els => els.map(e => parseInt(e.innerText.replace(/,/g,'')))")
    assert vals == sorted(vals, reverse=True); ok("순위 내림차순")
    pg.screenshot(path="/tmp/shot_rank.png")
    pg.get_by_test_id("rank-table").locator("tbody tr").first.click()
    expect(pg.get_by_test_id("calc-panel")).to_be_visible(); ok("순위 행 클릭 → 계산 탭 이동")

    pg.get_by_test_id("cat").get_by_role("button", name="광석류").click()
    pg.get_by_test_id("chips").get_by_role("button", name="진은 주괴 상자", exact=True).click()
    for _ in range(4): pg.get_by_test_id("logo").click()
    pg.get_by_test_id("pw-input").fill("testpw"); pg.get_by_test_id("pw-ok").click()
    pg.get_by_test_id("edit-btn").click()
    expect(pg.get_by_test_id("modal")).to_be_visible()
    pg.get_by_test_id("alt-id-0").fill("7000")
    pg.screenshot(path="/tmp/shot_edit.png")
    pg.get_by_test_id("save").click()
    expect(pg.get_by_test_id("modal")).to_have_count(0)
    pg.wait_for_function("() => !document.querySelector('[data-testid=routes]').innerText.includes('ID/시세 필요')", timeout=8000)
    assert "ID/시세 필요" not in pg.get_by_test_id("routes").locator("tbody tr").nth(1).inner_text()
    ok("수정창에서 고급 ID 저장 → 경로 활성화")

    pg.reload()
    expect(pg.get_by_test_id("chips").locator("button.on")).to_have_text("진은 주괴 상자")
    expect(pg.get_by_test_id("lv-title").locator("button.on")).to_have_text("명장"); expect(pg.get_by_test_id("lv-sub").locator("button.on")).to_have_text("12"); ok("선택값·펼침 상태 새로고침 후 복원")
    pg.get_by_test_id("lv-toggle").click(); expect(pg.get_by_test_id("lv-toggle")).to_contain_text("명장 12"); ok("접으면 현재 레벨 요약 표시")
    b.close()

fatal = [e for e in errors if "favicon" not in e]
assert not fatal, fatal
print("ALL PASS, console errors:", len(fatal))
