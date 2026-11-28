import json
from backend import core

DB = json.loads(open("data/bdo_trade_db.seed.json", encoding="utf-8").read())


def test_level_map():
    assert core.LEVEL_MAP["초급 1"] == 1 and core.LEVEL_MAP["명장 30"] == 80 and core.LEVEL_MAP["도인 50"] == 130
    assert len(core.LEVEL_MAP) == 130


def test_ordered_boxes():
    o = core.ordered_boxes(DB, "광석류")[:4]
    assert o == ["설원 비취 상자", "설원 흑요석 상자", "바나듐 주괴 상자", "티타늄 주괴 상자"]
    assert core.ordered_boxes(DB, "목재류")[:3] == ["설원 목재 상자", "딱총나무 원목 상자", "야자수 원목 상자"]
    assert core.ordered_boxes(DB, "버섯류")[:3] == ["호랑이 버섯 상자", "고급 호랑이 버섯 상자", "특상품 호랑이 버섯 상자"]
    assert core.ordered_boxes(DB, "작물류")[:5] == ["특상품 마늘 상자", "특상품 후추 상자", "특상품 양파 상자", "딸기 상자", "고급 딸기 상자"]
    for c in core.CATEGORIES:  # 누락/중복 없음
        o = core.ordered_boxes(DB, c)
        assert sorted(o) == sorted(DB[c]) and len(set(o)) == len(o)


def test_revenue_matches_legacy_formula():
    box = {"basePrice": 100000}
    # 기존: floor(base * (1+dist/100) * (1+lvl/200+0.05))
    assert abs(core.revenue_of(box, 130, 121.3) - 100000 * 2.213 * 1.7) < 1


def test_evaluate_routes():
    box = DB["광석류"]["진은 주괴 상자"]
    prices = {4901: 1000, 4263: 7000, 4206: 500}  # 고급 시세 없음
    r = core.evaluate_box(box, prices, 200000)
    assert [x["label"] for x in r] == ["최종품 구매", "고급 가공", "일반 가공"]
    assert r[0]["cost"] == 7000 * 10 + 1000 and r[0]["ok"]
    assert not r[1]["ok"]                      # 고급 시세 없음
    assert r[2]["cost"] == 500 * 80 + 1000 and r[2]["ok"]   # 일반 8배
    assert r[2]["rows"][0]["qty"] == 80
    assert core.best_index(r) == 2


def test_plain_box_has_single_route():
    r = core.evaluate_box(DB["작물류"]["해바라기 상자"], {4901: 1, 7308: 10}, 5000)
    assert len(r) == 1 and r[0]["cost"] == 101


def test_missing_price_marks_not_ok():
    r = core.evaluate_box(DB["작물류"]["해바라기 상자"], {4901: 1}, 5000)
    assert not r[0]["ok"]


def test_merge_keeps_user_values(tmp_path):
    seed = json.loads(json.dumps(DB))
    user = json.loads(json.dumps(DB))
    for c in (v for k, v in user.items() if not k.startswith("_")):
        for b in c.values():
            for m in b["materials"]:
                m.pop("alt", None)
    user["작물류"]["해바라기 상자"]["basePrice"] = 777  # 사용자 수정
    seed["광석류"]["진은 주괴 상자"]["materials"][0]["alt"][0]["id"] = 9999
    assert core.merge_seed(user, seed)
    assert user["작물류"]["해바라기 상자"]["basePrice"] == 777
    assert user["광석류"]["진은 주괴 상자"]["materials"][0]["alt"][0]["id"] == 9999
    assert not core.merge_seed(user, seed)  # 멱등


def test_load_db_creates_and_uses_legacy(tmp_path):
    seed = tmp_path / "seed.json"; seed.write_text(json.dumps(DB, ensure_ascii=False), encoding="utf-8")
    legacy_db = json.loads(json.dumps(DB)); legacy_db["작물류"]["해바라기 상자"]["basePrice"] = 4242
    for c in (v for k, v in legacy_db.items() if not k.startswith("_")):
        for b in c.values():
            for m in b["materials"]: m.pop("alt", None)
    legacy = tmp_path / "legacy.json"; legacy.write_text(json.dumps(legacy_db, ensure_ascii=False), encoding="utf-8")
    db = core.load_db(tmp_path / "active.json", seed, legacy=legacy)
    assert db["작물류"]["해바라기 상자"]["basePrice"] == 4242            # 기존 수정값 계승
    assert db["광석류"]["진은 주괴 상자"]["materials"][0]["alt"]    # 신규 alt 병합
    assert (tmp_path / "active.json").exists()


