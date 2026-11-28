"""앱/PWA 아이콘 생성: 무역 바퀴 아이콘(frontend/public/icons/image_10.png)을 확대해 app.ico 와 PWA 아이콘을 만든다."""
from pathlib import Path
from PIL import Image
ROOT = Path(__file__).resolve().parent.parent
src = Image.open(ROOT / "frontend/public/icons/image_10.png").convert("RGBA")
up = lambda n: src.resize((n, n), Image.LANCZOS)
up(256).save(ROOT / "app.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
OUT = ROOT / "frontend/public/pwa"


def tile(n, pad):
    im = Image.new("RGBA", (n, n), (24, 22, 19, 255)); k = int(n * (1 - 2 * pad))
    im.alpha_composite(up(k), ((n - k) // 2, (n - k) // 2)); return im


tile(512, .08).save(OUT / "icon-512.png"); tile(192, .08).save(OUT / "icon-192.png")
tile(512, .2).save(OUT / "maskable-512.png"); tile(180, .08).save(OUT / "apple-touch-icon.png"); tile(64, .04).save(OUT / "favicon.png")
