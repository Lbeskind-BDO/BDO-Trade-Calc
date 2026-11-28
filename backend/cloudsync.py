"""PC 앱 ↔ Cloudflare(웹앱) 상자 수정값 양방향 동기화 (소유자 해시 인증)."""
import hashlib
import json
import os
import threading
import time
import urllib.request

from . import core

CLOUD = "https://bdo-trade.libebank.workers.dev"
# 흑정령의 도서관과 동일한 관리자 비밀번호(화면 잠금 해제용, 로컬 검증)의 SHA-256('bdo-lib-v1:' + 비밀번호). 비밀번호 자체는 코드에 없음.
ADMIN_HASH = "04baa753e3bf9143d2dd1986587dd8266f58d6980a759368bcfa00fb682c56cb"
INTERVAL = 12


def check_password(pw):
    want = os.environ.get("BDO_TEST_ADMIN_HASH") or ADMIN_HASH       # 환경변수는 자동 테스트 전용
    return hashlib.sha256(("bdo-lib-v1:" + str(pw)).encode("utf-8")).hexdigest() == want


def _call(method, path, body=None, timeout=10, key=""):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(CLOUD + path, data=data, method=method, headers={
        "X-Sync-Key": key, "Content-Type": "application/json", "User-Agent": "BDOTradeCalc-Desktop"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


class Sync:
    def __init__(self, db, seed_db, save, lock, state_path, enabled=True, key=""):
        self.db, self.seed, self.save, self.lock, self.key = db, seed_db, save, lock, key
        enabled = enabled and len(key) >= 32          # 동기화 키(sync.key)가 없으면 연동하지 않음
        self.state_path, self.enabled = state_path, enabled
        self.dirty = set()
        self.rev = 0
        self.online = None
        self.version = 0          # 로컬 DB가 원격 변경으로 바뀔 때마다 증가 (프론트가 새로고침 판단)
        try:
            st = json.loads(state_path.read_text(encoding="utf-8"))
            self.rev, self.initial_done = st.get("rev", 0), st.get("initial_done", False)
        except Exception:
            self.initial_done = False

    def _persist(self):
        try:
            self.state_path.write_text(json.dumps({"rev": self.rev, "initial_done": self.initial_done}), encoding="utf-8")
        except Exception:
            pass

    def _seed_box(self, key):
        cat, _, name = key.partition("/")
        return self.seed.get(cat, {}).get(name)

    def push(self, key):
        sb = self._seed_box(key)
        cat, _, name = key.partition("/")
        box = self.db.get(cat, {}).get(name)
        if sb is None or box is None:
            return True
        try:
            _call("PUT", "/api/owner/box", {"key": key, "diff": core.diff_box(sb, box)}, key=self.key)
            self.dirty.discard(key)
            self.online = True
            return True
        except Exception:
            self.dirty.add(key)
            self.online = False
            return False

    def pull(self):
        res = _call("GET", "/api/owner/boxes", key=self.key)
        changed = False
        with self.lock:
            for key, diff in res.get("boxes", {}).items():
                if key in self.dirty:
                    continue
                sb = self._seed_box(key)
                cat, _, name = key.partition("/")
                if sb is None or name not in self.db.get(cat, {}):
                    continue
                try:
                    want = core.apply_diff(sb, diff)
                except Exception:
                    continue                                    # 형식이 이상한 원격 값은 무시
                cur = self.db[cat][name]
                # 사용자 수정 가능한 필드만 비교/반영 (alt 목록 구성은 seed 기준 유지)
                if core.diff_box(sb, cur) != diff:
                    self.db[cat][name] = want
                    changed = True
            if changed:
                self.save()
                self.version += 1
        self.rev = res.get("rev", self.rev)
        self.online = True
        self._persist()

    def initial_push(self):
        """첫 연동 때 이 PC에 있는 수정값을 서버에 한 번 올린다 (서버가 비어 있을 때만)."""
        res = _call("GET", "/api/owner/boxes", key=self.key)
        if not res.get("boxes"):
            for cat, boxes in self.db.items():
                if cat.startswith("_"):
                    continue
                for name, box in boxes.items():
                    sb = self.seed.get(cat, {}).get(name)
                    if sb and core.diff_box(sb, box):
                        self.push(f"{cat}/{name}")
        self.initial_done = True
        self._persist()

    def loop(self):
        while True:
            try:
                if not self.initial_done:
                    self.initial_push()
                for k in list(self.dirty):
                    self.push(k)
                self.pull()
            except Exception:
                self.online = False
            time.sleep(INTERVAL)

    def start(self):
        if self.enabled:
            threading.Thread(target=self.loop, daemon=True).start()
