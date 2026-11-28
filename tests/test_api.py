import json
import pytest
from fastapi.testclient import TestClient
from backend.main import create_app
from backend import core

SEL = dict(dept="그라나", dest="남포무들마을", level_title="도인", level_sub=1, cat="광석류", box="진은 주괴 상자")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BDO_NO_SYNC", "1")
    table = {4901: 1000, 4263: 7000, 4206: 500}
    prov = core.MockProvider(table)
    app = create_app(data_dir=tmp_path, provider=prov, frontend_dist=tmp_path / "none")
    return TestClient(app), tmp_path


def unlock(c):
    from backend import cloudsync
    import hashlib
    # 실제 비밀번호는 코드에 없으므로 검증 함수를 테스트용으로 우회
    cloudsync.check_password, orig = (lambda pw: True), cloudsync.check_password
    try:
        assert c.post("/api/owner/unlock", json={"pw": "x"}).status_code == 200
    finally:
        cloudsync.check_password = orig


def test_meta(client):
    c, _ = client
    m = c.get("/api/meta").json()
    assert len(m["villages"]) == 10 and m["boxes"]["광석류"][0] == "설원 비취 상자"
    assert m["distance"]["그라나"]["남포무들마을"] == 121.3


def test_calc(client):
    c, _ = client
    r = c.post("/api/calc", json=SEL).json()
    assert r["revenue"] == core.revenue_of({"basePrice": 769731}, 81, 121.3)
    assert [x["tier"] for x in r["routes"]] == [None, "고급", "일반"]
    assert r["routes"][2]["ok"] and r["best"] == 2


def test_calc_errors(client):
    c, _ = client
    assert c.post("/api/calc", json={**SEL, "box": "없는상자"}).status_code == 404
    assert c.post("/api/calc", json={**SEL, "level_sub": 99}).status_code == 400


def test_rank_sorted(client):
    c, _ = client
    r = c.post("/api/rank", json={**SEL, "cat": "광석류", "box": ""}).json()["rows"]
    prof = [x["profit"] for x in r if x["ok"]]
    assert prof == sorted(prof, reverse=True) and len(r) > 5
    assert all(x["ok"] for x in r[:len(prof)])  # 실패 행은 맨 뒤


def test_top10_per_category(client):
    c, _ = client
    t = c.post("/api/top", json={**SEL, "box": ""}).json()["cats"]
    assert set(t) == set(core.CATEGORIES)
    for cat, v in t.items():
        prof = [x["profit"] for x in v["rows"]]
        assert len(prof) <= 10 and prof == sorted(prof, reverse=True) and all(x["ok"] for x in v["rows"]), cat
    assert len(t["작물류"]["rows"]) == 10 and t["작물류"]["missing"] >= 0


def test_edit_requires_owner_unlock(client):
    c, _ = client
    b = c.get("/api/box", params=dict(cat="작물류", name="해바라기 상자")).json()
    body = dict(cat="작물류", name="해바라기 상자", box_id=0, basePrice=1, bsp=1, materials=b["materials"])
    assert c.get("/api/owner/status").json()["owner"] is False
    assert c.put("/api/box", json=body).status_code == 403                 # 잠금 상태에서는 수정 불가
    assert c.post("/api/owner/unlock", json={"pw": "wrong"}).status_code == 403
    assert c.put("/api/box", json=body).status_code == 403
    c.post("/api/owner/lock")


