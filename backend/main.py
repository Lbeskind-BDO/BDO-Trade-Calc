import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import json

from . import core, cloudsync, updater, version, license as lic_mod

FROZEN = getattr(sys, "frozen", False)
ROOT = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parent.parent   # PyInstaller: 리소스는 _MEIPASS 아래


def default_data_dir():
    """설치형(PyInstaller)은 쓰기 가능한 %LOCALAPPDATA% 아래, 개발 실행은 프로젝트 data/."""
    if FROZEN:
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "BDO_Trade_Calc_Web"
    return ROOT / "data"


class Sel(BaseModel):
    dept: str
    dest: str
    level_title: str
    level_sub: int
    cat: str
    box: str = ""
    force: bool = False
    count: int = Field(10, ge=1, le=9999)          # 필요한 상자 수 (재고 충분 여부 판단)
    skip_short: bool = True                        # 재고 부족 경로/상자 제외


class MatIn(BaseModel):
    name: str
    id: int
    amount: int
    alt: list[dict] | None = None


class BoxIn(BaseModel):
    cat: str
    name: str
    box_id: int = 0
    basePrice: int
    bsp: int = 1
    materials: list[MatIn]


def create_app(data_dir=None, provider=None, frontend_dist=None, token=None, exit_cb=None, license_required=None, license_post=None):
    data_dir = Path(data_dir or os.environ.get("BDO_DATA_DIR") or default_data_dir())
    data_dir.mkdir(parents=True, exist_ok=True)
    legacy = Path(os.environ.get("LOCALAPPDATA", "~")).expanduser() / "BDO_Trade_Calc" / "bdo_trade_db.json"
    seed = ROOT / "data" / "bdo_trade_db.seed.json"
    db_path = data_dir / "bdo_trade_db.json"
    db = core.load_db(db_path, seed, legacy=legacy)
    if provider is None:
        provider = core.MockProvider() if os.environ.get("BDO_MOCK") == "1" else core.PriceProvider()
    lock = threading.Lock()
    seed_db = json.loads(seed.read_text(encoding="utf-8")) if seed.exists() else {}
    try:
        sync_key = (data_dir / "sync.key").read_text(encoding="utf-8").strip()
    except OSError:
        sync_key = ""
    sync = cloudsync.Sync(db, seed_db, lambda: core.save_db(db_path, db), lock, data_dir / "sync.json",
                          enabled=os.environ.get("BDO_NO_SYNC") != "1", key=sync_key)
    sync.start()
    upd = updater.Updater(data_dir, exit_cb=exit_cb, enabled=(os.environ.get("BDO_NO_UPDATE") != "1" and os.environ.get("BDO_MOCK") != "1"))
    upd.start()
    if license_required is None:                                   # 모의 시세(테스트)에서는 인증 생략. 실제 실행은 항상 초대 코드 인증 필요
        license_required = os.environ.get("BDO_FORCE_LICENSE") == "1" or not isinstance(provider, core.MockProvider)
    lic = lic_mod.License(data_dir, sync_key, required=license_required, **({"post": license_post} if license_post else {}))
    lic.start()
    sel_path = data_dir / "sel.json"
    owner = {"on": False, "fails": 0, "until": 0.0}

    app = FastAPI(title="BDO 가공무역 수익 계산기", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request, call_next):
        """로컬 서버 보호: DNS 리바인딩(Host 검사) / 다른 사이트의 요청(Origin 검사) / 실행마다 새로 만드는 앱 토큰."""
        from fastapi.responses import JSONResponse
        host = request.headers.get("host", "").rsplit(":", 1)[0].strip("[]").lower()
        origin = request.headers.get("origin")
        if host not in ("127.0.0.1", "localhost", "testserver"):
            return JSONResponse({"detail": "forbidden"}, status_code=403)
        if origin and origin.split("://", 1)[-1].rsplit(":", 1)[0].strip("[]").lower() not in ("127.0.0.1", "localhost", "testserver"):
            return JSONResponse({"detail": "forbidden"}, status_code=403)
        if token and request.url.path.startswith("/api/"):
            import secrets as _sec
            if not _sec.compare_digest(request.headers.get("x-bdo-token", ""), token):
                return JSONResponse({"detail": "forbidden"}, status_code=403)
        path = request.url.path
        if path.startswith("/api/") and not path.startswith(("/api/license/", "/api/update")) and not lic.licensed():
            return JSONResponse({"detail": "license"}, status_code=402)
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
        return resp

    def level_no(s: Sel):
        try:
            return core.LEVEL_MAP[f"{s.level_title} {s.level_sub}"]
        except KeyError:
            raise HTTPException(400, "잘못된 무역 레벨")

    def get_box(cat, name):
        box = db.get(cat, {}).get(name)
        if box is None:
            raise HTTPException(404, "상자를 찾을 수 없음")
        return box

    @app.get("/api/meta")
    def meta():
        return {
            "villages": core.VILLAGES, "dests": core.DESTS, "categories": core.CATEGORIES,
            "level_counts": core.LEVEL_COUNTS,
            "distance": {d: {t: core.distance_bonus(d, t) for t in core.DESTS} for d in core.VILLAGES},
            "boxes": {c: core.ordered_boxes(db, c) for c in core.CATEGORIES},
            "saved_sel": read_sel(), "db_version": sync.version,
        }

    def read_sel():
        try:
            return json.loads(sel_path.read_text(encoding="utf-8"))
        except Exception:
            return None

    @app.put("/api/sel")
    def write_sel(s: dict):
        keep = {k: s.get(k) for k in ("dept", "dest", "cat", "box", "lvTitle", "lvSub", "count", "skipShort")}
        try:
            sel_path.write_text(json.dumps(keep, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        return {"ok": True}

    @app.get("/api/license/status")
    def license_status():
        return lic.status()

    @app.post("/api/license/activate")
    def license_activate(b: dict):
        ok, msg = lic.activate(str(b.get("code", ""))[:200])
        return {"ok": ok, "message": msg, **lic.status()}

    @app.get("/api/update")
    def update_state():
        return upd.state()

    @app.post("/api/update/check")
    def update_check():
        upd.check()
        return upd.state()

    @app.post("/api/update/apply")
    def update_apply():
        return {"ok": upd.apply(), **upd.state()}

    @app.get("/api/owner/status")
    def owner_status():
        return {"owner": owner["on"], "version": sync.version, "online": sync.online}

    class Pw(BaseModel):
        pw: str

    @app.post("/api/owner/unlock")
    def owner_unlock(p: Pw):
        now = time.time()
        if now < owner["until"]:
            raise HTTPException(429, f"시도 횟수 초과. {int(owner['until'] - now) + 1}초 후 다시 시도하세요.")
        if cloudsync.check_password(p.pw):
            owner["on"], owner["fails"] = True, 0
            return {"owner": True}
        owner["fails"] += 1
        if owner["fails"] >= 5:
            owner["fails"], owner["until"] = 0, now + 30
        time.sleep(0.6)
        raise HTTPException(403, "비밀번호가 올바르지 않습니다.")

    @app.post("/api/owner/lock")
    def owner_lock():
        owner["on"] = False
        return {"owner": False}

    @app.post("/api/calc")
    def calc(s: Sel):
        box = get_box(s.cat, s.box)
        rev = core.revenue_of(box, level_no(s), core.distance_bonus(s.dept, s.dest))
        ids = core.box_ids(box)
        routes = core.evaluate_box(box, provider.get_many(ids, s.force), rev, core.TIER_LABEL.get(core.crate_tier(s.cat, s.box, box), "최종품"))
        core.apply_stock(routes, provider.stocks(ids), s.count)
        return {"revenue": rev, "base_missing": box.get("basePrice", 0) == 0, "routes": routes,
                "best": core.best_index(routes), "at": time.strftime("%H:%M:%S")}

    def rank_rows(cat, prices, stocks, lvl, dist, count, skip):
        rows = []
        for n in core.ordered_boxes(db, cat):
            b = db[cat][n]
            if b.get("basePrice", 0) <= 0:
                continue
            ct = core.crate_tier(cat, n, b)                         # 가공 없이 같은 등급 재료 10개로 만드는 상자(작물·버섯·원석/원목 상자)
            routes = core.apply_stock(core.evaluate_box(b, prices, core.revenue_of(b, lvl, dist), core.TIER_LABEL.get(ct, "최종품")), stocks, count)
            stk = {"일반": None, "고급": None, "최상급": None}      # 등급별 병목 재료의 거래소 재고(개수)
            tk = lambda t: t or ct or "최상급"
            for r_ in routes:
                stk[tk(r_["tier"])] = {"n": r_.get("limit_stock"), "short": bool(r_["short"])}
            okr = [r for r in routes if r["ok"]]
            avail = [r for r in okr if not r["short"]]
            pool = avail if (skip and avail) else okr
            if pool:
                r = max(pool, key=lambda x: x["profit"])
                rows.append({"box": n, "route": r["label"].split(" ")[0], "cost": r["cost"], "profit": r["profit"],
                             "rate": r["rate"], "ok": True, "short": r["short"], "stk": stk, "rt": tk(r["tier"]), "out": bool(skip and not avail), "cat": cat})
            else:
                rows.append({"box": n, "route": None, "cost": None, "profit": None, "rate": None, "ok": False, "short": [], "stk": stk, "rt": None, "out": False, "cat": cat})
        rows.sort(key=lambda x: (x["ok"] and not x["out"], x["profit"] or 0), reverse=True)
        return rows

    def all_ids(cats):
        ids = set()
        for c in cats:
            for n in core.ordered_boxes(db, c):
                ids |= core.box_ids(db[c][n])
        return ids

    @app.post("/api/rank")
    def rank(s: Sel):
        """전체 순위: 모든 카테고리의 상자를 한 목록으로 순수익 순 정렬."""
        ids = all_ids(core.CATEGORIES)
        prices = provider.get_many(ids, s.force)
        stocks = provider.stocks(ids)
        lvl, dist = level_no(s), core.distance_bonus(s.dept, s.dest)
        rows = [r for c in core.CATEGORIES for r in rank_rows(c, prices, stocks, lvl, dist, s.count, s.skip_short)]
        rows.sort(key=lambda x: (x["ok"] and not x["out"], x["profit"] or 0), reverse=True)
        return {"rows": rows, "at": time.strftime("%H:%M:%S")}

    @app.post("/api/top")
    def top(s: Sel):
        """전 카테고리 시세를 한 번에 불러온 뒤 카테고리별 순수익 상위 10종."""
        lvl, dist = level_no(s), core.distance_bonus(s.dept, s.dest)
        ids = all_ids(core.CATEGORIES)
        prices = provider.get_many(ids, s.force)
        stocks = provider.stocks(ids)
        out = {}
        for c in core.CATEGORIES:
            rows = rank_rows(c, prices, stocks, lvl, dist, s.count, s.skip_short)
            out[c] = {"rows": [r for r in rows if r["ok"] and not r["out"]][:10], "missing": sum(1 for r in rows if not r["ok"]),
                      "out": sum(1 for r in rows if r["out"])}
        return {"cats": out, "at": time.strftime("%H:%M:%S")}

    @app.get("/api/box")
    def read_box(cat: str, name: str):
        return get_box(cat, name)

    @app.put("/api/box")
    def write_box(b: BoxIn):
        if not owner["on"]:
            raise HTTPException(403, "편집 권한이 없습니다.")
        box = get_box(b.cat, b.name)
        with lock:
            box["box_id"], box["basePrice"], box["bsp"] = b.box_id, b.basePrice, b.bsp
            if len(b.materials) != len(box["materials"]):
                raise HTTPException(400, "재료 개수는 변경할 수 없음")
            for m, new in zip(box["materials"], b.materials):
                m["name"], m["id"], m["amount"] = new.name, new.id, new.amount
                if new.alt is not None:
                    m["alt"] = [{"tier": a["tier"], "name": a["name"], "id": int(a.get("id", 0)),
                                 **({"qty": int(a["qty"])} if a.get("qty") else {})} for a in new.alt]
            core.save_db(db_path, db)
        sync.push(f"{b.cat}/{b.name}")
        return box

    @app.get("/api/codex-price")
    def codex_price(box_id: int):
        return {"price": core.fetch_codex_price(box_id)}

    dist_dir = Path(frontend_dist or ROOT / "frontend" / "dist")
    if dist_dir.exists():
        class _NoCacheStatic(StaticFiles):          # 앱 내부 브라우저가 옛 화면을 캐시로 보여주지 않게
            async def get_response(self, path, scope):
                r = await super().get_response(path, scope)
                r.headers["Cache-Control"] = "no-cache"
                return r
        app.mount("/", _NoCacheStatic(directory=dist_dir, html=True), name="web")
    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("BDO_PORT", "8765"))
    if os.environ.get("BDO_NO_BROWSER") != "1":
        threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
