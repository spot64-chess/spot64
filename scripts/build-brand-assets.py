#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["fonttools[woff]==4.69.1", "skia-pathops==0.9.2"]
# ///
"""Regenerate every Spot64 icon and the social preview from the committed SVG sources.

``icons/source/icon-large.svg`` (the knight's tour on a board) is used above 32 px;
``icons/source/icon-small.svg`` (the tour alone) is used at 32 px and below.
``assets/banner.svg`` (the wordmark banner) becomes ``assets/social-preview.png``
with the README's opening sentence below it, set in the bundled Host Grotesk.
Requires macOS ``iconutil`` and ``rsvg-convert``
(``brew install librsvg``). Run ``uv run scripts/build-brand-assets.py`` and
commit the regenerated files.
"""

from __future__ import annotations

import re
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import pathops
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parents[1]
ICONS = ROOT / "apps" / "spot64-desktop" / "src-tauri" / "icons"
PUBLIC = ROOT / "apps" / "spot64-web" / "public"
ASSETS = ROOT / "assets"
LARGE = ICONS / "source" / "icon-large.svg"
SMALL = ICONS / "source" / "icon-small.svg"
SMALL_MAX = 32
TILE = '<rect width="180" height="180" rx="40" fill="#232323"/>'
INSET_VIEWBOX = 'viewBox="-12.857 -12.857 205.714 205.714"'
BANNER = ASSETS / "banner.svg"
BANNER_WIDTH, BANNER_HEIGHT = 1280, 320
SOCIAL_WIDTH, SOCIAL_HEIGHT = 1280, 640
SOCIAL_PAPER = "#f4ead3"
SOCIAL_INK = "#574538"
TAGLINE_FONT = PUBLIC / "fonts" / "host-grotesk-latin.woff2"
TAGLINE_SIZE = 36
SOCIAL_MARGIN = 64

ICONSET = [
    ("icon_16x16", 16),
    ("icon_16x16@2x", 32),
    ("icon_32x32", 32),
    ("icon_32x32@2x", 64),
    ("icon_128x128", 128),
    ("icon_128x128@2x", 256),
    ("icon_256x256", 256),
    ("icon_256x256@2x", 512),
    ("icon_512x512", 512),
    ("icon_512x512@2x", 1024),
]
ICO_SIZES = [16, 24, 32, 48, 64, 256]


def source_for(size: int) -> Path:
    return SMALL if size <= SMALL_MAX else LARGE


def render(svg: Path, width: int, output: Path) -> None:
    subprocess.run(
        [
            "rsvg-convert",
            "--width",
            str(width),
            "--height",
            str(width),
            "--output",
            str(output),
            str(svg),
        ],
        check=True,
    )


def full_bleed(work: Path, name: str, view_box: str) -> Path:
    """Large artwork on an unrounded ink square, for platforms that apply their own mask."""
    text = LARGE.read_text(encoding="utf-8")
    if INSET_VIEWBOX not in text or TILE not in text:
        raise SystemExit(
            "icon-large.svg no longer has the expected tile; update build-brand-assets.py"
        )
    text = text.replace(INSET_VIEWBOX, f'viewBox="{view_box}"').replace(
        TILE, '<rect x="-100" y="-100" width="380" height="380" fill="#232323"/>'
    )
    path = work / name
    path.write_text(text, encoding="utf-8")
    return path


def write_ico(frames: list[tuple[int, bytes]], output: Path) -> None:
    """Windows ICO with PNG-compressed frames (supported since Windows Vista)."""
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = len(header) + 16 * len(frames)
    entries = b""
    for size, png in frames:
        side = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
    output.write_bytes(header + entries + b"".join(png for _, png in frames))


def readme_tagline() -> str:
    """The README's opening sentence (its first paragraph starts with it in bold)."""
    for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines():
        text = line.strip()
        # Skip the title, the badge block and blank lines; the first prose line must open it.
        if not text or text.startswith(("#", "<")):
            continue
        match = re.match(r"\*\*([^*\[\]]+\.)\*\*", text)
        if match is None:
            raise SystemExit(
                "README.md's first paragraph no longer opens with a bold sentence; "
                "update build-brand-assets.py"
            )
        return match.group(1)
    raise SystemExit("README.md has no paragraph; update build-brand-assets.py")


