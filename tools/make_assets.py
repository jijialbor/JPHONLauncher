r"""Regenerate JPHON Launcher brand assets from the JPHON source artwork.

Run once from the project root (only needed when the artwork changes):
    python tools/make_assets.py "F:\- MAIN FILES\Pictures\- JPHON"

Outputs:
    assets/icons/jphon_launcher.ico / .icns / _256.png / _512.png / _1024.png
    assets/logos/jphon_launcher_logo.png      (wordmark for dark backgrounds)
    catalog/icons/<app>.png                    (256 x 256 application icons)
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SW = "JPHON SOFTWARE"

# (output name, relative source path, optional crop box)
APP_ICONS = [
    ("flow-presenter.png", f"{SW}/JPHON Flow Presenter/4x/FLOW PRESENTER ICON DARK.png", None),
    ("dimension.png", f"{SW}/JPHON Dimension/4x/LOGO DS@4x.png", None),
    ("trigger.png", f"{SW}/JPHON Trigger Controller/4x/TC LOGO@4x.png", None),
    ("mediaswift.png", f"{SW}/JPHON MediaSwift/4x/MEDIASWIFT LOGO@4x.png", None),
    ("multiangle-studio.png", f"{SW}/JPHON MultiAngle Studio/assets/branding/icon_256.png", None),
    ("harmonia.png", f"{SW}/JPHON Harmonia/4x/New Logo Harmonia.png", None),
    ("waveiq.png", f"{SW}/JPHON WaveIQ/Concept 3 · IQ Orbit@2x.png", (585, 290, 1245, 950)),
]
J_LOGO = "JPHON/New Logo JPHON/Logo C 1-01.png"

BG_TOP = (30, 24, 44)
BG_BOTTOM = (13, 14, 18)
ACCENT = (212, 143, 255)


def _rounded_mask(size: int, radius: int) -> Image.Image:
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return m


def _gradient(size: int) -> Image.Image:
    g = Image.new("RGB", (size, size))
    d = ImageDraw.Draw(g)
    for y in range(size):
        t = y / (size - 1)
        d.line([(0, y), (size, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)))
    return g


def app_icon(src: Path, crop, out: Path, size: int = 256) -> None:
    im = Image.open(src).convert("RGBA")
    if crop:
        im = im.crop(crop)
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    # square canvas, transparent padding
    side = max(im.size)
    if crop:  # breathing room around marks cut out of a concept sheet
        side = int(side * 1.3)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(im, ((side - im.width) // 2, (side - im.height) // 2), im)
    if crop:  # concept-sheet crops get a dark rounded tile behind them
        tile = Image.new("RGBA", (side, side), (8, 10, 14, 255))
        tile.putalpha(_rounded_mask(side, side // 5))
        tile.alpha_composite(canvas)
        canvas = tile
    canvas.resize((size, size), Image.LANCZOS).save(out, optimize=True)


def launcher_icon(src: Path, size: int = 1024) -> Image.Image:
    tile = _gradient(size).convert("RGBA")
    # soft purple glow in the upper-left
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((-size * 0.25, -size * 0.35, size * 0.75, size * 0.55), fill=ACCENT + (70,))
    tile.alpha_composite(glow.filter(ImageFilter.GaussianBlur(size // 8)))
    j = Image.open(src).convert("RGBA")
    j = j.crop(j.getbbox())
    target = int(size * 0.56)
    j.thumbnail((target, target), Image.LANCZOS)
    tile.alpha_composite(j, ((size - j.width) // 2, (size - j.height) // 2))
    # thin accent border
    ImageDraw.Draw(tile).rounded_rectangle((6, 6, size - 7, size - 7), radius=int(size * 0.22) - 6,
                                           outline=ACCENT + (150,), width=max(4, size // 128))
    tile.putalpha(Image.composite(tile.getchannel("A"), Image.new("L", (size, size), 0),
                                  _rounded_mask(size, int(size * 0.22))))
    return tile


def wordmark(icon: Image.Image, out: Path) -> None:
    h = 160
    font_paths = ["C:/Windows/Fonts/segoeuib.ttf", "/System/Library/Fonts/SFNS.ttf",
                  "/Library/Fonts/Arial Bold.ttf"]
    font = small = None
    for fp in font_paths:
        if Path(fp).exists():
            font = ImageFont.truetype(fp, 72)
            small = ImageFont.truetype(fp, 34)
            break
    font = font or ImageFont.load_default()
    small = small or ImageFont.load_default()
    w = 760
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    img.alpha_composite(icon.resize((h - 16, h - 16), Image.LANCZOS), (0, 8))
    d = ImageDraw.Draw(img)
    d.text((h + 14, 18), "JPHON", font=font, fill=(233, 234, 240, 255))
    d.text((h + 18, 100), "LAUNCHER", font=small, fill=ACCENT + (255,))
    img.crop(img.getbbox()).save(out, optimize=True)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    base = Path(sys.argv[1])
    for name, rel, crop in APP_ICONS:
        app_icon(base / rel, crop, ROOT / "catalog" / "icons" / name)
        print("icon", name)
    icon = launcher_icon(base / J_LOGO)
    out = ROOT / "assets" / "icons"
    for s in (1024, 512, 256):
        icon.resize((s, s), Image.LANCZOS).save(out / f"jphon_launcher_{s}.png", optimize=True)
    icon.save(out / "jphon_launcher.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    icon.save(out / "jphon_launcher.icns")
    wordmark(icon, ROOT / "assets" / "logos" / "jphon_launcher_logo.png")
    print("launcher icon + wordmark written")


if __name__ == "__main__":
    main()