def test_owner_lockout_after_five_failures(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr("time.sleep", lambda s: None)
    codes = [c.post("/api/owner/unlock", json={"pw": "x"}).status_code for _ in range(6)]
    assert codes == [403] * 5 + [429]


def test_selection_is_remembered(client):
    c, _ = client
    assert c.get("/api/meta").json()["saved_sel"] is None
    c.put("/api/sel", json={"dept": "에일마을", "dest": "북포", "cat": "목재류", "box": "x", "lvTitle": "명장", "lvSub": 7, "count": 25, "skipShort": False, "evil": 1})
    assert c.get("/api/meta").json()["saved_sel"] == {"dept": "에일마을", "dest": "북포", "cat": "목재류", "box": "x", "lvTitle": "명장", "lvSub": 7, "count": 25, "skipShort": False}


def test_edit_box_persists_and_changes_calc(client):
    c, tmp = client
    unlock(c)
    b = c.get("/api/box", params=dict(cat="광석류", name="진은 주괴 상자")).json()
    mats = b["materials"]; mats[0]["alt"][0]["id"] = 7000  # 고급 ID 입력
    r = c.put("/api/box", json=dict(cat="광석류", name="진은 주괴 상자", box_id=55433, basePrice=80000, bsp=1, materials=mats))
    assert r.status_code == 200
    saved = json.loads((tmp / "bdo_trade_db.json").read_text(encoding="utf-8"))
    assert saved["광석류"]["진은 주괴 상자"]["basePrice"] == 80000
    res = c.post("/api/calc", json=SEL).json()
    row = res["routes"][1]["rows"][0]
    assert row["qty"] == 40 and row["price"] > 0 and res["routes"][1]["ok"]  # 고급 ID 입력 후 경로 활성화


def test_edit_rejects_material_count_change(client):
    c, _ = client
    unlock(c)
    r = c.put("/api/box", json=dict(cat="작물류", name="해바라기 상자", box_id=0, basePrice=1, bsp=1, materials=[]))
    assert r.status_code == 400


def make_client(tmp_path, monkeypatch, stock):
    monkeypatch.setenv("BDO_NO_SYNC", "1")
    prov = core.MockProvider({4901: 1000}, stock=stock)
    return TestClient(create_app(data_dir=tmp_path, provider=prov, frontend_dist=tmp_path / "none"))


def test_top_skips_boxes_without_stock_and_can_show_them(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch, {4901: 0})                      # 블랙스톤 가루 재고 0 → 모든 경로 부족
    body = {**SEL, "count": 5}
    skip = c.post("/api/top", json={**body, "skip_short": True}).json()["cats"]
    assert all(v["rows"] == [] and v["out"] > 0 for v in skip.values())
    show = c.post("/api/top", json={**body, "skip_short": False}).json()["cats"]
    rows = show["광석류"]["rows"]
    assert rows and all("블랙스톤 가루" in r["short"] for r in rows) and show["광석류"]["out"] == 0


def test_calc_marks_short_materials_by_needed_count(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch, {4263: 100})                    # 재고 100개
    for count, expect_short in ((10, False), (11, True)):                  # 상자 1개당 10개 필요 → 10개=100(충분), 11개=110(부족)
        r = c.post("/api/calc", json={**SEL, "count": count}).json()
        rows = [x for rt in r["routes"] for x in rt["rows"] if x["id"] == 4263]
        assert rows and all(x["short"] is expect_short for x in rows) and all(x["stock"] == 100 for x in rows)


def test_local_server_guards(tmp_path, monkeypatch):
    monkeypatch.setenv("BDO_NO_SYNC", "1")
    c = TestClient(create_app(data_dir=tmp_path, provider=core.MockProvider(), frontend_dist=tmp_path / "none", token="secret-token"))
    assert c.get("/api/meta").status_code == 403                                           # 앱 토큰 없이는 API 불가
    assert c.get("/api/meta", headers={"X-BDO-Token": "wrong"}).status_code == 403
    ok = {"X-BDO-Token": "secret-token"}
    assert c.get("/api/meta", headers=ok).status_code == 200
    assert c.get("/api/meta", headers={**ok, "Host": "evil.example.com"}).status_code == 403   # DNS 리바인딩 차단
    assert c.get("/api/meta", headers={**ok, "Origin": "https://evil.example.com"}).status_code == 403   # 다른 사이트 요청 차단
    assert c.post("/api/owner/unlock", json={"pw": "x"}, headers={"Origin": "https://evil.example.com"}).status_code == 403
    assert c.get("/docs").status_code in (404, 403)                                        # 자동 문서 비공개
    r = c.get("/api/meta", headers=ok)
    assert r.headers["x-frame-options"] == "DENY" and "default-src 'self'" in r.headers["content-security-policy"]


def test_rank_all_categories_with_stock_boxes(client):
    c = client[0] if isinstance(client, tuple) else client
    rows = c.post("/api/rank", json={**SEL, "cat": "광석류", "box": ""}).json()["rows"]
    assert {r["cat"] for r in rows} >= {"광석류", "작물류"}          # 전체 순위: 카테고리 구분 없이 한 목록
    vals = [r["profit"] for r in rows if r["ok"] and not r["out"]]
    assert vals == sorted(vals, reverse=True)
    assert all(set(r["stk"]) == {"일반", "고급", "최상급"} for r in rows)
    top = next(r for r in rows if r["ok"])
    assert top["stk"]["최상급"] is not None and isinstance(top["stk"]["최상급"]["n"], int)   # 등급별 재고는 개수


def test_license_gate_activation_and_revoke(tmp_path):
    import urllib.error, io, json as _j
    from backend import core
    calls = []
    state = {"revoked": False}

    def fake_post(path, body, key="", timeout=10):
        calls.append((path, body))
        if path == "/api/device/activate":
            if body["code"] == "BAD":
                raise urllib.error.HTTPError("u", 403, "x", {}, io.BytesIO(b'{"error":"invalid"}'))
            return {"ok": True, "token": "1.pc" + body["hw"] + ".sig", "label": "초대 001"}
        if state["revoked"]:
            raise urllib.error.HTTPError("u", 403, "x", {}, io.BytesIO(b'{"error":"revoked"}'))
        return {"ok": True}

    c = TestClient(create_app(data_dir=tmp_path, provider=core.MockProvider(), frontend_dist=tmp_path / "none", license_required=True, license_post=fake_post))
    assert c.get("/api/meta").status_code == 402                       # 인증 전에는 모든 기능 차단
    assert c.get("/api/license/status").json()["licensed"] is False
    r = c.post("/api/license/activate", json={"code": "BAD"}).json()
    assert r["ok"] is False and "유효하지" in r["message"]
    r = c.post("/api/license/activate", json={"code": "https://x/i/ABCDEFGHIJKLMNOP"}).json()
    assert r["ok"] and r["licensed"]
    assert c.get("/api/meta").status_code == 200
    assert (tmp_path / "license.json").exists()
    # 같은 PC 에서 다시 시작해도(저장된 토큰) 바로 통과
    c2 = TestClient(create_app(data_dir=tmp_path, provider=core.MockProvider(), frontend_dist=tmp_path / "none", license_required=True, license_post=fake_post))
    assert c2.get("/api/meta").status_code == 200
    # 서버에서 폐기/기기 해제 → 다음 확인 때 잠김
    state["revoked"] = True
    from backend.license import License
    L = License(tmp_path, required=True, post=fake_post); L.check()
    assert L.licensed() is False
    hws = {b["hw"] for p, b in calls if p == "/api/device/activate"}
    assert len(hws) == 1 and len(next(iter(hws))) == 32                      # 기기 고유값은 항상 동일(재설치해도 같은 기기)


def test_crate_tiers_for_crops_and_mushrooms(client):
    """작물·버섯은 가공이 없음: 일반/고급/특상품 상자가 각각 같은 등급 재료 10개로 만들어지는 별개의 상자."""
    c, _ = client
    for cat, base in (("작물류", "당근"), ("버섯류", "송아리 버섯")):
        names = [f"{base} 상자", f"고급 {base} 상자", f"특상품 {base} 상자"]
        for n, tier in zip(names, ("일반", "고급", "최상급")):
            b = c.get("/api/box", params=dict(cat=cat, name=n)).json()
            assert len(b["materials"]) == 1 and b["materials"][0]["amount"] == 10 and "alt" not in b["materials"][0], n
            assert core.crate_tier(cat, n) == tier
            r = c.post("/api/calc", json={**SEL, "cat": cat, "box": n}).json()
            assert len(r["routes"]) == 1 and r["routes"][0]["rows"][0]["qty"] == 10
    hb = c.get("/api/box", params=dict(cat="작물류", name="고급 당근 상자")).json()
    assert hb["box_id"] == 7551 and hb["basePrice"] == 8400 and hb["materials"][0]["id"] == 54004
    rows = c.post("/api/rank", json={**SEL, "skip_short": False}).json()["rows"]
    r1 = next(x for x in rows if x["box"] == "고급 당근 상자")
    assert r1["rt"] == "고급" and r1["route"] == "고급" and r1["stk"]["고급"] is not None and r1["stk"]["일반"] is None and r1["stk"]["최상급"] is None
    r2 = next(x for x in rows if x["box"] == "특상품 당근 상자")
    assert r2["rt"] == "최상급" and r2["route"] == "특상품"


def test_plain_ore_and_wood_boxes_are_normal_tier(client):
    """가공(alt)이 없는 원석/원목 상자는 '최종품'이 아니라 일반 등급 재료 10개 → 일반 칸·'일반' 표기."""
    c, _ = client
    rows = c.post("/api/rank", json={**SEL, "skip_short": False}).json()["rows"]
    for n in ("구리 광석 상자", "철 광석 상자", "소나무 원목 상자", "자작나무 원목 상자"):
        r = next(x for x in rows if x["box"] == n)
        assert r["rt"] == "일반" and r["route"] == "일반" and r["stk"]["일반"] is not None and r["stk"]["최상급"] is None, n
        calc = c.post("/api/calc", json={**SEL, "cat": "광석류" if "광석" in n else "목재류", "box": n}).json()
        assert calc["routes"][0]["label"] == "일반 구매"
    r = next(x for x in rows if x["box"] == "진은 주괴 상자")
    assert r["route"] != "일반 " and r["stk"]["일반"] is not None and r["stk"]["최상급"] is not None   # 가공 경로 있는 상자는 3등급 모두


def test_static_no_cache(tmp_path):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    d = tmp_path / "dist"; d.mkdir(); (d / "index.html").write_text("<html></html>")
    c = TestClient(create_app(data_dir=tmp_path / "data", frontend_dist=d))
    assert c.get("/").headers["cache-control"] == "no-cache"
