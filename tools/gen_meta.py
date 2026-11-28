"""파이썬 core.py의 상수를 웹앱용 JSON으로 내보내고, JS 포팅 검증용 기준값(fixtures)을 만든다."""
import json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from backend import core

meta = {
    "villages": core.VILLAGES, "dests": core.DESTS, "categories": core.CATEGORIES,
    "level_counts": core.LEVEL_COUNTS, "first_boxes": core.FIRST_BOXES,
    "distance": {d: {t: core.distance_bonus(d, t) for t in core.DESTS} for d in core.VILLAGES},
    "bsp_id": core.BSP_ID, "ratio": core.RATIO,
}
(ROOT / "frontend/src/meta.js").write_text("// 자동 생성: python tools/gen_meta.py (backend/core.py 상수)\nexport default " + json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

db = json.loads((ROOT / "data/bdo_trade_db.seed.json").read_text(encoding="utf-8"))
rnd = random.Random(7)
cases = []
for cat in core.CATEGORIES:
    for name, box in db[cat].items():
        ids = sorted(core.box_ids(box))
        for variant in range(3):
            prices = {i: (0 if rnd.random() < (0.15 if variant == 2 else 0.0) else rnd.randint(100, 900000)) for i in ids}
            lvl = rnd.choice([1, 50, 81, 130]); dist = rnd.choice([115.3, 121.3, 150.0])
            rev = core.revenue_of(box, lvl, dist)
            routes = core.evaluate_box(box, prices, rev)
            cases.append({"cat": cat, "name": name, "prices": {str(k): v for k, v in prices.items()}, "lvl": lvl, "dist": dist,
                          "rev": rev, "routes": routes, "best": core.best_index(routes), "ids": ids})
order = {c: core.ordered_boxes(db, c) for c in core.CATEGORIES}
(ROOT / "frontend/tests/fixtures.json").write_text(json.dumps({"cases": cases, "order": order, "level_map": core.LEVEL_MAP}, ensure_ascii=False), encoding="utf-8")
print(len(cases), "cases")