def test_price_provider_cache(monkeypatch):
    p = core.PriceProvider(ttl=60); n = {"c": 0}
    def fake(i): n["c"] += 1; return 123, ""
    monkeypatch.setattr(p, "_fetch", fake)
    assert p.get_many([1, 2, 2, 0]) == {1: 123, 2: 123}
    c = n["c"]; p.get_many([1, 2]); assert n["c"] == c               # 캐시 적중
    p.get_many([1, 2], force=True); assert n["c"] == c + 2           # 강제 새로고침


def test_parse_variants():
    assert core.PriceProvider._parse([{"basePrice": 5}]) == 5
    assert core.PriceProvider._parse({"basePrice": 7}) == 7
    assert core.PriceProvider._parse({}) == 0 and core.PriceProvider._parse([]) == 0


def alts_of(cat, box, idx=0):
    return [(a["tier"], a["name"], a.get("qty")) for a in DB[cat][box]["materials"][idx]["alt"]]


def test_ore_alt_names_and_alloy_recipes_from_sheet():
    assert DB["광석류"]["설원 비취 상자"]["materials"][1]["alt"][0]["name"] == "녹아내린 녹 조각"
    assert alts_of("광석류", "황동 주괴 상자") == [("고급", "녹아내린 구리 조각", 2), ("고급", "녹아내린 아연 조각", 2),
                                              ("일반", "구리 광석", 4), ("일반", "아연 광석", 4)]
    assert [a[1] for a in alts_of("광석류", "청동 주괴 상자")] == ["녹아내린 구리 조각", "녹아내린 주석 조각", "구리 광석", "주석 광석"]
    assert alts_of("광석류", "강철 주괴 상자") == [("고급", "녹아내린 철 조각", 2), ("고급", "석탄", 2), ("일반", "철 광석", 4), ("일반", "석탄", 2)]


def test_alloy_routes_use_both_components():
    box = json.loads(json.dumps(DB["광석류"]["황동 주괴 상자"]))
    for a, i in zip(box["materials"][0]["alt"], (11, 22, 4003, 4005)): a["id"] = i
    r = core.evaluate_box(box, {4901: 100, 11: 1000, 22: 2000, 4003: 300, 4005: 400}, 999999)
    g, n = r[1], r[2]                              # 주괴 10개: 고급=조각 20+20, 일반=광석 40+40 (8개 = 최종 1개)
    assert [(x["qty"], x["price"]) for x in g["rows"][:2]] == [(20, 1000), (20, 2000)] and g["cost"] == 20*1000 + 20*2000 + 100 and g["ok"]
    assert [(x["qty"], x["price"]) for x in n["rows"][:2]] == [(40, 300), (40, 400)] and n["cost"] == 40*300 + 40*400 + 100 and n["ok"]


def test_steel_uses_coal_in_both_routes():
    box = json.loads(json.dumps(DB["광석류"]["강철 주괴 상자"]))
    for a, i in zip(box["materials"][0]["alt"], (1, 2, 3, 4)): a["id"] = i
    r = core.evaluate_box(box, {4901: 10, 1: 100, 2: 50, 3: 10, 4: 50}, 10**7)
    assert r[1]["cost"] == 20*100 + 20*50 + 10 and r[2]["cost"] == 40*10 + 20*50 + 10


def test_material_without_alt_is_bought_directly_in_tier_route():
    box = json.loads(json.dumps(DB["광석류"]["설원 비취 상자"]))   # 비취(고급 단계 없음, 일반=비취 원석 2:1) + 녹 주괴
    jade, nok = box["materials"]
    jade["alt"][0]["id"] = 77; nok["alt"][0]["id"] = 88; nok["alt"][1]["id"] = 99
    p = {4901: 10, jade["id"]: 1000, 77: 300, 88: 200, 99: 50, nok["id"]: 5000}
    r = {x["tier"]: x for x in core.evaluate_box(box, p, 10**6)}
    assert r["고급"]["rows"][0]["name"].endswith("(직접 구매)") and r["고급"]["rows"][0]["qty"] == 5
    assert r["고급"]["cost"] == 5*1000 + 20*200 + 10                  # 비취 5 + 녹 조각 20(주괴 5×4)
    assert r["일반"]["cost"] == 10*300 + 40*50 + 10                   # 비취 원석 10(비취 5×2) + 녹 광석 40(5×8)
    assert r["고급"]["ok"] and r["일반"]["ok"]


