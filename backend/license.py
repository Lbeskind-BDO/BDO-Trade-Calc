"""PC 앱 초대 코드 인증. 처음 실행하면 초대 코드(또는 링크)를 입력해 이 컴퓨터를 등록해야 앱이 열린다.

- 기기 고유값: Windows MachineGuid 를 해시한 값 → 같은 PC 에서 다시 내려받아 설치해도 같은 기기로 인식(초대 기기 수가 늘지 않음)
- 서버(Cloudflare)가 초대 코드/기기/폐기 여부를 검사하고, 앱은 서버가 서명한 기기 토큰만 저장한다.
- 인터넷이 안 될 때는 마지막 확인 후 OFFLINE_GRACE 동안만 허용. 개발자 PC(sync.key)는 키 확인으로 통과.
"""
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from .cloudsync import CLOUD

OFFLINE_GRACE = 7 * 24 * 3600
RECHECK = 6 * 3600


def hw_id() -> str:
    guid = ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            guid = winreg.QueryValueEx(k, "MachineGuid")[0]
    except Exception:
        guid = f"{uuid.getnode():x}-{os.environ.get('COMPUTERNAME', os.environ.get('HOSTNAME', ''))}"
    return hashlib.sha256(("bdo-hw-v1:" + guid).encode()).hexdigest()[:32]


def _post(path, body, key="", timeout=10):
    req = urllib.request.Request(CLOUD + path, data=json.dumps(body).encode(), method="POST", headers={
        "Content-Type": "application/json", "X-Sync-Key": key, "User-Agent": "BDOTradeCalc-Desktop"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


class License:
    def __init__(self, data_dir: Path, sync_key: str = "", required: bool = True, post=_post):
        self.path = Path(data_dir) / "license.json"
        self.key, self.required, self._post = sync_key, required, post
        self.hw = hw_id()
        self.lock = threading.Lock()
        self.d = {}
        try:
            self.d = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            pass
        self.revoked = False

    def _save(self):
        try:
            self.path.write_text(json.dumps(self.d), encoding="utf-8")
        except Exception:
            pass

    def licensed(self) -> bool:
        if not self.required:
            return True
        with self.lock:
            if self.revoked:
                return False
            return bool(self.d.get("last_ok")) and time.time() - self.d["last_ok"] < OFFLINE_GRACE and bool(self.d.get("token") or self.d.get("owner"))

    def status(self):
        with self.lock:
            label = self.d.get("label", "")
        return {"licensed": self.licensed(), "label": label, "owner": bool(self.d.get("owner"))}

    def check(self):
        """서버에 현재 기기 상태 확인. 네트워크 오류면 상태를 바꾸지 않는다(유예 기간 적용)."""
        if not self.required:
            return
        try:
            if len(self.key) >= 32:
                try:
                    self._post("/api/device/check", {"hw": self.hw}, key=self.key)
                    with self.lock:
                        self.d.update(owner=True, last_ok=time.time()); self.revoked = False
                    return self._save()
                except urllib.error.HTTPError:
                    pass                                    # 키가 틀리면 일반 기기 토큰으로 확인
            if not self.d.get("token"):
                return
            self._post("/api/device/check", {"token": self.d["token"], "hw": self.hw})
            with self.lock:
                self.d["last_ok"] = time.time(); self.revoked = False
            self._save()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):                         # 폐기/기기 해제/위조 → 즉시 잠금
                with self.lock:
                    self.revoked = True
        except Exception:
            pass

    def activate(self, code: str):
        """(ok, message)"""
        code = (code or "").strip()
        if not code:
            return False, "초대 코드를 입력해 주세요."
        try:
            r = self._post("/api/device/activate", {"code": code, "hw": self.hw})
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read().decode()).get("error")
            except Exception:
                err = ""
            if e.code == 403 and err == "limit":
                return False, "이 초대 코드는 등록 가능한 기기 수를 모두 사용했습니다. 관리자에게 문의해 주세요."
            if e.code in (400, 403):
                return False, "유효하지 않거나 폐기된 초대 코드입니다."
            return False, f"서버 오류({e.code}) — 잠시 후 다시 시도해 주세요."
        except Exception:
            return False, "서버에 연결할 수 없습니다. 인터넷 연결을 확인해 주세요."
        with self.lock:
            self.d = {"token": r["token"], "label": r.get("label", ""), "last_ok": time.time()}
            self.revoked = False
        self._save()
        return True, "등록되었습니다."

    def loop(self):
        while True:
            self.check()
            time.sleep(RECHECK)

    def start(self):
        if self.required:
            threading.Thread(target=self.loop, daemon=True).start()
