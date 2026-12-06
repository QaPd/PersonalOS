#!/usr/bin/env python3
"""Turn the two PeanutOS logo drawings into the icon set the OS needs.

Usage: make_logo_assets.py <color.png> <mono.png> <repo_root> <preview_dir>

Outputs (inside <repo_root>/system_files):
  usr/share/icons/hicolor/<N>x<N>/apps/peanutos-logo.png   color logo, all sizes
  usr/share/icons/hicolor/scalable/apps/peanutos-logo-symbolic.svg
                                                          one-color logo that KDE
                                                          recolors for light/dark
  usr/share/pixmaps/peanutos-logo.png                     color, 512 px
  usr/share/pixmaps/peanutos-logo-white.png               white, 512 px
  usr/share/pixmaps/system-logo-white.png                 white, replaces Bazzite's
  usr/share/plymouth/themes/spinner/watermark.png         boot screen logo
"""
import os
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw

SIZES = [16, 22, 24, 32, 48, 64, 96, 128, 256, 512]


def resize_rgba(img, size):
    """Resize with premultiplied alpha so edges don't get dark fringes."""
    return img.convert("RGBa").resize(size, Image.LANCZOS).convert("RGBA")


def square_canvas(img, margin=0.06):
    bbox = img.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    crop = img.crop(bbox)
    w, h = crop.size
    side = int(round(max(w, h) * (1 + margin)))
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(crop, ((side - w) // 2, (side - h) // 2), crop)
    return canvas


def mono_masks(path):
    """White body with the spots cut out, from the black-and-white drawing."""
    m = np.array(Image.open(path).convert("RGBA")).astype(np.int32)
    alpha = m[..., 3]
    lum = (m[..., 0] * 299 + m[..., 1] * 587 + m[..., 2] * 114) // 1000
    opaque = (alpha > 128).astype(np.uint8)
    ink = ((alpha > 128) & (lum < 128)).astype(np.uint8)

    # Whole peanut shape (outline included), filled solid.
    outer, _ = cv2.findContours(opaque * 255, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    outer = max(outer, key=cv2.contourArea)
    sil = np.zeros(alpha.shape, np.uint8)
    cv2.drawContours(sil, [outer], -1, 255, -1)

    # Dark pieces: the outline ring is the one with the biggest bounding box;
    # every other dark piece is a spot and becomes a hole.
    n, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    comps = [(i, stats[i, cv2.CC_STAT_WIDTH] * stats[i, cv2.CC_STAT_HEIGHT], stats[i, cv2.CC_STAT_AREA])
             for i in range(1, n)]
    ring = max(comps, key=lambda c: c[1])[0]
    spots = [c for c in comps if c[0] != ring and c[2] > 50]
    holes = np.isin(labels, [c[0] for c in spots])
    final = (sil > 0) & ~holes
    # Bold version for small sizes: shrink the spots so the shell lines get thicker.
    small_holes = cv2.erode(holes.astype(np.uint8) * 255,
                            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (28, 28)))
    bold = (sil > 0) & (small_holes == 0)
    ys, xs = np.where(sil > 0)
    bbox = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    return final.astype(np.uint8) * 255, bold.astype(np.uint8) * 255, bbox, len(spots)


def mask_to_svg_path(mask, bbox, pad_frac=0.06):
    x0, y0, x1, y1 = bbox
    crop = mask[y0:y1, x0:x1]
    h, w = crop.shape
    side = max(w, h) * (1 + pad_frac)
    ox, oy = (side - w) / 2, (side - h) / 2
    # Smooth the edges: upscale, blur, threshold, then trace.
    big = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    big = cv2.GaussianBlur(big, (0, 0), 1.5)
    big = ((big > 127) * 255).astype(np.uint8)
    contours, _ = cv2.findContours(big, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    parts = []
    for c in contours:
        if cv2.contourArea(c) < 40:
            continue
        c = cv2.approxPolyDP(c, 1.2, True).reshape(-1, 2)
        pts = [(x / 2 + ox, y / 2 + oy) for x, y in c]
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "Z"
        parts.append(d)
    return " ".join(parts), side


def symbolic_svg(path_d, side, color="#fcfcfc"):
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" '
        f'viewBox="0 0 {side:.1f} {side:.1f}">\n'
        '  <style type="text/css" id="current-color-scheme">'
        f'.ColorScheme-Text {{ color:{color}; }}</style>\n'
        f'  <path class="ColorScheme-Text" style="fill:currentColor" fill-rule="evenodd" d="{path_d}"/>\n'
        '</svg>\n'
    )


def render_svg(svg_text, size, out_png):
    tmp = out_png + ".svg"
    with open(tmp, "w") as f:
        f.write(svg_text)
    subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), "-o", out_png, tmp], check=True)
    os.remove(tmp)
    return Image.open(out_png).convert("RGBA")


