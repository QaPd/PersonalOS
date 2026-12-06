#!/usr/bin/env python3
"""Make the PeanutOS Shell look's image assets.

Usage: make_shell_assets.py <repo_root>

Writes into <repo_root>/system_files:
  usr/share/wallpapers/PeanutShell/contents/images/3840x2160.jpg   wallpaper
  usr/share/wallpapers/PeanutShell/contents/images_dark/3840x2160.jpg  night version (login and lock screens)
  usr/share/wallpapers/PeanutShell/contents/screenshot.png          wallpaper thumbnail
  usr/share/plasma/look-and-feel/org.peanutos.shell.desktop/contents/previews/*
  usr/share/plasma/look-and-feel/org.peanutos.shell.desktop/contents/splash/images/peanutos-logo.png
  usr/share/ublue-os/bazzite/logo.txt                               terminal (fastfetch) logo
  usr/share/plymouth/themes/peanutos/{watermark,throbber-*}.png     boot screen
"""
import os
import sys

import math

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

CREAM = (244, 236, 224)
ROAST_TOP = (54, 38, 26)      # night wallpaper gradient, top left
ROAST_BOTTOM = (27, 18, 11)   # bottom right
TAN = (222, 160, 90)
PANEL = (255, 252, 247)
BORDER = (229, 216, 198)


def resize_rgba(img, size):
    return img.convert("RGBa").resize(size, Image.LANCZOS).convert("RGBA")


def faded(img, opacity):
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lambda v: int(v * opacity)))
    return out


def night_background(w, h):
    """Dark roast, lighter at the top left."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    t = np.clip((x / w) * 0.45 + (y / h) * 0.55, 0, 1)[..., None]
    top, bottom = np.array(ROAST_TOP, np.float32), np.array(ROAST_BOTTOM, np.float32)
    rgb = (top * (1 - t) + bottom * t).round().astype(np.uint8)
    return Image.fromarray(np.dstack([rgb, np.full((h, w), 255, np.uint8)]), "RGBA")


def wallpaper(logo, w, h, night=False):
    """Two big, faint peanuts (matches the Shell mockup): on cream, or on dark roast for night."""
    s = w / 1440.0
    bg = night_background(w, h) if night else Image.new("RGBA", (w, h), CREAM + (255,))
    for size, cx, cy, angle, opacity in [
        (760, 220, 260, -24, 0.10 if night else 0.13),   # top left
        (560, 1100, 790, 30, 0.07 if night else 0.09),   # bottom right
    ]:
        px = int(size * s)
        nut = faded(resize_rgba(logo, (px, px)), opacity).rotate(angle, resample=Image.BICUBIC, expand=True)
        bg.alpha_composite(nut, (int(cx * s - nut.width / 2), int(cy * s - nut.height / 2)))
    return bg.convert("RGB")


def dm_sans(size, weight):
    font = ImageFont.truetype(os.path.join(REPO, "system_files/usr/share/fonts/dm-sans/DMSans-VariableFont.ttf"), size)
    values = []
    for a in font.get_variation_axes():
        name = a["name"].lower() if isinstance(a["name"], str) else a["name"].decode().lower()
        values.append(weight if "weight" in name else max(a["minimum"], min(a["maximum"], size * 0.75)))
    font.set_variation_by_axes(values)
    return font


def boot_watermark(logo):
    """Peanut with "PeanutOS" under it, for the boot screen (dark background)."""
    nut = resize_rgba(logo, (176, 176))
    font = dm_sans(40, 600)
    text = "PeanutOS"
    tw = int(font.getlength(text))
    w, h = max(nut.width, tw) + 8, nut.height + 64
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    img.alpha_composite(nut, ((w - nut.width) // 2, 0))
    ImageDraw.Draw(img).text((w // 2, nut.height + 12), text, font=font, fill=CREAM + (255,), anchor="mt")
    return img


def boot_dots(frames=36, size=14, gap=12):
    """Three dots pulsing one after another, like the PeanutOS splash screen (1.2 s loop)."""
    w, h = 3 * size + 2 * gap + 4, size + 4
    out = []
    for f in range(frames):
        t = f / frames * 1200.0
        img = Image.new("RGBA", (w * 4, h * 4), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for i in range(3):
            local = (t - i * 200.0) % 1200.0
            level = 0.0 if local >= 800 else (local / 400.0 if local < 400 else (800 - local) / 400.0)
            level = 0.5 - 0.5 * math.cos(math.pi * level)  # ease in and out
            alpha = int(255 * (0.3 + 0.7 * level))
            x0 = (2 + i * (size + gap)) * 4
            d.ellipse((x0, 8, x0 + size * 4, 8 + size * 4), fill=TAN + (alpha,))
        out.append(img.resize((w, h), Image.LANCZOS))
    return out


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
    global REPO
    repo = REPO = sys.argv[1]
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
    os.makedirs(os.path.join(wp_dir, "images_dark"), exist_ok=True)
    night = wallpaper(sq, 3840, 2160, night=True)
    night.save(os.path.join(wp_dir, "images_dark/3840x2160.jpg"), quality=92, optimize=True)

    boot = os.path.join(sf, "usr/share/plymouth/themes/peanutos")
    os.makedirs(boot, exist_ok=True)
    boot_watermark(sq).save(os.path.join(boot, "watermark.png"))
    for i, frame in enumerate(boot_dots(), start=1):
        frame.save(os.path.join(boot, f"throbber-{i:04d}.png"))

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
