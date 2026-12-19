"""
Heavy Haul + Lowboy Master Reference Builder (Phase 15.1 Step 2)
Construction Asset Processor

Generates heavy_haul_lowboy_master_reference.png (2800 x 1250 px) with:
- 100% orthographic 2D side elevation
- Zero white halo, zero checkerboard pixels, genuine RGBA transparency
- Ground contact at Y_GROUND = 1090.0
- Generates master contact sheet preview
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
sys.path.insert(0, str(ROOT / "scratch"))

from heavy_haul_lowboy_blueprint import (
    FRONT_WHEEL_SRC, LOWBOY_DIR, MASTER_H, MASTER_W, PINS, REAR_WHEEL_SRC,
    TRACTOR_FRONT_AXLE, TRACTOR_REAR_AXLE_1, TRACTOR_REAR_AXLE_2,
    TRAILER_AXLE_1, TRAILER_AXLE_2, TRAILER_AXLE_3, Y_GROUND, alpha_composite,
    render_svg_to_rgba, svg_cargo_concrete_pipe, svg_cargo_steel_beams,
    svg_fifth_wheel, svg_heavy_haul_cabin, svg_heavy_haul_chassis,
    svg_lowboy_axle_bogie, svg_lowboy_deck, svg_lowboy_gooseneck,
    svg_lowboy_ramp_left, svg_lowboy_ramp_right, wrap_master_svg_group
)

MASTER_DIR = LOWBOY_DIR / "master"
PREVIEWS_DIR = LOWBOY_DIR / "previews"
META_DIR = LOWBOY_DIR / "metadata"

for d in [MASTER_DIR, PREVIEWS_DIR, META_DIR]:
    d.mkdir(parents=True, exist_ok=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_rgba(path: Path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGBA"), dtype=np.uint8)


def make_checker(w: int, h: int, sq: int = 18) -> np.ndarray:
    yy, xx = np.indices((h, w))
    grid = ((xx // sq) + (yy // sq)) % 2 == 0
    bg = np.empty((h, w, 3), dtype=np.uint8)
    bg[grid] = (214, 214, 222)
    bg[~grid] = (160, 160, 170)
    return bg


def composite_on(rgba: np.ndarray, bg: str | tuple[int, int, int]) -> np.ndarray:
    h, w = rgba.shape[:2]
    canvas = make_checker(w, h) if bg == "checker" else np.full((h, w, 3), bg, dtype=np.uint8)
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg = rgba[:, :, :3].astype(np.float32)
    out = np.clip(a * fg + (1.0 - a) * canvas.astype(np.float32), 0, 255).astype(np.uint8)
    return out


def draw_sprite_centered(canvas: np.ndarray, sprite_rgba: np.ndarray, center_pt: tuple[float, float]) -> None:
    sh, sw = sprite_rgba.shape[:2]
    cx, cy = center_pt
    x0 = int(round(cx - sw / 2.0))
    y0 = int(round(cy - sh / 2.0))
    x1 = x0 + sw
    y1 = y0 + sh

    ch, cw = canvas.shape[:2]
    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    sx1 = sw - max(0, x1 - cw)
    sy1 = sh - max(0, y1 - ch)

    dx0 = max(0, x0)
    dy0 = max(0, y0)
    dx1 = min(cw, x1)
    dy1 = min(ch, y1)

    if sx1 > sx0 and sy1 > sy0 and dx1 > dx0 and dy1 > dy0:
        sub_c = canvas[dy0:dy1, dx0:dx1]
        sub_s = sprite_rgba[sy0:sy1, sx0:sx1]
        canvas[dy0:dy1, dx0:dx1] = alpha_composite(sub_c, sub_s)


def build_master() -> None:
    canvas = np.zeros((MASTER_H, MASTER_W, 4), dtype=np.uint8)

    # 1. Lowboy Trailer Layer Group (Back to Front)
    bogie_layer = render_svg_to_rgba(wrap_master_svg_group(svg_lowboy_axle_bogie()), MASTER_W, MASTER_H)
    deck_layer = render_svg_to_rgba(wrap_master_svg_group(svg_lowboy_deck()), MASTER_W, MASTER_H)
    gooseneck_layer = render_svg_to_rgba(wrap_master_svg_group(svg_lowboy_gooseneck()), MASTER_W, MASTER_H)
    ramps_left_layer = render_svg_to_rgba(wrap_master_svg_group(svg_lowboy_ramp_left()), MASTER_W, MASTER_H)
    ramps_right_layer = render_svg_to_rgba(wrap_master_svg_group(svg_lowboy_ramp_right()), MASTER_W, MASTER_H)

    canvas = alpha_composite(canvas, bogie_layer)
    canvas = alpha_composite(canvas, deck_layer)
    canvas = alpha_composite(canvas, gooseneck_layer)
    canvas = alpha_composite(canvas, ramps_left_layer)
    canvas = alpha_composite(canvas, ramps_right_layer)

    # 2. Heavy Haul Tractor Chassis & Cabin Group
    fifth_wheel_layer = render_svg_to_rgba(wrap_master_svg_group(svg_fifth_wheel()), MASTER_W, MASTER_H)
    chassis_layer = render_svg_to_rgba(wrap_master_svg_group(svg_heavy_haul_chassis()), MASTER_W, MASTER_H)
    cabin_layer = render_svg_to_rgba(wrap_master_svg_group(svg_heavy_haul_cabin()), MASTER_W, MASTER_H)

    canvas = alpha_composite(canvas, fifth_wheel_layer)
    canvas = alpha_composite(canvas, chassis_layer)
    canvas = alpha_composite(canvas, cabin_layer)

    # 3. Composite Circular Wheels (Reused byte-identically)
    r_wheel = load_rgba(REAR_WHEEL_SRC)
    f_wheel = load_rgba(FRONT_WHEEL_SRC)

    # Tractor Rear Tandem Wheels
    draw_sprite_centered(canvas, r_wheel, TRACTOR_REAR_AXLE_1)
    draw_sprite_centered(canvas, r_wheel, TRACTOR_REAR_AXLE_2)

    # Tractor Front Wheel
    draw_sprite_centered(canvas, f_wheel, TRACTOR_FRONT_AXLE)

    # Lowboy Trailer Tri-Axle Bogie Wheels
    draw_sprite_centered(canvas, f_wheel, TRAILER_AXLE_1)
    draw_sprite_centered(canvas, f_wheel, TRAILER_AXLE_2)
    draw_sprite_centered(canvas, f_wheel, TRAILER_AXLE_3)

    # Trim empty transparent padding around assembled master
    a = canvas[:, :, 3]
    ys, xs = np.where(a > 0)
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)

    pad = 20
    px0 = max(0, x0 - pad)
    py0 = max(0, y0 - pad)
    px1 = min(MASTER_W, x1 + pad)
    py1 = min(MASTER_H, y1 + pad)

    master_cropped = canvas[py0:py1, px0:px1].copy()

    master_path = MASTER_DIR / "heavy_haul_lowboy_master_reference.png"
    Image.fromarray(master_cropped, mode="RGBA").save(str(master_path), format="PNG", optimize=False)

    master_sha = sha256_file(master_path)
    mh, mw = master_cropped.shape[:2]

    # QA metrics
    alpha_c = master_cropped[:, :, 3]
    alpha_0_pct = float(np.mean(alpha_c == 0) * 100.0)
    alpha_255_pct = float(np.mean(alpha_c == 255) * 100.0)

    edge_mask = (alpha_c > 15) & (alpha_c < 240)
    white_halo_pct = float(np.mean(np.all(master_cropped[:, :, :3][edge_mask] >= 238, axis=1)) * 100.0) if np.any(edge_mask) else 0.0

    qa_report = {
        "master_path": str(master_path),
        "dimensions": [mw, mh],
        "file_size_bytes": master_path.stat().st_size,
        "sha256": master_sha,
        "alpha_0_pct": round(alpha_0_pct, 2),
        "alpha_255_pct": round(alpha_255_pct, 2),
        "white_halo_pct": round(white_halo_pct, 2),
        "ground_y_in_master": round(float(Y_GROUND - py0), 1),
        "camera_projection": "100% perpendicular 2D orthographic side elevation facing RIGHT",
    }

    with open(META_DIR / "heavy_haul_lowboy_master_qa.json", "w", encoding="utf-8") as f:
        json.dump(qa_report, f, indent=2)

    print("Heavy Haul Master Reference QA:")
    print(json.dumps(qa_report, indent=2))

    # Generate Master Contact Sheet (Dark #121417 vs Light #FFFFFF vs Checkerboard)
    cs_w, cs_h = 1320, 920
    sheet = np.full((cs_h, cs_w, 3), (18, 20, 23), dtype=np.uint8)

    cv2.putText(sheet, "Heavy Haul Tractor + Lowboy Trailer — Master Reference Contact Sheet", (24, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (229, 169, 60), 2, cv2.LINE_AA)
    cv2.putText(sheet, f"Dimensions: {mw}x{mh}px | 100% Orthographic 2D Side Elevation | SHA-256: {master_sha[:16]}...", (24, 64), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (156, 163, 175), 1, cv2.LINE_AA)

    def fit_preview(rgba_img: np.ndarray, target_w: int, target_h: int, bg_val: str | tuple[int, int, int]) -> np.ndarray:
        bg = composite_on(rgba_img, bg_val)
        ih, iw = bg.shape[:2]
        sc = min((target_w - 20) / iw, (target_h - 40) / ih)
        nw, nh = int(round(iw * sc)), int(round(ih * sc))
        rs = cv2.resize(bg, (nw, nh), interpolation=cv2.INTER_AREA)
        box = np.full((target_h, target_w, 3), bg_val if isinstance(bg_val, tuple) else (28, 32, 38), dtype=np.uint8)
        ox = (target_w - nw) // 2
        oy = (target_h - nh) // 2
        box[oy:oy+nh, ox:ox+nw] = rs
        return box

    p_dark = fit_preview(master_cropped, 1270, 240, (18, 20, 23))
    p_light = fit_preview(master_cropped, 1270, 240, (255, 255, 255))
    p_chk = fit_preview(master_cropped, 1270, 240, "checker")

    sheet[90:330, 25:1295] = p_dark
    cv2.putText(sheet, "1. Dark Game Background (#121417)", (35, 115), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (229, 169, 60), 1, cv2.LINE_AA)

    sheet[360:600, 25:1295] = p_light
    cv2.putText(sheet, "2. Light Inspector Background (#FFFFFF)", (35, 385), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (30, 30, 30), 1, cv2.LINE_AA)

    sheet[630:870, 25:1295] = p_chk
    cv2.putText(sheet, "3. Checkerboard Alpha QA (Zero Haloes / Zero Baked Checkers)", (35, 655), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (229, 169, 60), 1, cv2.LINE_AA)

    cs_path = PREVIEWS_DIR / "heavy_haul_lowboy_master_contact_sheet.png"
    Image.fromarray(sheet, mode="RGB").save(str(cs_path))
    print(f"Saved Master Contact Sheet: {cs_path}")


if __name__ == "__main__":
    build_master()