def main():
    color_src, mono_src, repo, preview_dir = sys.argv[1:5]
    sf = os.path.join(repo, "system_files")
    os.makedirs(preview_dir, exist_ok=True)

    # --- Color logo -------------------------------------------------------
    color = square_canvas(Image.open(color_src).convert("RGBA"))
    for s in SIZES:
        d = os.path.join(sf, f"usr/share/icons/hicolor/{s}x{s}/apps")
        os.makedirs(d, exist_ok=True)
        resize_rgba(color, (s, s)).save(os.path.join(d, "peanutos-logo.png"))
    pix = os.path.join(sf, "usr/share/pixmaps")
    os.makedirs(pix, exist_ok=True)
    resize_rgba(color, (512, 512)).save(os.path.join(pix, "peanutos-logo.png"))

    # --- One-color logo (vector) ------------------------------------------
    mask, bold_mask, bbox, nspots = mono_masks(mono_src)
    detail_d, side = mask_to_svg_path(mask, bbox)
    path_d, _ = mask_to_svg_path(bold_mask, bbox)
    svg = symbolic_svg(path_d, side)
    sd = os.path.join(sf, "usr/share/icons/hicolor/scalable/apps")
    os.makedirs(sd, exist_ok=True)
    with open(os.path.join(sd, "peanutos-logo-symbolic.svg"), "w") as f:
        f.write(svg)
    white_svg = symbolic_svg(detail_d, side, "#ffffff")
    white = render_svg(white_svg, 512, os.path.join(pix, "peanutos-logo-white.png"))
    white.save(os.path.join(pix, "system-logo-white.png"))

    # --- Boot screen logo (color peanut, 180 px tall) ----------------------
    wm_dir = os.path.join(sf, "usr/share/plymouth/themes/spinner")
    os.makedirs(wm_dir, exist_ok=True)
    bb = color.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    tight = color.crop(bb)
    wm_h = 180
    wm = resize_rgba(tight, (round(tight.width * wm_h / tight.height), wm_h))
    wm.save(os.path.join(wm_dir, "watermark.png"))

    # --- Preview sheet ----------------------------------------------------
    W, H = 1200, 820
    sheet = Image.new("RGBA", (W, H), (245, 242, 236, 255))
    dr = ImageDraw.Draw(sheet)
    dr.text((30, 20), "PeanutOS logo set - preview", fill=(40, 30, 20, 255))

    # Color logo at every size.
    x = 30
    dr.text((30, 50), "Color logo: 16, 22, 24, 32, 48, 64, 128, 256 px", fill=(40, 30, 20, 255))
    for s in [16, 22, 24, 32, 48, 64, 128, 256]:
        ic = Image.open(os.path.join(sf, f"usr/share/icons/hicolor/{s}x{s}/apps/peanutos-logo.png"))
        sheet.alpha_composite(ic, (x, 75 + (256 - s) // 2))
        x += s + 24

    # Dark and light taskbars with the start button.
    def taskbar(y, bg, fg_hex, label):
        dr.text((30, y - 22), label, fill=(40, 30, 20, 255))
        dr.rectangle([30, y, W - 30, y + 48], fill=bg)
        xx = 42
        for s in [22, 24, 32]:
            sym = render_svg(symbolic_svg(path_d, side, fg_hex), s, os.path.join(preview_dir, f"_sym{s}.png"))
            sheet.alpha_composite(sym, (xx, y + (48 - s) // 2))
            xx += s + 26
        for s in [24, 32]:
            ic = Image.open(os.path.join(sf, f"usr/share/icons/hicolor/{s}x{s}/apps/peanutos-logo.png"))
            sheet.alpha_composite(ic, (xx, y + (48 - s) // 2))
            xx += s + 26
        dr.text((xx + 10, y + 17), "<- one-color at 22/24/32 px, then color at 24/32 px", fill=fg_hex)

    taskbar(380, (32, 34, 38, 255), "#fcfcfc", "Dark taskbar")
    taskbar(470, (239, 240, 241, 255), "#232629", "Light taskbar")

    # Boot screen mock (scaled to 1/3 of a 1920x1080 screen).
    dr.text((30, 548), "Boot screen (1920x1080 shown at 1/3 scale)", fill=(40, 30, 20, 255))
    boot = Image.new("RGBA", (640, 230), (0, 0, 0, 255))
    wm_small = resize_rgba(wm, (round(wm.width / 3), round(wm.height / 3)))
    boot.alpha_composite(wm_small, ((640 - wm_small.width) // 2, 230 - wm_small.height - 12))
    bd = ImageDraw.Draw(boot)
    bd.ellipse([310, 95, 330, 115], outline=(200, 200, 200, 255), width=2)
    sheet.alpha_composite(boot, (30, 572))

    # Big one-color version on dark, for reference.
    big = render_svg(symbolic_svg(detail_d, side, "#fcfcfc"), 200, os.path.join(preview_dir, "_big.png"))
    dark_tile = Image.new("RGBA", (240, 230), (32, 34, 38, 255))
    dark_tile.alpha_composite(big, (20, 15))
    sheet.alpha_composite(dark_tile, (700, 572))
    dr.text((700, 548), "One-color logo, large", fill=(40, 30, 20, 255))

    for f in os.listdir(preview_dir):
        if f.startswith("_"):
            os.remove(os.path.join(preview_dir, f))
    out = os.path.join(preview_dir, "PeanutOS logo preview.png")
    sheet.convert("RGB").save(out)
    print("spots cut out:", nspots, "| svg bytes:", len(svg), "| preview:", out)


if __name__ == "__main__":
    main()
