"""Record site/hero.html into docs/hero.gif (headless Chrome/Edge at 2x, no network, no API calls).

Run: python site/build.py && python site/hero_gif.py
Each frame is hero.html?t=<seconds> (the page renders that exact moment), so frames are deterministic.
16 s timeline at 10 fps, 2 s hold on the last frame, looping, 1200 px wide.
"""
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "site"))
from screenshots import browser  # noqa: E402

OUT = ROOT / "docs" / "hero.gif"
FPS, LOOP_S, HOLD_MS, WIDTH = 10, 16.0, 2000, 1200


def frame(t: float, tmp: Path) -> Path:
    out = tmp / f"f{int(round(t * 1000)):05d}.png"
    profile = tmp / f"profile_{int(round(t * 1000))}"
    url = (ROOT / "site" / "hero.html").as_uri() + f"?t={t:.2f}"
    subprocess.run([browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                    "--window-size=1280,640", "--virtual-time-budget=800", f"--user-data-dir={profile}",
                    f"--screenshot={out}", url], check=True, capture_output=True)
    return out


ACCENTS = ["#ffb547", "#1f9d55", "#5aa9ff", "#ffffff"]  # warm flag, green badge, blue accent, white text
BACKGROUNDS = ["#0f2a5c", "#173a78", "#1f9d55"]  # navy, mid blue, badge green (text sits on these)


def shared_palette(sample: Image.Image) -> Image.Image:
    """Median-cut palette for the gradient, plus reserved slots for each accent and its blends into the
    backgrounds, so small accents (the warm flag, the green badge) keep their real colour."""
    def rgb(h):
        return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
    reserved = []
    for a in map(rgb, ACCENTS):
        for b in map(rgb, BACKGROUNDS):
            for w in (1.0, 0.75, 0.5, 0.25):
                c = tuple(round(w * x + (1 - w) * y) for x, y in zip(a, b))
                if c not in reserved:
                    reserved.append(c)
    base = sample.quantize(colors=256 - len(reserved), method=Image.Quantize.MEDIANCUT)
    colors = base.getpalette()[: 3 * (256 - len(reserved))] + [v for c in reserved for v in c]
    pal = Image.new("P", (1, 1))
    pal.putpalette(colors)
    return pal


def main() -> None:
    times = [round(i / FPS, 2) for i in range(int(LOOP_S * FPS) + 1)]
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        with ThreadPoolExecutor(max_workers=6) as pool:
            paths = list(pool.map(lambda t: frame(t, tmp), times))
        imgs = [Image.open(p).convert("RGB").resize((WIDTH, WIDTH // 2), Image.LANCZOS) for p in paths]
    # merge identical consecutive frames into longer durations
    frames, durations = [imgs[0]], [1000 // FPS]
    for im in imgs[1:]:
        if ImageChops.difference(im, frames[-1]).getbbox() is None:
            durations[-1] += 1000 // FPS
        else:
            frames.append(im)
            durations.append(1000 // FPS)
    durations[-1] += HOLD_MS
    # one shared palette (from the first, middle and last frame) so the gradient does not flicker
    sample = Image.new("RGB", (WIDTH, WIDTH // 2 * 3))
    for i, im in enumerate((frames[0], frames[len(frames) // 2], frames[-1])):
        sample.paste(im, (0, i * WIDTH // 2))
    palette = shared_palette(sample)
    pal = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    OUT.parent.mkdir(exist_ok=True)
    pal[0].save(OUT, save_all=True, append_images=pal[1:], duration=durations, loop=0, optimize=False, disposal=1)
    print(f"wrote {OUT.relative_to(ROOT)}: {len(frames)} frames ({len(times)} captured), "
          f"{sum(durations) / 1000:.1f} s, {WIDTH}x{WIDTH // 2}, {OUT.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