def outline_text(text: str, size: float) -> tuple[str, float]:
    """SVG path data for ``text`` in the bundled Host Grotesk, baseline at y=0, and its width."""
    font = instantiateVariableFont(TTFont(TAGLINE_FONT), {"wght": 500})
    glyphs, cmap, metrics = font.getGlyphSet(), font.getBestCmap(), font["hmtx"]
    scale = size / font["head"].unitsPerEm
    pen = SVGPathPen(glyphs)
    cursor = 0.0
    for char in text:
        if ord(char) not in cmap:
            raise SystemExit(f"Host Grotesk has no glyph for {char!r}")
        name = cmap[ord(char)]
        # Merging overlapping contours keeps the outlines clean at any size.
        merged = pathops.Path()
        glyphs[name].draw(merged.getPen(glyphSet=glyphs))
        merged.simplify()
        merged.draw(TransformPen(pen, (scale, 0, 0, -scale, cursor, 0)))
        cursor += metrics[name][0] * scale
    return pen.getCommands(), cursor


def social_preview(work: Path) -> None:
    banner = BANNER.read_text(encoding="utf-8")
    root = re.search(r"<svg\b[^>]*>(.*)</svg>", banner, re.S)
    if root is None or f'viewBox="0 0 {BANNER_WIDTH} {BANNER_HEIGHT}"' not in banner:
        raise SystemExit(
            "assets/banner.svg no longer has the expected size; update build-brand-assets.py"
        )
    tagline, width = outline_text(readme_tagline(), TAGLINE_SIZE)
    if width > SOCIAL_WIDTH - 2 * SOCIAL_MARGIN:
        raise SystemExit(
            f"The README's opening sentence is {width:.0f} px wide at {TAGLINE_SIZE} px; "
            f"the social preview fits {SOCIAL_WIDTH - 2 * SOCIAL_MARGIN} px"
        )
    left = (SOCIAL_WIDTH - width) / 2
    top = (SOCIAL_HEIGHT - BANNER_HEIGHT) / 2 - 40
    source = work / "social-preview.svg"
    source.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SOCIAL_WIDTH} {SOCIAL_HEIGHT}">'
        f'<rect width="{SOCIAL_WIDTH}" height="{SOCIAL_HEIGHT}" fill="{SOCIAL_PAPER}"/>'
        f'<svg y="{top}" width="{BANNER_WIDTH}" height="{BANNER_HEIGHT}" '
        f'viewBox="0 0 {BANNER_WIDTH} {BANNER_HEIGHT}">{root.group(1)}</svg>'
        f'<path transform="translate({left:.2f} {top + BANNER_HEIGHT + 80})" '
        f'd="{tagline}" fill="{SOCIAL_INK}"/>'
        "</svg>",
        encoding="utf-8",
    )
    subprocess.run(
        [
            "rsvg-convert",
            "--width",
            str(SOCIAL_WIDTH),
            "--height",
            str(SOCIAL_HEIGHT),
            "--output",
            str(ASSETS / "social-preview.png"),
            str(source),
        ],
        check=True,
    )


def main() -> None:
    for tool in ("rsvg-convert", "iconutil"):
        if shutil.which(tool) is None:
            raise SystemExit(f"{tool} is required; see the module docstring")
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        iconset = work / "icon.iconset"
        iconset.mkdir()
        for name, size in ICONSET:
            render(source_for(size), size, iconset / f"{name}.png")
        subprocess.run(
            ["iconutil", "--convert", "icns", "--output", str(ICONS / "icon.icns"), str(iconset)],
            check=True,
        )

        frames = []
        for size in ICO_SIZES:
            frame = work / f"ico-{size}.png"
            render(source_for(size), size, frame)
            frames.append((size, frame.read_bytes()))
        write_ico(frames, ICONS / "icon.ico")

        render(LARGE, 192, PUBLIC / "pwa-192x192.png")
        render(LARGE, 512, PUBLIC / "pwa-512x512.png")
        # Maskable: the board stays inside the 80% safe circle.
        render(
            full_bleed(work, "maskable.svg", "-24 -24 228 228"),
            512,
            PUBLIC / "pwa-maskable-512x512.png",
        )
        # iOS rounds the corners itself.
        render(full_bleed(work, "touch.svg", "0 0 180 180"), 180, PUBLIC / "apple-touch-icon.png")
        social_preview(work)

    for target in (PUBLIC / "favicon.svg", PUBLIC / "logo.svg"):
        shutil.copyfile(SMALL, target)
    shutil.copyfile(LARGE, ASSETS / "logo.svg")


if __name__ == "__main__":
    main()
