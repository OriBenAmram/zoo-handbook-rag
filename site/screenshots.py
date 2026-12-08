"""Screenshots of the page sections into docs/img/ (headless Chrome or Edge, no network).

Run: python site/screenshots.py          section PNGs (after python site/build.py)
     python site/screenshots.py --hero   docs/img/hero.gif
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



def hero(width: int = 860) -> Path:
    """docs/img/hero.gif: the demo section cycling through the three recorded questions."""
    frames = []
    for key in ("hippos", "koalas", "bears"):
        p = OUT / f"_hero_{key}.png"
        shoot(f"{(ROOT / 'site' / 'index.html').as_uri()}?only=demo#demo={key}", p)
        trim(p)
        im = Image.open(p).convert("RGB")
        frames.append(im.resize((width, round(im.height * width / im.width)), Image.LANCZOS))
        p.unlink()
    h = max(f.height for f in frames)
    canvas = [Image.new("RGB", (width, h), frames[0].getpixel((2, 2))) for _ in frames]
    for c, f in zip(canvas, frames):
        c.paste(f, (0, 0))
    pal = [c.quantize(colors=128, method=Image.Quantize.MEDIANCUT) for c in canvas]
    out = OUT / "hero.gif"
    pal[0].save(out, save_all=True, append_images=pal[1:], duration=3500, loop=0, optimize=True)
    return out


if __name__ == "__main__":
    import sys
    if "--hero" in sys.argv:
        print(f"wrote {hero().relative_to(ROOT)}")
    else:
        main()
