#!/usr/bin/env python3
"""Make the Peanut assistant icon (org.peanutos.Peanut) in every hicolor size.

Usage: make_peanut_icon.py <repo_root> [preview.png]
A cream tile with the color peanut and a peanut-orange sparkle.
"""
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

SIZES = [16, 22, 24, 32, 48, 64, 96, 128, 256, 512]


def sparkle(draw, cx, cy, r, fill):
    pts = []
    for i in range(8):
        angle = math.pi / 4 * i - math.pi / 2
        radius = r if i % 2 == 0 else r * 0.28
        pts.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    draw.polygon(pts, fill=fill)


def icon(logo, size=1024):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pad = size * 0.06
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((pad, pad + size * 0.02, size - pad, size - pad + size * 0.02), radius=size * 0.23, fill=(90, 55, 20, 70))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(size * 0.025)))
    tile = Image.new("RGBA", img.size, (0, 0, 0, 0))
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((pad, pad, size - pad, size - pad), radius=size * 0.23, fill=255)
    grad = Image.new("RGBA", img.size)
    gd = ImageDraw.Draw(grad)
    for y in range(size):
        t = y / size
        gd.line([(0, y), (size, y)], fill=(int(255 - 9 * t), int(253 - 23 * t), int(249 - 49 * t), 255))
    tile.paste(grad, (0, 0), mask)
    img.alpha_composite(tile)
    nut = logo.copy()
    bb = nut.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    nut = nut.crop(bb)
    target_h = size * 0.66
    scale = target_h / nut.height
    nut = nut.convert("RGBa").resize((max(1, int(nut.width * scale)), int(target_h)), Image.LANCZOS).convert("RGBA")
    nut = nut.rotate(-14, resample=Image.BICUBIC, expand=True)
    img.alpha_composite(nut, (int(size * 0.44 - nut.width / 2), int(size * 0.53 - nut.height / 2)))
    d = ImageDraw.Draw(img)
    sparkle(d, size * 0.74, size * 0.27, size * 0.13, (168, 90, 20, 255))
    sparkle(d, size * 0.83, size * 0.45, size * 0.055, (200, 112, 31, 255))
    return img


def main():
    repo = sys.argv[1]
    logo = Image.open(os.path.join(repo, "branding/peanutos-logo-color-source.png")).convert("RGBA")
    big = icon(logo)
    for s in SIZES:
        folder = os.path.join(repo, f"system_files/usr/share/icons/hicolor/{s}x{s}/apps")
        os.makedirs(folder, exist_ok=True)
        big.convert("RGBa").resize((s, s), Image.LANCZOS).convert("RGBA").save(os.path.join(folder, "org.peanutos.Peanut.png"))
    if len(sys.argv) > 2:
        sheet = Image.new("RGBA", (560, 300), (244, 236, 224, 255))
        sheet.alpha_composite(big.convert("RGBa").resize((256, 256), Image.LANCZOS).convert("RGBA"), (20, 22))
        x = 300
        for s in (96, 64, 48, 32, 24, 16):
            im = Image.open(os.path.join(repo, f"system_files/usr/share/icons/hicolor/{s}x{s}/apps/org.peanutos.Peanut.png"))
            sheet.alpha_composite(im, (x, 150 - s // 2))
            x += s + 10
        sheet.save(sys.argv[2])


if __name__ == "__main__":
    main()
