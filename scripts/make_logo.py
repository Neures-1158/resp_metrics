"""Regenerate the resp_metrics logo and icon assets.

Writes the SVG masters to img/, the raster exports (PNG, favicon.ico) and the
macOS app icon (packaging/macos/resp_metrics.icns, via the system iconutil).

Requires resvg-py for the raster exports: pip install resvg-py
The icon follows the line-icon style of the author's other apps (Muscle
Strength Norms): one accent colour, round caps, a 24-unit glyph on a soft tile.
The glyph is a single annotated breath: a flow trace that dips negative during
inspiration and rises positive during expiration, with thin INSPI and EXPI
markers at the onset and at the zero crossing.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "img"
REVIEW_ASSETS = ROOT / "src" / "resp_metrics" / "review_assets"
MACOS = ROOT / "packaging" / "macos"

# Light and dark tokens of the shared style (accent, soft tile, ink).
LIGHT = dict(accent="#1F5FA8", tile="#EAF1FA", ink="#1D1C1A")
DARK = dict(accent="#6FA3E8", tile="#1E2A3A", ink="#F0EFEC")

# Glyph on a 24-unit grid, y down: the inspiratory dip goes below the
# baseline (y=12), expiration above it; EXPI sits at the zero crossing.
GLYPH_TRACE = (
    "M3 12h3C8 12 8 18 10 18C12 18 13 14 14 12C15 10 16 6 18 6C20 6 20.5 12 21 12"
)
GLYPH_MARKERS = ("M6 5v14", "M14 5v14")
# Glyph scale and offset in the 1024 tile (as the 32-px favicon: 1.15 x 24/32).
SCALE = 1024 / 32 * 1.15
OFFSET = 512 - 12 * SCALE
TILE_RADIUS = 256  # 8 / 32, as the favicon


def catmull_rom_path(points):
    """Smooth path through points as cubic Bezier segments (Catmull-Rom)."""
    d = [f"M {points[0][0]} {points[0][1]}"]
    for i in range(len(points) - 1):
        p0 = points[max(i - 1, 0)]
        p1, p2 = points[i], points[i + 1]
        p3 = points[min(i + 2, len(points) - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d.append(f"C {c1[0]:.1f} {c1[1]:.1f} {c2[0]:.1f} {c2[1]:.1f} {p2[0]} {p2[1]}")
    return " ".join(d)


def mark_svg(rounded=True, tokens=LIGHT):
    radius = TILE_RADIUS if rounded else 0
    markers = "".join(f'<path d="{d}"/>' for d in GLYPH_MARKERS)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">
  <rect width="1024" height="1024" rx="{radius}" fill="{tokens['tile']}"/>
  <g transform="translate({OFFSET:.1f} {OFFSET:.1f}) scale({SCALE:.3f})" fill="none" stroke="{tokens['accent']}" stroke-linecap="round" stroke-linejoin="round">
    <g stroke-width="1.3" opacity="0.55">{markers}</g>
    <path d="{GLYPH_TRACE}" stroke-width="2.3"/>
  </g>
</svg>
"""


def lockup_svg(tokens=LIGHT):
    mark = mark_svg(rounded=True, tokens=tokens)
    inner = mark.split("\n", 1)[1].rsplit("</svg>", 1)[0]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4250 1024" width="4250" height="1024">
  <g>{inner}</g>
  <text x="1230" y="680" font-family="Inter, 'Space Grotesk', system-ui, -apple-system, 'Segoe UI', sans-serif" font-size="500" font-weight="600" letter-spacing="-10" fill="{tokens['ink']}">resp_metrics</text>
</svg>
"""


def render(svg_path, width, height=None):
    import resvg_py

    height = height or width
    return bytes(
        resvg_py.svg_to_bytes(svg_path=str(svg_path), width=width, height=height)
    )


def write_png(svg_path, out, width, height=None):
    import io

    from PIL import Image

    Image.open(io.BytesIO(render(svg_path, width, height))).save(out)
    print(f"wrote {out.relative_to(ROOT)} ({width}px)")


def make_favicon(mark_path, out):
    import io

    from PIL import Image

    imgs = [
        Image.open(io.BytesIO(render(mark_path, s))).convert("RGBA")
        for s in (16, 32, 48)
    ]
    imgs[2].save(out, format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])
    print(f"wrote {out.relative_to(ROOT)} (16/32/48)")


def make_icns(mark_square_path, out):
    names = [
        (16, "icon_16x16.png"),
        (32, "icon_16x16@2x.png"),
        (32, "icon_32x32.png"),
        (64, "icon_32x32@2x.png"),
        (128, "icon_128x128.png"),
        (256, "icon_128x128@2x.png"),
        (256, "icon_256x256.png"),
        (512, "icon_256x256@2x.png"),
        (512, "icon_512x512.png"),
        (1024, "icon_512x512@2x.png"),
    ]
    if not shutil.which("iconutil"):
        raise SystemExit("iconutil not found; run on macOS to build the .icns")
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "resp_metrics.iconset"
        iconset.mkdir()
        for size, name in names:
            (iconset / name).write_bytes(render(mark_square_path, size))
        subprocess.run(
            ["iconutil", "-c", "icns", "-o", str(out), str(iconset)], check=True
        )
    print(f"wrote {out.relative_to(ROOT)}")


def main():
    IMG.mkdir(exist_ok=True)
    mark = IMG / "logo-mark.svg"
    lockup = IMG / "logo.svg"
    lockup_dark = IMG / "logo-dark.svg"
    mark.write_text(mark_svg(rounded=True), encoding="utf-8")
    lockup.write_text(lockup_svg(), encoding="utf-8")
    lockup_dark.write_text(lockup_svg(DARK), encoding="utf-8")
    print(
        f"wrote {mark.relative_to(ROOT)}, {lockup.relative_to(ROOT)}, {lockup_dark.relative_to(ROOT)}"
    )

    write_png(mark, IMG / "logo-mark.png", 1024)
    write_png(mark, IMG / "logo-mark-256.png", 256)
    write_png(lockup, IMG / "logo.png", 2125, 512)
    write_png(lockup_dark, IMG / "logo-dark.png", 2125, 512)
    make_favicon(mark, REVIEW_ASSETS / "favicon.ico")

    with tempfile.NamedTemporaryFile(suffix=".svg", delete=False) as tmp:
        Path(tmp.name).write_text(mark_svg(rounded=False), encoding="utf-8")
        make_icns(Path(tmp.name), MACOS / "resp_metrics.icns")


if __name__ == "__main__":
    main()
