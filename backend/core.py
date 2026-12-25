"""검은사막 가공무역 계산기 - 순수 로직 (UI/서버와 무관, 테스트 대상)"""
import json
import math
import os
import re
import shutil
import ssl
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BSP_ID = 4901  # 블랙스톤 가루
RATIO = {"고급": 4, "일반": 8}  # 고급 4개 / 일반 8개 = 최종품 1개
CACHE_TTL = 60

LEVEL_COUNTS = {"초급": 10, "견습": 10, "숙련": 10, "전문": 10, "장인": 10, "명장": 30, "도인": 50}


def build_level_map():
    m, i = {}, 1
    for title, n in LEVEL_COUNTS.items():
        for sub in range(1, n + 1):
            m[f"{title} {sub}"] = i
            i += 1
    return m


LEVEL_MAP = build_level_map()

VILLAGES = ["벨리아", "하이델", "칼페온", "타리프 마을", "알티노바",
            "모래알 바자르", "발렌시아", "그라나", "오드락시아", "에일마을"]
DESTS = ["남포무들마을", "북포"]
CATEGORIES = ["광석류", "목재류", "작물류", "버섯류"]

DISTANCE_MATRIX = {
    "벨리아": {"남포무들마을": 115.3, "북포": 134.1},
    "하이델": {"남포무들마을": 121.5, "북포": 140.8},
    "칼페온": {"남포무들마을": 108.4, "북포": 131.0},
    "알티노바": {"남포무들마을": 140.6, "북포": 150.0},
    "타리프 마을": {"남포무들마을": 140.6, "북포": 150.0},
    "모래알 바자르": {"남포무들마을": 149.0, "북포": 150.0},
    "발렌시아": {"남포무들마을": 150.0, "북포": 150.0},
    "드벤크룬": {"남포무들마을": 135.5, "북포": 150.0},
    "그라나": {"남포무들마을": 121.3, "북포": 142.5},
    "오드락시아": {"남포무들마을": 141.8, "북포": 150.0},
    "에일마을": {"남포무들마을": 145.1, "북포": 150.0},
}


def distance_bonus(dept, dest):
    return DISTANCE_MATRIX.get(dept, {}).get(dest, 150.0)


# 카테고리별 상단 고정 순서 (나머지는 DB 순서 / 작물·버섯은 일반 바로 뒤에 특상품이 따라옴)
FIRST_BOXES = {
    "광석류": ["설원 비취 상자", "설원 흑요석 상자", "바나듐 주괴 상자", "티타늄 주괴 상자"],
    "목재류": ["설원 목재 상자", "딱총나무원목 상자", "야자수원목상자"],
    "버섯류": ["호랑이 버섯 상자"],
    "작물류": ["특상품 마늘 상자", "특상품 후추 상자", "특상품 양파 상자", "딸기 상자", "산딸기 상자"],
}


TIER_LABEL = {"일반": "일반", "고급": "고급", "최상급": "특상품"}


def crate_tier(cat, name, box=None):
    """가공 없이 같은 등급 재료 10개로 만드는 상자의 등급: 일반 / 고급 / 최상급(특상품). 가공 경로가 있는 상자는 None.
    작물·버섯은 상자 이름이 곧 등급, 광석·목재는 가공(alt)이 없는 상자(원석/원목 10개)만 일반."""
    if cat in ("작물류", "버섯류"):
        return "최상급" if name.startswith("특상품") else "고급" if name.startswith("고급 ") else "일반"
    if box is not None and not any(m.get("alt") for m in box.get("materials", [])):
        return "일반"
    return None


def ordered_boxes(db, cat):
    names = list(db.get(cat, {}).keys())
    norm = {n.replace(" ", ""): n for n in names}
    first = []
    for want in FIRST_BOXES.get(cat, []):
        n = norm.get(want.replace(" ", ""))
        if n and n not in first:
            first.append(n)
            if cat in ("작물류", "버섯류") and not n.startswith(("특상품", "고급 ")):
                for pre in ("고급 ", "특상품 "):
                    twin = norm.get((pre + n).replace(" ", ""))
                    if twin and twin not in first:
                        first.append(twin)
    return first + [n for n in names if n not in first]