def test_merge_replaces_alt_on_version_bump_and_keeps_user_ids():
    seed = json.loads(json.dumps(DB))
    seed["광석류"]["황동 주괴 상자"]["materials"][0]["alt"][1]["id"] = 0       # seed에 ID가 없는 항목만 사용자 값 승계
    user = json.loads(json.dumps(seed)); user["_meta"] = {"alt_version": 1}
    user["광석류"]["황동 주괴 상자"]["materials"][0]["alt"] = [          # 이전 버전(수량 5, 조각 ID 입력됨)
        {"tier": "고급", "name": "녹아내린 구리 조각", "id": 555, "qty": 5}, {"tier": "고급", "name": "녹아내린 아연 조각", "id": 777, "qty": 5}]
    user["광석류"]["황동 주괴 상자"]["basePrice"] = 123456                   # 사용자 원가 수정
    assert core.merge_seed(user, seed)
    got = user["광석류"]["황동 주괴 상자"]["materials"][0]["alt"]
    assert [(a["tier"], a["name"], a["id"], a["qty"]) for a in got][:2] == [("고급", "녹아내린 구리 조각", 4057, 2), ("고급", "녹아내린 아연 조각", 777, 2)]
    assert len(got) == 4 and user["_meta"]["alt_version"] == seed["_meta"]["alt_version"]
    assert user["광석류"]["황동 주괴 상자"]["basePrice"] == 123456
    assert not core.merge_seed(user, seed)   # 멱등 (버전 같으면 교체 안 함)


def test_obsidian_box_same_as_jade():
    b = DB["광석류"]["설원 흑요석 상자"]["materials"][0]
    assert b["name"] == "흑요석" and b["alt"] == [{"tier": "일반", "name": "흑요석 원석", "id": 4207, "qty": 2}]


def test_ore_box_names_and_no_premium_cactus():
    ore = list(DB["광석류"])
    assert {"바나듐 상자", "티타늄 상자", "진은 상자", "바나듐 주괴 상자", "티타늄 주괴 상자", "진은 주괴 상자"} <= set(ore)
    assert "바나듐 광석 상자" not in ore and "티타늄 광석 상자" not in ore
    assert "특상품 천년초 상자" not in DB["작물류"] and "천년초 상자" in DB["작물류"]
    assert not any(n == "특상품 천년초 상자" for n in core.ordered_boxes(DB, "작물류"))


def test_merge_renames_and_removes_in_existing_db():
    old = json.loads(json.dumps(DB)); old["_meta"] = {"alt_version": 3}          # schema_version 없음 = 이전 DB
    old["광석류"] = {("바나듐 광석 상자" if k == "바나듐 상자" else k): v for k, v in old["광석류"].items() if k != "진은 상자"}
    old["광석류"]["바나듐 광석 상자"]["basePrice"] = 9999                          # 사용자 수정값
    old["작물류"]["특상품 천년초 상자"] = {"box_id": 0, "basePrice": 1, "materials": [], "bsp": 1}
    assert core.merge_seed(old, json.loads(json.dumps(DB)))
    assert "바나듐 광석 상자" not in old["광석류"] and old["광석류"]["바나듐 상자"]["basePrice"] == 9999
    assert "진은 상자" in old["광석류"] and "특상품 천년초 상자" not in old["작물류"]
    assert not core.merge_seed(old, json.loads(json.dumps(DB)))                    # 재실행해도 변화 없음


def test_user_ids_applied_and_missing_grades_removed():
    steel = DB["광석류"]["강철 주괴 상자"]["materials"][0]["alt"]
    assert [(a["tier"], a["name"], a["id"]) for a in steel] == [
        ("고급", "녹아내린 철 조각", 4051), ("고급", "석탄", 4007), ("일반", "철 광석", 4001), ("일반", "석탄", 4007)]
    assert DB["광석류"]["진은 상자"]["materials"][0] == {"id": 4206, "name": "진은", "amount": 10}
    assert [a["name"] for a in DB["광석류"]["진은 주괴 상자"]["materials"][0]["alt"]] == ["녹아내린 진은 조각", "진은"]
    for n in ("꾀꼬리", "붉은 점박이 광대", "상황", "망태"):          # 고급 품목이 시장에 없음 → 고급 상자는 만들지 않음
        assert f"고급 {n} 버섯 상자" not in DB["버섯류"], n


