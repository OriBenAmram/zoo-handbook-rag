"""Screenshots of the page sections into docs/img/ (headless Chrome or Edge, no network).

Run: python site/screenshots.py      (after python site/build.py); the hero GIF is site/hero_gif.py
"""
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "img"
SHOTS = {"pipeline": "", "demo": "#demo=bears", "kpis": "", "trend": "", "chunking": "", "grounding": "",
         "sweep": "", "rules": ""}
BROWSERS = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "google-chrome", "chromium", "msedge"]


def browser() -> str:
    for b in BROWSERS:
        if Path(b).exists() or shutil.which(b):
            return b
    raise SystemExit("no Chrome/Edge found for headless screenshots")


def shoot(url: str, out: Path, width: int = 1200, height: int = 3200) -> None:
    subprocess.run([browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={width},{height}",
                    "--virtual-time-budget=3000", f"--screenshot={out}", url], check=True, capture_output=True)


def trim(path: Path, pad: int = 16) -> None:
    """Crop the page background away (keeps a small margin)."""
    im = Image.open(path).convert("RGB")
    bg = Image.new("RGB", im.size, im.getpixel((2, 2)))
    box = ImageChops.difference(im, bg).getbbox()
    if box:
        l, t, r, b = box
        im.crop((max(0, l - pad), max(0, t - pad), min(im.width, r + pad), min(im.height, b + pad))).save(path)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    page = (ROOT / "site" / "index.html").as_uri()
    for name, frag in SHOTS.items():
        out = OUT / f"{name}.png"
        shoot(f"{page}?only={name}{frag}", out)
        trim(out)
        print(f"wrote {out.relative_to(ROOT)} {Image.open(out).size}")




if __name__ == "__main__":
    main()
