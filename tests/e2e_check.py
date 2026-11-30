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
    # --- 정렬(헤더 클릭 = 방향 전환, ▲▼ 직접 클릭)
    rows_ = lambda: pg.get_by_test_id("rank-table").locator("tbody tr")
    col = lambda n: pg.get_by_test_id("rank-table").locator(f"tbody tr td:nth-child({n})").all_inner_texts()
    def num(t):
        if t in ("-", "?"): return None
        m = 1e8 if t.endswith("억") else 1e4 if t.endswith("만") else 1
        return float(t.rstrip("억만").replace(",", "").replace("%", "")) * m
    pg.get_by_test_id("sort-box").click(); names = col(2); assert names == sorted(names), names[:5]; ok("정렬: 상자 가나다순")
    pg.get_by_test_id("sort-box").click(); names = col(2); assert names == sorted(names, reverse=True); ok("정렬: 상자 역순(헤더 재클릭)")
    pg.get_by_test_id("sort-cat").click(); cats = col(3); order = ["광석류", "목재류", "작물류", "버섯류"]
    idx = [order.index(c) for c in cats]; assert idx == sorted(idx); ok("정렬: 분류 광석→목재→작물→버섯")
    pg.get_by_test_id("sort-cat").click(); idx = [order.index(c) for c in col(3)]; assert idx == sorted(idx, reverse=True); assert "▼" in pg.get_by_test_id("sort-cat").inner_text(); ok("정렬: 한 번 더 누르면 ▼ 역순")
    pg.get_by_test_id("sort-route").click(); rank_ = {"특상품": 0, "최종품": 0, "고급": 1, "일반": 2, "-": 3}
    rr = [rank_[t] for t in col(4)]; assert rr == sorted(rr) and rr[0] == 0; ok("정렬: 최적 경로 특상품→고급→일반→-")
    for key, n in (("sort-stk일반", 5), ("sort-stk고급", 6), ("sort-stk최상급", 7), ("sort-cost", 8), ("sort-profit", 9), ("sort-rate", 10)):
        pg.get_by_test_id(key).click()
        if pg.get_by_test_id(key).inner_text().find("▲") < 0: pg.get_by_test_id(key).click()
        vals = [v for v in map(num, col(n)) if v is not None]; assert vals == sorted(vals), (key, vals[:6])
        pg.get_by_test_id(key).click(); assert "▼" in pg.get_by_test_id(key).inner_text()
        raw = list(map(num, col(n))); vals = [v for v in raw if v is not None]
        assert vals == sorted(vals, reverse=True), (key, vals[:6])
        assert all(v is None for v in raw[len(vals):]), key          # 값 없는 행('-')은 항상 맨 아래
    ok("정렬: 재고·원가·순수익·수익률 숫자순(오름/내림), 값 없는 행은 아래")
    pg.get_by_test_id("sort-no").click(); pg.get_by_test_id("sort-no").click(); assert "▼" in pg.get_by_test_id("sort-no").inner_text(); nums = [int(x) for x in col(1)]; assert nums == sorted(nums, reverse=True); ok("정렬: # 역순")
    pg.get_by_test_id("sort-no").click(); assert "▲" in pg.get_by_test_id("sort-no").inner_text(); nums = [int(x) for x in col(1)]; assert nums == sorted(nums); ok("정렬: # 순위순(기본)")
    # --- 필요 상자 입력(비우고 다시 입력, 쉼표, 범위) / 수익률 쉼표 / 툴팁
    c = pg.get_by_test_id("count"); c.fill(""); assert c.input_value() == ""; c.fill("25"); assert c.input_value() == "25"
    c.fill("1234567"); assert c.input_value() == "9,999"; c.fill("0"); assert c.input_value() == "1"; c.fill("10"); c.blur(); ok("필요 상자: 비우고 재입력, 9,999 상한, 쉼표")
    rates = pg.get_by_test_id("rank-table").locator("tbody tr td:nth-child(10)").all_inner_texts()
    big = [r for r in rates if r.endswith("%") and float(r[:-1].replace(",", "")) >= 1000]
    assert all("," in r for r in big), big[:3]; ok("수익률 천 단위 쉼표")
    assert "정렬" in (pg.get_by_test_id("sort-cost").get_attribute("title") or ""); ok("정렬 툴팁")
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