def test_merge_fills_blank_material_id_on_version_bump():
    old = json.loads(json.dumps(DB)); old["_meta"] = {"alt_version": 3, "schema_version": 1}
    old["광석류"]["진은 상자"]["materials"][0] = {"id": 0, "name": "진은 광석", "amount": 10}
    assert core.merge_seed(old, json.loads(json.dumps(DB)))
    assert old["광석류"]["진은 상자"]["materials"][0] == {"id": 4206, "name": "진은", "amount": 10}


def test_coal_bundle_recipe():
    b = DB["광석류"]["석탄 꾸러미"]                      # 가공석탄 5 + 블랙스톤 가루 1 / 가공석탄 = 석탄 5 가열
    assert b["materials"] == [{"id": 4070, "name": "가공석탄", "amount": 5, "alt": [{"tier": "일반", "name": "석탄", "id": 4007, "qty": 5}]}] and b["bsp"] == 1
    routes = core.evaluate_box({**b, "basePrice": 10000}, {4070: 1000, 4007: 100, 4901: 100}, 20000)
    assert [r["label"].split(" ")[0] for r in routes] == ["최종품", "일반"] and routes[1]["cost"] == 5 * 5 * 100 + 100


def test_songro_special_removed_and_prices_corrected():
    assert "특상품 송로 버섯 상자" not in DB["버섯류"] and "고급 송로 버섯 상자" not in DB["버섯류"]
    assert "송로 버섯 상자" in DB["버섯류"]
    assert DB["광석류"]["진은 상자"]["basePrice"] == 12900 and DB["광석류"]["석탄 꾸러미"]["basePrice"] == 6900


def test_schema_migration_removes_and_sets_prices_on_old_db():
    old = json.loads(json.dumps(DB)); old["_meta"] = {"alt_version": 5, "schema_version": 1}
    old["버섯류"]["특상품 송로 버섯 상자"] = {"box_id": 0, "basePrice": 0, "bsp": 1, "materials": []}
    old["광석류"]["진은 상자"]["basePrice"] = 38700
    assert core.merge_seed(old, json.loads(json.dumps(DB)))
    assert "특상품 송로 버섯 상자" not in old["버섯류"] and old["광석류"]["진은 상자"]["basePrice"] == 12900
    assert old["_meta"]["schema_version"] == 2


def test_diff_apply_roundtrip():
    sb = DB["광석류"]["강철 주괴 상자"]
    ed = json.loads(json.dumps(sb)); ed["basePrice"] += 5; ed["materials"][0]["alt"][0]["id"] = 9999; ed["materials"][0]["alt"][1]["qty"] = 3
    d = core.diff_box(sb, ed)
    assert d["basePrice"] == sb["basePrice"] + 5 and core.apply_diff(sb, d) == ed
    assert core.diff_box(sb, sb) is None and core.apply_diff(sb, None) == sb


def test_version_sync_and_stock_tiers():
    import json, re
    from pathlib import Path
    from backend import version, updater
    pkg = json.loads((Path(__file__).resolve().parent.parent / "frontend" / "package.json").read_text(encoding="utf-8"))["version"]
    assert pkg == version.VERSION
    assert updater.parse_ver("v1.2.0") > updater.parse_ver("1.1.9") and updater.parse_ver("1.10.0") > updater.parse_ver("1.9.9")
    assert not updater.parse_ver("1.1.0") > updater.parse_ver("1.1.0")


def test_crop_boxes_have_no_processing_and_old_alt_is_removed():
    for cat in ("작물류", "버섯류"):
        for n, b in DB[cat].items():
            assert all("alt" not in m for m in b["materials"]), n
    assert DB["작물류"]["고급 당근 상자"]["box_id"] == 7551
    old = json.loads(json.dumps(DB))
    old["_meta"]["alt_version"] = 6
    old["작물류"]["특상품 당근 상자"]["materials"][0]["alt"] = [{"tier": "고급", "name": "고급 당근", "id": 54004}]
    assert core.merge_seed(old, DB)
    assert "alt" not in old["작물류"]["특상품 당근 상자"]["materials"][0]