# ---------------------------------------------------------------- DB
def merge_seed(db, seed):
    """seed의 하위재료(alt)·신규 상자를 db에 병합 (사용자 수정 원가는 유지). 변경 여부 반환.
    seed의 _meta.alt_version이 db보다 높으면 alt 구성(이름/수량/단계)을 seed로 교체하되, 같은 (단계,이름)의 사용자 입력 ID는 승계."""
    changed = False
    sm_ = seed.get("_meta", {})
    if sm_.get("schema_version", 0) > db.get("_meta", {}).get("schema_version", 0):  # 상자 이름 변경/삭제 이전
        for cat, ren in sm_.get("rename", {}).items():
            boxes = db.get(cat, {})
            for old, new in ren.items():
                if old in boxes and new not in boxes:
                    db[cat] = boxes = {(new if k == old else k): v for k, v in boxes.items()}
        for cat, names in sm_.get("remove", {}).items():
            for n in names:
                db.get(cat, {}).pop(n, None)
        for cat, boxes_set in sm_.get("set", {}).items():          # 값 강제 지정 (예: 원가 정정)
            for bn, fields in boxes_set.items():
                if bn in db.get(cat, {}):
                    db[cat][bn].update(fields)
        db.setdefault("_meta", {})["schema_version"] = sm_["schema_version"]
        changed = True
    new_ver = seed.get("_meta", {}).get("alt_version", 0)
    replace = new_ver > db.get("_meta", {}).get("alt_version", 0)
    for cat, boxes in seed.items():
        if cat.startswith("_"):
            continue
        db.setdefault(cat, {})
        for bname, bdata in boxes.items():
            if bname not in db[cat]:
                db[cat][bname] = bdata
                changed = True
                continue
            local = db[cat][bname].get("materials", [])
            for i, sm in enumerate(bdata.get("materials", [])):
                if replace and i < len(local) and local[i].get("id", 0) == 0 and sm.get("id", 0) > 0:
                    local[i]["id"], local[i]["name"] = sm["id"], sm["name"]   # 비어 있던 재료 ID/이름 채우기
                    changed = True
                salt = sm.get("alt")
                if replace and not salt and i < len(local) and local[i].get("name") == sm.get("name") and "alt" in local[i]:
                    del local[i]["alt"]          # seed에서 가공 경로를 없앤 재료(작물·버섯)
                    changed = True
                if not salt or i >= len(local) or local[i].get("name") != sm.get("name"):
                    continue
                if "alt" not in local[i]:
                    local[i]["alt"] = json.loads(json.dumps(salt))
                    changed = True
                    continue
                if replace:
                    old = {(a["tier"], a["name"]): a.get("id", 0) for a in local[i]["alt"]}
                    new = json.loads(json.dumps(salt))
                    for a in new:
                        if a.get("id", 0) == 0:
                            a["id"] = old.get((a["tier"], a["name"]), 0)
                    if new != local[i]["alt"]:
                        local[i]["alt"] = new
                        changed = True
                    continue
                for la in local[i]["alt"]:
                    sa = next((x for x in salt if (x["tier"], x["name"]) == (la["tier"], la["name"])), None)
                    if sa and la.get("id", 0) == 0 and sa.get("id", 0) > 0:
                        la["id"] = sa["id"]
                        changed = True
    if replace:
        db.setdefault("_meta", {})["alt_version"] = new_ver
        changed = True
    return changed


def diff_box(seed_box, edited):
    """seed 상자 대비 수정 내역(웹앱 core.js diffBox와 동일 형식). 없으면 None."""
    d = {}
    for k in ("box_id", "basePrice", "bsp"):
        if edited.get(k) != seed_box.get(k):
            d[k] = edited.get(k)
    mats = {}
    for i, m in enumerate(edited.get("materials", [])):
        if i >= len(seed_box.get("materials", [])):
            continue
        sm, md = seed_box["materials"][i], {}
        for k in ("name", "id", "amount"):
            if m.get(k) != sm.get(k):
                md[k] = m.get(k)
        alt = {}
        for a in m.get("alt") or []:
            sa = next((x for x in sm.get("alt") or [] if x["tier"] == a["tier"] and x["name"] == a["name"]), None)
            if not sa:
                continue
            ad = {}
            if (a.get("id") or 0) != (sa.get("id") or 0):
                ad["id"] = a.get("id") or 0
            if a.get("qty") != sa.get("qty"):
                ad["qty"] = a.get("qty")
            if ad:
                alt[f"{a['tier']}|{a['name']}"] = ad
        if alt:
            md["alt"] = alt
        if md:
            mats[str(i)] = md
    if mats:
        d["mats"] = mats
    return d or None


def apply_diff(seed_box, diff):
    """seed 상자에 diff를 적용한 새 상자 (diff가 None이면 seed 그대로)."""
    box = json.loads(json.dumps(seed_box))
    for k in ("box_id", "basePrice", "bsp"):
        if diff and k in diff:
            box[k] = diff[k]
    for i, md in ((diff or {}).get("mats") or {}).items():
        i = int(i)
        if i >= len(box["materials"]):
            continue
        m = box["materials"][i]
        for k in ("name", "id", "amount"):
            if k in md:
                m[k] = md[k]
        for ak, ad in (md.get("alt") or {}).items():
            tier, _, nm = ak.partition("|")
            a = next((x for x in m.get("alt") or [] if x["tier"] == tier and x["name"] == nm), None)
            if not a:
                continue
            if "id" in ad:
                a["id"] = ad["id"]
            if "qty" in ad:
                if ad["qty"] is None:
                    a.pop("qty", None)
                else:
                    a["qty"] = ad["qty"]
    return box


