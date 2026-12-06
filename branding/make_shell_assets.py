#!/usr/bin/env python3
"""Make the PeanutOS Shell look's image assets.

Usage: make_shell_assets.py <repo_root>

Writes into <repo_root>/system_files:
  usr/share/wallpapers/PeanutShell/contents/images/3840x2160.jpg   wallpaper
  usr/share/wallpapers/PeanutShell/contents/screenshot.png          wallpaper thumbnail
  usr/share/plasma/look-and-feel/org.peanutos.shell.desktop/contents/previews/*
  usr/share/plasma/look-and-feel/org.peanutos.shell.desktop/contents/splash/images/peanutos-logo.png
  usr/share/ublue-os/bazzite/logo.txt                               terminal (fastfetch) logo
"""
import os
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

CREAM = (244, 236, 224)
PANEL = (255, 252, 247)
BORDER = (229, 216, 198)


def resize_rgba(img, size):
    return img.convert("RGBa").resize(size, Image.LANCZOS).convert("RGBA")


def faded(img, opacity):
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lambda v: int(v * opacity)))
    return out


def wallpaper(logo, w, h):
    """Cream background with two big, faint peanuts (matches the Shell mockup)."""
    s = w / 1440.0
    bg = Image.new("RGBA", (w, h), CREAM + (255,))
    for size, cx, cy, angle, opacity in [
        (760, 220, 260, -24, 0.13),   # top left
        (560, 1100, 790, 30, 0.09),   # bottom right
    ]:
        px = int(size * s)
        nut = faded(resize_rgba(logo, (px, px)), opacity).rotate(angle, resample=Image.BICUBIC, expand=True)
        bg.alpha_composite(nut, (int(cx * s - nut.width / 2), int(cy * s - nut.height / 2)))
    return bg.convert("RGB")


def rounded(draw, box, r, fill, outline=None):
    draw.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=2 if outline else 1)


def desktop_preview(wall, logo, w, h):
    """Wallpaper plus the floating, centered taskbar, for the theme picker."""
    img = wall.resize((w, h), Image.LANCZOS).convert("RGBA")
    s = w / 1440.0
    d = ImageDraw.Draw(img)
    bar_w, bar_h = int(600 * s), int(56 * s)
    x0 = (w - bar_w) // 2
    y0 = h - bar_h - int(10 * s)
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((x0, y0 + 4 * s, x0 + bar_w, y0 + bar_h + 4 * s), radius=int(18 * s), fill=(90, 60, 30, 50))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(8 * s)))
    rounded(d, (x0, y0, x0 + bar_w, y0 + bar_h), int(18 * s), PANEL + (245,), BORDER + (255,))
    icon = int(30 * s)
    pad = int(13 * s)
    rounded(d, (x0 + int(6 * s), y0 + int(6 * s), x0 + int(50 * s), y0 + int(50 * s)), int(13 * s), (246, 230, 210, 255))
    img.alpha_composite(resize_rgba(logo, (icon, icon)), (x0 + pad, y0 + pad))
    tiles = [(247, 225, 195), (220, 232, 247), (230, 225, 247), (221, 228, 236), (220, 239, 226), (249, 221, 200), (236, 230, 223)]
    tx = x0 + int(70 * s)
    for c in tiles:
        rounded(d, (tx, y0 + int(12 * s), tx + int(32 * s), y0 + int(44 * s)), int(10 * s), c + (255,))
        tx += int(50 * s)
    return img.convert("RGB")


def ascii_logo(mono_path, cols=22):
    """Peanut made of block characters, for fastfetch in the terminal."""
    m = np.array(Image.open(mono_path).convert("RGBA")).astype(np.int32)
    alpha = m[..., 3]
    lum = (m[..., 0] * 299 + m[..., 1] * 587 + m[..., 2] * 114) // 1000
    body = ((alpha > 128) & (lum >= 128)).astype(np.uint8) * 255
    outer, _ = cv2.findContours(((alpha > 128) * 255).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    x, y, w, h = cv2.boundingRect(max(outer, key=cv2.contourArea))
    sil = np.zeros_like(body)
    cv2.drawContours(sil, [max(outer, key=cv2.contourArea)], -1, 255, -1)
    # White shell, spots cut out (same idea as the one-color logo).
    ink = ((alpha > 128) & (lum < 128)).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    ring = max(range(1, n), key=lambda i: stats[i, cv2.CC_STAT_WIDTH] * stats[i, cv2.CC_STAT_HEIGHT])
    holes = (labels > 0) & (labels != ring)
    holes = cv2.erode(holes.astype(np.uint8) * 255, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (36, 36))) > 0
    shape = (sil > 0) & ~holes
    crop = shape[y:y + h, x:x + w].astype(np.uint8) * 255
    rows = int(round(cols * h / w)) // 2 * 2
    small = cv2.resize(crop, (cols, rows), interpolation=cv2.INTER_AREA) > 110
    lines = []
    for r in range(0, rows, 2):
        line = ""
        for c in range(cols):
            top, bot = small[r, c], small[r + 1, c]
            line += "█" if top and bot else "▀" if top else "▄" if bot else " "
        lines.append(line.rstrip())
    return "$1" + "\n".join(lines) + "\n"


def main():
    repo = sys.argv[1]
    sf = os.path.join(repo, "system_files")
    logo = Image.open(os.path.join(repo, "branding/peanutos-logo-color-source.png")).convert("RGBA")
    bb = logo.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    side = max(bb[2] - bb[0], bb[3] - bb[1])
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    crop = logo.crop(bb)
    sq.paste(crop, ((side - crop.width) // 2, (side - crop.height) // 2), crop)

    wp_dir = os.path.join(sf, "usr/share/wallpapers/PeanutShell/contents")
    os.makedirs(os.path.join(wp_dir, "images"), exist_ok=True)
    wall = wallpaper(sq, 3840, 2160)
    wall.save(os.path.join(wp_dir, "images/3840x2160.jpg"), quality=92, optimize=True)
    wall.resize((400, 225), Image.LANCZOS).save(os.path.join(wp_dir, "screenshot.png"))

    lnf = os.path.join(sf, "usr/share/plasma/look-and-feel/org.peanutos.shell.desktop/contents")
    os.makedirs(os.path.join(lnf, "previews"), exist_ok=True)
    os.makedirs(os.path.join(lnf, "splash/images"), exist_ok=True)
    desktop_preview(wall, sq, 1920, 1080).save(os.path.join(lnf, "previews/fullscreenpreview.jpg"), quality=90)
    desktop_preview(wall, sq, 600, 338).save(os.path.join(lnf, "previews/preview.png"))
    resize_rgba(sq, (512, 512)).save(os.path.join(lnf, "splash/images/peanutos-logo.png"))
    # Splash preview: cream screen, logo in the middle.
    sp = Image.new("RGBA", (600, 338), CREAM + (255,))
    sp.alpha_composite(resize_rgba(sq, (110, 110)), (245, 90))
    sp.convert("RGB").save(os.path.join(lnf, "previews/splash.png"))

    ff = os.path.join(sf, "usr/share/ublue-os/bazzite")
    os.makedirs(ff, exist_ok=True)
    art = ascii_logo(os.path.join(repo, "branding/peanutos-logo-mono-source.png"))
    with open(os.path.join(ff, "logo.txt"), "w") as f:
        f.write(art)
    print(art.replace("$1", ""))


if __name__ == "__main__":
    main()
