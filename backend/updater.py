"""데스크톱 자동 업데이트: GitHub Releases 의 최신 설치 파일을 확인 → (사용자 승인 시) 받아서 SHA-256 검증 후 조용히 설치.

안전 장치: HTTPS 만, 지정한 저장소의 releases/download 주소만, 크기 제한, SHA-256(GitHub 가 제공하는 digest 또는 .sha256 자산) 일치 필수.
"""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from .version import UPDATE_ASSET, UPDATE_REPO, VERSION

MAX_BYTES = 400 * 1024 * 1024
API = f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest"
DL_PREFIX = f"https://github.com/{UPDATE_REPO}/releases/download/"


def parse_ver(v):
    nums = re.findall(r"\d+", str(v).split("-")[0])
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - len(nums[:3]))


def _get(url, timeout=10, limit=2_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": "BDOTradeCalc-updater", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit)


class Updater:
    def __init__(self, work_dir: Path, exit_cb=None, enabled=True):
        self.work_dir = Path(work_dir)
        self.exit_cb = exit_cb
        self.enabled = enabled
        self.lock = threading.Lock()
        self.s = {"current": VERSION, "latest": None, "available": False, "notes": "", "status": "idle", "progress": 0, "error": None, "checked": None}
        self._asset = None

    def state(self):
        with self.lock:
            return dict(self.s)

    def check(self):
        try:
            rel = json.loads(_get(API))
            tag = str(rel.get("tag_name", ""))
            asset = next((a for a in rel.get("assets", []) if a.get("name") == UPDATE_ASSET), None)
            newer = parse_ver(tag) > parse_ver(VERSION)
            info = None
            if asset and newer:
                url = asset.get("browser_download_url", "")
                if not url.startswith(DL_PREFIX):
                    raise ValueError("허용되지 않은 다운로드 주소")
                digest = str(asset.get("digest") or "")
                sha = digest.split(":", 1)[1] if digest.startswith("sha256:") else None
                if not sha:
                    side = next((a for a in rel.get("assets", []) if a.get("name") == UPDATE_ASSET + ".sha256"), None)
                    if side and str(side.get("browser_download_url", "")).startswith(DL_PREFIX):
                        m = re.search(r"\b[0-9a-fA-F]{64}\b", _get(side["browser_download_url"], limit=4096).decode("ascii", "ignore"))
                        sha = m.group(0) if m else None
                info = {"url": url, "sha": (sha or "").lower(), "size": int(asset.get("size") or 0)}
            with self.lock:
                self._asset = info
                self.s.update(latest=tag.lstrip("vV") or None, available=bool(info and info["sha"]), notes=str(rel.get("body") or "")[:600],
                              checked=time.strftime("%H:%M:%S"), error=None if (info and info["sha"]) or not newer else "검증값(SHA-256)이 없어 자동 설치를 막았습니다")
        except Exception as e:  # 네트워크 오류 등은 조용히 — 다음 주기에 재시도
            with self.lock:
                self.s.update(checked=time.strftime("%H:%M:%S"))
            return str(e)

    def apply(self):
        with self.lock:
            a, st = self._asset, self.s["status"]
            if not (self.s["available"] and a) or st in ("downloading", "installing"):
                return False
            self.s.update(status="downloading", progress=0, error=None)
        threading.Thread(target=self._run, args=(a,), daemon=True).start()
        return True

    def _fail(self, msg):
        with self.lock:
            self.s.update(status="error", error=msg)

    def _run(self, a):
        try:
            d = Path(tempfile.mkdtemp(prefix="bdo_upd_", dir=str(self.work_dir)))
            dest = d / UPDATE_ASSET
            h = hashlib.sha256()
            req = urllib.request.Request(a["url"], headers={"User-Agent": "BDOTradeCalc-updater"})
            with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:
                if not r.geturl().startswith("https://"):
                    return self._fail("안전하지 않은 다운로드 경로")
                total = int(r.headers.get("Content-Length") or a["size"] or 0)
                got = 0
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    got += len(chunk)
                    if got > MAX_BYTES:
                        return self._fail("파일이 너무 큽니다")
                    h.update(chunk)
                    f.write(chunk)
                    with self.lock:
                        self.s["progress"] = int(got * 100 / total) if total else 0
            if h.hexdigest().lower() != a["sha"]:
                dest.unlink(missing_ok=True)
                return self._fail("다운로드 검증 실패(SHA-256 불일치) — 설치하지 않았습니다")
            with self.lock:
                self.s.update(status="installing", progress=100)
            flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0       # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
            subprocess.Popen([str(dest), "/SILENT", "/NORESTART", "/SUPPRESSMSGBOXES"], close_fds=True, creationflags=flags)
            if self.exit_cb:
                threading.Timer(1.0, self.exit_cb).start()
        except Exception as e:
            self._fail(f"업데이트 실패: {e}")

    def loop(self):
        time.sleep(15)
        while True:
            self.check()
            time.sleep(6 * 3600)

    def start(self):
        if self.enabled:
            threading.Thread(target=self.loop, daemon=True).start()