def save_db(path, db):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(db, ensure_ascii=False, indent=4), encoding="utf-8")
    os.replace(tmp, path)


def load_db(active, seed, legacy=None):
    """active가 없으면 (기존 tkinter 앱의 수정본 > seed) 순으로 시작, 이후 seed 병합."""
    active, seed = Path(active), Path(seed)
    seed_db = json.loads(seed.read_text(encoding="utf-8")) if seed.exists() else {}
    if active.exists():
        db = json.loads(active.read_text(encoding="utf-8"))
    elif legacy and Path(legacy).exists():
        db = json.loads(Path(legacy).read_text(encoding="utf-8"))
        merge_seed(db, seed_db)
        save_db(active, db)
        return db
    else:
        db = {}
    changed = merge_seed(db, seed_db)
    for cat in CATEGORIES:
        db.setdefault(cat, {})
    if changed or not active.exists():
        save_db(active, db)
    return db


# ---------------------------------------------------------------- 계산
def revenue_of(box, level_no, dist):
    return math.floor(box.get("basePrice", 0) * (1 + dist / 100) * (1 + level_no / 200 + 0.05))


def box_ids(box):
    ids = {BSP_ID}
    for m in box.get("materials", []):
        ids.add(m.get("id", 0))
        for a in m.get("alt", []):
            ids.add(a.get("id", 0))
    ids.discard(0)
    return ids


def evaluate_box(box, prices, revenue, final_label="최종품"):
    """prices: {item_id: price}. 반환: 경로 리스트(최종품 구매 / 고급 가공 / 일반 가공)"""
    bsp_p = prices.get(BSP_ID, 0)
    bsp_amt = box.get("bsp", 1)
    mats = box.get("materials", [])
    plans = [(f"{final_label} 구매", None)]
    for label, tier in (("고급 가공", "고급"), ("일반 가공", "일반")):
        if any(a.get("tier") == tier for m in mats for a in m.get("alt", [])):
            plans.append((label, tier))
    routes = []
    for label, tier in plans:
        rows, total, ok = [], 0, True
        for m in mats:
            if tier is None:
                name, iid, qty = m["name"], m.get("id", 0), m["amount"]
            else:
                alts = [a for a in m.get("alt", []) if a.get("tier") == tier]
                if not alts:  # 이 단계 하위재료가 없는 재료(예: 비취)는 그대로 구매
                    iid = m.get("id", 0)
                    price = prices.get(iid, 0) if iid > 0 else 0
                    if price <= 0:
                        ok = False
                    rows.append({"id": iid, "name": f"{m['name']} (직접 구매)", "price": price, "qty": m["amount"], "sub": price * m["amount"]})
                    total += price * m["amount"]
                    continue
                for alt in alts:  # 합금 주괴처럼 재료가 여러 종이면 alt가 여러 개 (qty = 최종품 1개당 필요 수량)
                    iid, qty = alt.get("id", 0), m["amount"] * alt.get("qty", RATIO[tier])
                    price = prices.get(iid, 0) if iid > 0 else 0
                    if price <= 0:
                        ok = False
                    rows.append({"id": iid, "name": f"{alt['name']} ({tier})", "price": price, "qty": qty, "sub": price * qty})
                    total += price * qty
                continue
            price = prices.get(iid, 0) if iid > 0 else 0
            if price <= 0:
                ok = False
            rows.append({"id": iid, "name": name, "price": price, "qty": qty, "sub": price * qty})
            total += price * qty
        if bsp_p <= 0:
            ok = False
        rows.append({"id": BSP_ID, "name": "블랙스톤 가루", "price": bsp_p, "qty": bsp_amt, "sub": bsp_p * bsp_amt})
        total += bsp_p * bsp_amt
        profit = revenue - total
        routes.append({"label": label, "tier": tier, "rows": rows, "cost": total, "ok": ok,
                       "profit": profit, "rate": round(profit / total * 100, 1) if total > 0 else None})
    return routes


