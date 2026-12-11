"""데스크톱 앱 진입점: FastAPI 서버를 내부 스레드로 띄우고 pywebview 창에 표시 (브라우저 사용 안 함)."""
import json
import os
import secrets
import socket
import sys
import threading
import time
from pathlib import Path

import uvicorn
import webview

from backend.main import create_app, default_data_dir

TITLE = "BDO 가공무역 수익 계산기"
MIN_SIZE = (780, 560)          # 이보다 작아지면 글자가 넘치므로 창 최소 크기를 제한
PREFERRED_PORT = 18765          # 고정 포트 = 창 안 localStorage(선택값)가 매번 같은 출처로 유지됨


def pick_port():
    for port in (PREFERRED_PORT, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("사용 가능한 포트가 없습니다")


def load_prefs(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


class Api:
    """프레임리스 제목 표시줄 버튼용 (JS → Python)."""
    def __init__(self):
        self._window = None
        self._maximized = False
        self._geo = {}
        self._on_close = None

    def minimize(self):
        self._window.minimize()

    def toggle_max(self):
        if self._maximized:
            self._window.restore()
        else:
            self._window.maximize()
        self._maximized = not self._maximized
        if self._on_close:
            self._on_close()                                   # 최대화 상태도 바로 저장
        return self._maximized

    def open_url(self, url):
        """문의 버튼: 허용된 텔레그램 주소만 기본 브라우저(→ 텔레그램 앱)로 연다. 앱 창 안에서는 이동하지 않는다."""
        if url != "https://t.me/lunarhaloLIB":
            return False
        import webbrowser
        return bool(webbrowser.open(url))

    def is_maximized(self):
        return self._maximized

    def start_resize(self, edge):
        """프레임리스 창의 가장자리/모서리 드래그 크기 조절 (마우스를 누르고 있는 동안 Win32로 직접 조절)."""
        if self._maximized:
            return
        threading.Thread(target=self._resize_loop, args=(str(edge),), daemon=True).start()

    def _resize_loop(self, edge):
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        hwnd = u.FindWindowW(None, TITLE)
        if not hwnd:
            return
        rc, pt = wintypes.RECT(), wintypes.POINT()
        u.GetWindowRect(hwnd, ctypes.byref(rc))
        u.GetCursorPos(ctypes.byref(pt))
        x0, y0, x1, y1, px, py = rc.left, rc.top, rc.right, rc.bottom, pt.x, pt.y
        try:
            sc = u.GetDpiForWindow(hwnd) / 96
        except Exception:
            sc = 1.0
        minw, minh = int(MIN_SIZE[0] * sc), int(MIN_SIZE[1] * sc)
        while u.GetAsyncKeyState(0x01) & 0x8000:               # 왼쪽 버튼을 누르고 있는 동안
            u.GetCursorPos(ctypes.byref(pt))
            dx, dy = pt.x - px, pt.y - py
            l, t, r, b = x0, y0, x1, y1
            if "l" in edge: l = min(x0 + dx, x1 - minw)
            if "r" in edge: r = max(x1 + dx, x0 + minw)
            if "t" in edge: t = min(y0 + dy, y1 - minh)
            if "b" in edge: b = max(y1 + dy, y0 + minh)
            u.SetWindowPos(hwnd, 0, l, t, r - l, b - t, 0x0014)   # NOZORDER | NOACTIVATE
            time.sleep(0.008)

    def close(self):
        try:
            if self._on_close:
                self._on_close()
        finally:
            threading.Timer(2.5, lambda: os._exit(0)).start()   # destroy 가 막혀도 프로세스는 확실히 종료
            self._window.destroy()


def dpi_scale():
    """현재 창의 화면 배율(1.0 = 100%). pywebview 의 window.width/height 는 실제 픽셀이라 저장 때 논리 크기로 되돌려야 매번 커지지 않음."""
    try:
        import ctypes
        u = ctypes.windll.user32
        return (u.GetDpiForWindow(u.FindWindowW(None, TITLE)) or 96) / 96
    except Exception:
        return 1.0


def on_screen(x, y, w, h):
    """저장된 위치가 현재 모니터 안에 (일부라도) 있는지."""
    try:
        for sc in webview.screens:
            if x + 80 > sc.x and x < sc.x + sc.width - 80 and y + 20 > sc.y and y < sc.y + sc.height - 80:
                return True
        return False
    except Exception:
        return True


def main():
    try:                                   # 작업 표시줄에 앱 고유 아이콘/그룹으로 표시
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("libe.bdotradecalc.1")
    except Exception:
        pass
    data_dir = default_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    prefs_path = data_dir / "window.json"
    prefs = load_prefs(prefs_path)

    port = pick_port()
    token = secrets.token_urlsafe(24)           # 이 실행 한정 앱 토큰: 브라우저의 다른 사이트는 로컬 API를 호출할 수 없음
    server = uvicorn.Server(uvicorn.Config(create_app(data_dir=data_dir, token=token, exit_cb=lambda: os._exit(0)), host="127.0.0.1", port=port, log_config=None))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)

    w, h = int(prefs.get("w", 1200)), int(prefs.get("h", 840))
    x, y = prefs.get("x"), prefs.get("y")
    if x is None or y is None or not on_screen(int(x), int(y), w, h):
        x = y = None                       # 모니터가 바뀌었으면 기본 위치(가운데)
    api = Api()
    api._geo = {"w": w, "h": h, "x": x, "y": y, **{k: prefs[k] for k in ("px", "py", "pw", "ph") if k in prefs}}
    window = webview.create_window(TITLE, f"http://127.0.0.1:{port}/?shell=1&t={token}", width=w, height=h, x=x, y=y,
                                   min_size=MIN_SIZE, background_color="#1e1c1a", frameless=True, easy_drag=False,
                                   js_api=api, hidden=True)
    api._window = window

    _timer = [None]

    def schedule_save():                   # 이동/크기 조절이 멈추면 0.6초 뒤 바로 저장 → 업데이트·강제 종료로 꺼져도 마지막 위치 유지
        if _timer[0]:
            _timer[0].cancel()
        _timer[0] = threading.Timer(0.6, lambda: save_prefs())
        _timer[0].daemon = True
        _timer[0].start()

    def remember(*_):
        if not api._maximized:
            try:
                sc = dpi_scale()
                api._geo = {**api._geo, "w": round(window.width / sc), "h": round(window.height / sc), "x": window.x, "y": window.y}
            except Exception:
                pass
            schedule_save()

    def save_prefs(*_):                    # 종료 중에는 창 속성을 읽지 않음(UI 스레드 교착 방지) — 이동/크기 이벤트로 갱신된 값만 저장
        try:
            prefs_path.write_text(json.dumps({**api._geo, "maximized": api._maximized}), encoding="utf-8")
        except Exception:
            pass

    def win_rect():                        # 실제 창의 화면 좌표(물리 픽셀). 이벤트에 의존하지 않고 Win32 로 직접 읽는다
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        hwnd = u.FindWindowW(None, TITLE)
        if not hwnd or u.IsIconic(hwnd) or u.IsZoomed(hwnd):
            return None
        rc = wintypes.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(rc))
        return hwnd, rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top

    def restore_pos():                     # 저장된 위치가 지금 연결된 모니터 안일 때만 복원 (모니터 구성이 바뀌면 기본 위치)
        import ctypes
        from ctypes import wintypes
        try:
            px, py, pw, ph = (int(prefs[k]) for k in ("px", "py", "pw", "ph"))
            u = ctypes.windll.user32
            hwnd = u.FindWindowW(None, TITLE)
            pt = wintypes.POINT(px + pw // 2, py + 20)
            if hwnd and u.MonitorFromPoint(pt, 0):          # 0 = 어느 모니터에도 없으면 NULL
                u.SetWindowPos(hwnd, 0, px, py, pw, ph, 0x0014)   # NOZORDER | NOACTIVATE
        except Exception:
            pass

    def poll_save():                       # 0.5초마다 창 위치/크기를 읽어 바뀌었으면 즉시 저장
        last = None
        while True:
            time.sleep(0.5)
            try:
                r = win_rect()
                if r and not api._maximized and r[1:] != last:
                    last = r[1:]
                    sc = dpi_scale()
                    api._geo = {"w": round(r[3] / sc), "h": round(r[4] / sc), "x": api._geo.get("x"), "y": api._geo.get("y"),
                                "px": r[1], "py": r[2], "pw": r[3], "ph": r[4]}
                    save_prefs()
            except Exception:
                pass

    def on_start():
        restore_pos()
        window.show()
        time.sleep(0.4)
        restore_pos()                      # 모니터 DPI 가 다르면 첫 이동 때 크기가 재조정되므로 한 번 더 적용
        if prefs.get("maximized"):
            api._maximized = True
            window.maximize()
        threading.Thread(target=poll_save, daemon=True).start()

    api._on_close = save_prefs
    window.events.resized += remember
    window.events.moved += remember
    window.events.closing += save_prefs
    webview.start(on_start, storage_path=str(data_dir / "webview"), private_mode=False)
    server.should_exit = True
    os._exit(0)


if __name__ == "__main__":
    main()
