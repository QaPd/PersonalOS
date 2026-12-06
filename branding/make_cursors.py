#!/usr/bin/env python3
"""Build the PeanutOS cursor theme from Bibata Modern's drawings, in PeanutOS colors.

Usage: make_cursors.py <bibata_checkout> <theme_dir> [preview.png]

  <bibata_checkout>  a clone of https://github.com/ful1e5/Bibata_Cursor (GPL-3.0)
  <theme_dir>        where the theme goes, e.g. system_files/usr/share/icons/PeanutOS-Cursors
  [preview.png]      optional picture of the main cursors on light and dark backgrounds

Needs Python 3.11+, Pillow, NumPy and rsvg-convert.
"""
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

SIZES = [24, 32, 48, 64, 96]
SOURCE_SIZE = 256  # Bibata's drawings and hotspots are on a 256 px grid

# Bibata's placeholder colors -> PeanutOS colors.
COLORS = {
    "#00FF00": "#A85A14",  # fill: peanut
    "#0000FF": "#FFF8EE",  # outline: warm white
    "#FF0000": "#2A1D12",  # busy circle: dark roast
    "#FCB813": "#F2C98F",  # busy spinner segments
    "#F05024": "#C8701F",
    "#7EBA41": "#E39A3B",
    "#32A0DA": "#FFE7C2",
}
COLOR_RE = re.compile("|".join(re.escape(c) for c in COLORS), re.IGNORECASE)

XCURSOR_IMAGE = 0xFFFD0002


def recolor(svg_text):
    return COLOR_RE.sub(lambda m: COLORS[m.group(0).upper()], svg_text)


def render(svg_path, size, workdir):
    out = Path(workdir) / f"{svg_path.stem}-{size}.png"
    subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), "-f", "png", "-o", str(out), str(svg_path)], check=True)
    return Image.open(out).convert("RGBA")


def premultiplied_argb(img):
    """Xcursor pixels: little-endian ARGB words with premultiplied alpha."""
    px = np.asarray(img, dtype=np.uint32)
    a = px[..., 3]
    r, g, b = ((px[..., i] * a + 127) // 255 for i in range(3))
    return np.stack([b, g, r, a], axis=-1).astype(np.uint8).tobytes()


def xcursor(images):
    """images: (nominal size, PIL image, x hotspot, y hotspot, delay ms), grouped by size, frames in order."""
    header = struct.pack("<4sIII", b"Xcur", 16, 0x10000, len(images))
    toc, chunks = [], []
    pos = 16 + 12 * len(images)
    for size, img, xhot, yhot, delay in images:
        w, h = img.size
        chunk = struct.pack("<9I", 36, XCURSOR_IMAGE, size, 1, w, h, xhot, yhot, delay) + premultiplied_argb(img)
        toc.append(struct.pack("<3I", XCURSOR_IMAGE, size, pos))
        chunks.append(chunk)
        pos += len(chunk)
    return header + b"".join(toc) + b"".join(chunks)


def main():
    bibata, theme_dir = Path(sys.argv[1]), Path(sys.argv[2])
    preview_path = Path(sys.argv[3]) if len(sys.argv) > 3 else None

    config = tomllib.loads((bibata / "configs/normal/x.build.toml").read_text())["cursors"]
    defaults = config.pop("fallback_settings")
    svg_dir = bibata / "svg/modern"

    if theme_dir.exists():
        shutil.rmtree(theme_dir)
    cursors_dir = theme_dir / "cursors"
    cursors_dir.mkdir(parents=True)

    rendered = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for key, entry in sorted(config.items()):
            name = entry["x11_name"]
            stem = entry["png"].removesuffix(".png")
            if stem.endswith("-*"):
                frames = sorted((svg_dir / stem[:-2]).glob(stem[:-2] + "-*.svg"))
            else:
                frames = [svg_dir / f"{stem}.svg"]
            if not frames or not frames[0].exists():
                sys.exit(f"missing drawing for {key}: {frames}")

            xhot = entry.get("x_hotspot", defaults["x_hotspot"])
            yhot = entry.get("y_hotspot", defaults["y_hotspot"])
            delay = entry.get("x11_delay", defaults["x11_delay"])

            images = []
            for size in SIZES:
                hx = min(size - 1, round(xhot * size / SOURCE_SIZE))
                hy = min(size - 1, round(yhot * size / SOURCE_SIZE))
                for frame in frames:
                    colored = tmp / frame.name
                    colored.write_text(recolor(frame.read_text()))
                    img = render(colored, size, tmp)
                    images.append((size, img, hx, hy, delay))
                    if size == 64 and frame == frames[0]:
                        rendered[name] = (img, hx, hy)
            (cursors_dir / name).write_bytes(xcursor(images))

            for link in entry.get("x11_symlinks", []):
                target = cursors_dir / link
                if not target.exists() and not target.is_symlink():
                    os.symlink(name, target)

    (theme_dir / "index.theme").write_text(
        "[Icon Theme]\n"
        "Name=PeanutOS\n"
        "Comment=PeanutOS cursors, based on Bibata Modern by Abdulkaiz Khatri\n"
    )
    shutil.copy(bibata / "LICENSE", theme_dir / "LICENSE")

    files = sorted(p.name for p in cursors_dir.iterdir() if not p.is_symlink())
    links = sorted(p.name for p in cursors_dir.iterdir() if p.is_symlink())
    size = sum(p.stat().st_size for p in cursors_dir.iterdir() if not p.is_symlink())
    print(f"{len(files)} cursors, {len(links)} aliases, {size / 1e6:.1f} MB")

    if preview_path:
        show = ["left_ptr", "hand2", "xterm", "left_ptr_watch", "wait", "grabbing", "crossed_circle", "sb_h_double_arrow", "fd_double_arrow", "move"]
        cell, pad = 96, 16
        sheet = Image.new("RGBA", (len(show) * cell + pad * 2, cell * 2 + pad * 2), (0, 0, 0, 0))
        draw = ImageDraw.Draw(sheet)
        draw.rectangle((0, 0, sheet.width, pad + cell), fill=(244, 236, 224, 255))
        draw.rectangle((0, pad + cell, sheet.width, sheet.height), fill=(42, 29, 18, 255))
        for i, name in enumerate(show):
            img = rendered[name][0]
            for row in range(2):
                sheet.alpha_composite(img, (pad + i * cell + (cell - img.width) // 2, pad + row * cell + (cell - img.height) // 2))
        sheet.save(preview_path)


if __name__ == "__main__":
    main()