def apply_stock(routes, stocks, count=1):
    """거래소 재고(currentStock)로 각 재료가 상자 count개 분량이 되는지 표시. 재고를 모르면(None) 부족으로 보지 않는다."""
    for r in routes:
        short = []
        for row in r["rows"]:
            st = (stocks or {}).get(row["id"])
            row["stock"], row["need"] = st, row["qty"] * count
            row["short"] = bool(st is not None and row["id"] > 0 and row["id"] != BSP_ID and st < row["need"])   # 블랙스톤 가루는 거래소 재고가 0 으로 내려와도(직접 만들 수 있는 재료) 부족 판정에서 제외
            if row["short"]:
                short.append(row["name"])
        r["short"] = short
        # 이 경로의 병목 재료(재고÷필요수량이 가장 작은 재료)의 거래소 재고 '개수' — 일반/고급/최상급 별로 보여주기 위함
        known = [row for row in r["rows"] if row["id"] != BSP_ID and row["id"] > 0 and row["qty"] > 0 and row["stock"] is not None]
        low = min(known, key=lambda x: x["stock"] / x["qty"]) if known else None
        r["limit_stock"] = low["stock"] if low else None
    return routes


def best_index(routes):
    ok = [i for i, r in enumerate(routes) if r["ok"]]
    return max(ok, key=lambda i: routes[i]["profit"]) if ok else 0


# ---------------------------------------------------------------- 시세
class PriceProvider:
    """arsha.io(비공식 거래소 중계 API)의 basePrice를 조회. 60초 캐시 + 병렬 조회."""

    def __init__(self, ttl=CACHE_TTL):
        self.ttl = ttl
        self.cache = {}
        self.stock = {}
        self._scraper = None

    def scraper(self):
        if self._scraper is None:
            import cloudscraper
            self._scraper = cloudscraper.create_scraper(
                browser={"browser": "chrome", "platform": "windows", "mobile": False})
        return self._scraper

    @staticmethod
    def _parse(data):
        if isinstance(data, list) and data:
            data = data[0]
        return int(data.get("basePrice", 0)) if isinstance(data, dict) else 0

    @staticmethod
    def _parse_stock(data):
        if isinstance(data, list) and data:
            data = data[0]
        if isinstance(data, dict):
            v = data.get("currentStock", data.get("count"))
            return int(v) if isinstance(v, (int, float)) else None
        return None

    def _fetch(self, item_id):
        urls = [f"https://api.arsha.io/v2/kr/item?id={item_id}", f"https://api.arsha.io/v1/kr/item?id={item_id}"]
        err = ""
        try:
            sc = self.scraper()
            for u in urls:
                try:
                    r = sc.get(u, timeout=5)
                    if r.status_code == 200:
                        j = r.json()
                        p = self._parse(j)
                        if p > 0:
                            return p, self._parse_stock(j)
                except Exception as e:
                    err = str(e)[:30]
        except Exception as e:
            err = str(e)[:30]
        hdr = {"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Referer": "https://api.arsha.io/"}
        for u in urls:
            try:
                with urllib.request.urlopen(urllib.request.Request(u, headers=hdr), timeout=4) as res:
                    raw = res.read().decode("utf-8")
                    if raw.strip():
                        j = json.loads(raw)
                        p = self._parse(j)
                        if p > 0:
                            return p, self._parse_stock(j)
            except Exception as e:
                err = str(e)[:30]
        return 0, None

    def get(self, item_id, force=False):
        if item_id <= 0:
            return 0
        now = time.time()
        c = self.cache.get(item_id)
        if c and not force and now - c[0] < self.ttl:
            return c[1]
        price, stock = self._fetch(item_id)
        if price > 0:
            self.cache[item_id] = (now, price)
            self.stock[item_id] = stock
        return price

    def stocks(self, ids):
        return {i: self.stock.get(i) for i in ids}

    def get_many(self, ids, force=False):
        ids = [i for i in ids if i > 0]
        with ThreadPoolExecutor(max_workers=6) as ex:
            return dict(zip(ids, ex.map(lambda i: self.get(i, force), ids)))


class MockProvider:
    """테스트/오프라인용: ID로부터 결정되는 가짜 시세. fail에 든 ID는 가격 0(조회 실패 재현)."""

    def __init__(self, table=None, fail=(), stock=None):
        self.table = table or {}
        self.stock = stock or {}
        self.fail = set(fail)
        self.calls = 0

    def get_many(self, ids, force=False):
        self.calls += 1
        return {i: 0 if i in self.fail else self.table.get(i, 1000 + (i % 97) * 10) for i in ids if i > 0}

    def stocks(self, ids):
        return {i: self.stock.get(i, 10**9) for i in ids}


def fetch_codex_price(box_id):
    """bdocodex 툴팁에서 NPC 매입가 조회 (실패 시 0)"""
    if box_id <= 0:
        return 0
    try:
        import cloudscraper
        sc = cloudscraper.create_scraper(browser={"browser": "chrome", "platform": "windows", "mobile": False})
        r = sc.get(f"https://bdocodex.com/tip.php?id=item--{box_id}&l=kr", timeout=5)
        if r.status_code == 200:
            m = re.search(r"NPC 매입가:\s*([\d,]+)", r.text)
            if m:
                return int(m.group(1).replace(",", ""))
    except Exception:
        pass
    return 0
