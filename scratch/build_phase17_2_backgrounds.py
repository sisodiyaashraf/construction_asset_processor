"""Phase 17.2 Part 1: Build 7 Seamless 2D Side-View Parallax Background Layers (3840x1080) & Previews 01-03."""

import hashlib
import json
import math
from pathlib import Path
from typing import List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V2_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v2"
BG_DIR = V2_ROOT / "backgrounds"
PREV_DIR = V2_ROOT / "previews"
META_DIR = V2_ROOT / "metadata"

for d in (BG_DIR, PREV_DIR, META_DIR):
    d.mkdir(parents=True, exist_ok=True)

W, H = 3840, 1080
INK = (28, 34, 42, 255)


def periodic_noise_range(x_start: int, x_end: int, period: int, freqs: List[Tuple[float, float, float]], base_y: float) -> np.ndarray:
    """Smooth periodic 1D profile evaluated over [x_start, x_end) with exact period W."""
    xs = np.arange(x_start, x_end, dtype=np.float32) / float(period)
    ys = np.full(x_end - x_start, base_y, dtype=np.float32)
    for mult, amp, phase in freqs:
        ys += amp * np.sin(2.0 * np.pi * mult * xs + phase)
    return ys


def add_paper_grain(rgba: np.ndarray, amp: float = 4.0, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = rgba.shape[:2]
    # Seamless tileable fine noise: 480 divides 3840 evenly (8x480 = 3840) -> zero wrap seam!
    tile = rng.normal(0.0, amp, size=(270, 480, 1)).astype(np.float32)
    rep_y = (h // 270) + 1
    rep_x = (w // 480) + 1
    tiled = np.tile(tile, (rep_y, rep_x, 1))[:h, :w]
    out = rgba.copy()
    fg = out[:, :, 3] > 0
    rgb = out[:, :, :3].astype(np.float32)
    rgb = np.where(fg[:, :, None], np.clip(rgb + tiled, 0, 255), rgb)
    out[:, :, :3] = rgb.astype(np.uint8)
    return out


def alpha_composite_full(dst: np.ndarray, src: np.ndarray) -> np.ndarray:
    sa = src[:, :, 3:4].astype(np.float32) / 255.0
    da = dst[:, :, 3:4].astype(np.float32) / 255.0
    oa = sa + da * (1.0 - sa)
    out_rgb = (src[:, :, :3].astype(np.float32) * sa + dst[:, :, :3].astype(np.float32) * da * (1.0 - sa)) / np.maximum(oa, 1e-5)
    out = np.empty_like(dst)
    out[:, :, :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(oa[:, :, 0] * 255.0, 0, 255).astype(np.uint8)
    return out


def draw_ortho_truss_crane(canvas: np.ndarray, x: int, base_y: int, mast_h: int, jib_r: int, jib_l: int, color_main, color_hi, ink_col, mast_w: int = 26) -> None:
    """Draw strictly flat 2D side-view tower crane (zero isometric/3/4 perspective)."""
    top_y = base_y - mast_h
    # Mast vertical columns & diagonal X-bracing
    cv2.rectangle(canvas, (x - mast_w // 2, top_y), (x + mast_w // 2, base_y), ink_col, thickness=2)
    step = mast_w
    for yy in range(top_y, base_y - step + 1, step):
        cv2.line(canvas, (x - mast_w // 2 + 2, yy), (x + mast_w // 2 - 2, yy + step), color_main, 2)
        cv2.line(canvas, (x + mast_w // 2 - 2, yy), (x - mast_w // 2 + 2, yy + step), color_main, 2)
        cv2.line(canvas, (x - mast_w // 2, yy), (x + mast_w // 2, yy), ink_col, 2)
    # Operator cab
    cv2.rectangle(canvas, (x + mast_w // 2, top_y + 12), (x + mast_w // 2 + 28, top_y + 44), color_hi, -1)
    cv2.rectangle(canvas, (x + mast_w // 2, top_y + 12), (x + mast_w // 2 + 28, top_y + 44), ink_col, 2)
    cv2.rectangle(canvas, (x + mast_w // 2 + 6, top_y + 16), (x + mast_w // 2 + 24, top_y + 30), (168, 206, 228, 255), -1)
    # Cathead apex
    apex_y = top_y - 54
    cv2.line(canvas, (x - mast_w // 2, top_y), (x, apex_y), color_main, 3)
    cv2.line(canvas, (x + mast_w // 2, top_y), (x, apex_y), color_main, 3)
    # Horizontal jib & counter-jib
    jib_y = top_y - 6
    jib_th = 20
    cv2.rectangle(canvas, (x - jib_l, jib_y - jib_th), (x + jib_r, jib_y), ink_col, 2)
    for xx in range(x - jib_l, x + jib_r - 20, 22):
        cv2.line(canvas, (xx, jib_y), (xx + 11, jib_y - jib_th), color_main, 2)
        cv2.line(canvas, (xx + 11, jib_y - jib_th), (xx + 22, jib_y), color_main, 2)
    # Tie rods
    cv2.line(canvas, (x, apex_y), (x + int(jib_r * 0.78), jib_y - jib_th), color_main, 2)
    cv2.line(canvas, (x, apex_y), (x - int(jib_l * 0.85), jib_y - jib_th), color_main, 2)
    # Counterweights
    cv2.rectangle(canvas, (x - jib_l + 6, jib_y + 2), (x - jib_l + 68, jib_y + 32), (105, 112, 122, 255), -1)
    cv2.rectangle(canvas, (x - jib_l + 6, jib_y + 2), (x - jib_l + 68, jib_y + 32), ink_col, 2)
    # Trolley & hook line
    tx = x + int(jib_r * 0.56)
    cv2.rectangle(canvas, (tx - 12, jib_y), (tx + 12, jib_y + 12), color_hi, -1)
    cv2.line(canvas, (tx - 4, jib_y + 12), (tx - 4, jib_y + 135), ink_col, 2)
    cv2.line(canvas, (tx + 4, jib_y + 12), (tx + 4, jib_y + 135), ink_col, 2)
    cv2.rectangle(canvas, (tx - 8, jib_y + 135), (tx + 8, jib_y + 150), color_hi, -1)


def wrap_draw(func, canvas: np.ndarray, x: int, *args, **kwargs):
    """Draw periodically across horizontal wrap seam if near 0 or W."""
    func(canvas, x, *args, **kwargs)
    if x < 550:
        func(canvas, x + W, *args, **kwargs)
    if x > W - 550:
        func(canvas, x - W, *args, **kwargs)


def build_layer_a() -> np.ndarray:
    """Layer A: Distant sky gradient + seamless illustrated clouds."""
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    top = np.array([124, 178, 224], dtype=np.float32)
    mid = np.array([186, 218, 240], dtype=np.float32)
    bot = np.array([232, 241, 248], dtype=np.float32)
    for y in range(H):
        if y < H * 0.55:
            t = y / (H * 0.55)
            col = (1.0 - t) * top + t * mid
        else:
            t = (y - H * 0.55) / (H * 0.45)
            col = (1.0 - t) * mid + t * bot
        arr[y, :, :3] = col.astype(np.uint8)
    arr[:, :, 3] = 255

    # Connected overlapping puffy 2D clouds with soft flat bottoms, wrapped seamlessly across x=0/W
    cloud_specs = [
        (210, 210, 1.15, 1.25), (650, 130, 0.72, 1.05), (1090, 235, 1.25, 1.35), (1710, 165, 1.05, 1.20),
        (2310, 220, 1.20, 1.30), (2910, 140, 0.80, 1.10), (3470, 200, 1.15, 1.25),
    ]
    cloud_layer = np.zeros((H, W, 4), dtype=np.uint8)
    def _draw_cloud(c, cx, cy, sc, wid):
        puffs = [(-90 * wid, 18, 48), (-42 * wid, -6, 60), (14 * wid, -18, 66), (70 * wid, -2, 54), (112 * wid, 20, 42)]
        base_b = int(cy + 42 * sc)
        x_left = int(cx - 90 * wid * sc)
        x_right = int(cx + 112 * wid * sc)
        # Soft cool belly + unified flat-ish cloud base so puffs merge into one silhouette
        cv2.rectangle(c, (x_left, int(cy + 6 * sc)), (x_right, base_b + 6), (206, 222, 238, 170), -1)
        for dx, dy, r in puffs:
            cv2.circle(c, (int(cx + dx * sc), int(cy + (dy + 10) * sc)), int(r * sc), (206, 222, 238, 170), -1)
        cv2.rectangle(c, (x_left + 4, int(cy + 2 * sc)), (x_right - 4, base_b - 2), (249, 252, 255, 222), -1)
        for dx, dy, r in puffs:
            cv2.circle(c, (int(cx + dx * sc), int(cy + dy * sc)), int((r - 5) * sc), (249, 252, 255, 222), -1)

    for cx, cy, sc, wid in cloud_specs:
        wrap_draw(_draw_cloud, cloud_layer, cx, cy, sc, wid)
    # Periodic horizontal padding before GaussianBlur so wrap seam MAE == 0.0
    pad_c = 24
    padded = np.hstack([cloud_layer[:, -pad_c:], cloud_layer, cloud_layer[:, :pad_c]])
    padded = cv2.GaussianBlur(padded, (15, 15), 0)
    cloud_layer = padded[:, pad_c:-pad_c]
    return alpha_composite_full(arr, cloud_layer)


def build_layer_b() -> np.ndarray:
    """Layer B: Distant layered mountains & rolling hills (strictly seamless horizontal profiles)."""
    pad = 24
    pw = W + 2 * pad
    arr = np.zeros((H, pw, 4), dtype=np.uint8)
    xs = np.arange(pw, dtype=np.int32)
    far_y = periodic_noise_range(-pad, W + pad, W, [(2, 72, 0.4), (5, 42, 1.3), (11, 16, 2.7), (19, 6, 0.8)], base_y=520)
    pts_far = np.vstack([np.column_stack([xs, far_y.astype(np.int32)]), [[pw - 1, H - 1], [0, H - 1]]])
    cv2.fillPoly(arr, [pts_far], (148, 174, 198, 255))

    mid_y = periodic_noise_range(-pad, W + pad, W, [(3, 52, 2.1), (7, 28, 0.7), (13, 12, 1.4)], base_y=645)
    pts_mid = np.vstack([np.column_stack([xs, mid_y.astype(np.int32)]), [[pw - 1, H - 1], [0, H - 1]]])
    cv2.fillPoly(arr, [pts_mid], (124, 148, 168, 255))
    cv2.polylines(arr, [np.column_stack([xs, mid_y.astype(np.int32)])], False, (98, 120, 140, 255), 2)
    return add_paper_grain(arr[:, pad:-pad], amp=3.0, seed=11)


def build_layer_c() -> np.ndarray:
    """Layer C: Far industrial skyline (factories, silos, truss pylons, stacks — pure flat 2D side silhouette)."""
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    base_y = 890
    fill_far = (106, 124, 142, 255)
    fill_mid = (94, 110, 126, 255)
    edge_col = (76, 90, 104, 255)

    # Low skyline blocks placed across 0..3840
    buildings = [
        (80, 180, 170, "saw"), (280, 140, 130, "silo"), (470, 240, 125, "flat"),
        (760, 210, 195, "stack_plant"), (1030, 160, 145, "saw"), (1250, 220, 160, "flat"),
        (1530, 190, 210, "tower"), (1790, 250, 135, "saw"), (2100, 145, 175, "silo"),
        (2310, 230, 165, "stack_plant"), (2610, 185, 140, "flat"), (2850, 220, 190, "saw"),
        (3130, 155, 155, "silo"), (3340, 240, 175, "stack_plant"), (3620, 170, 150, "flat"),
    ]
    def _draw_bldg(c, bx, bw, bh, kind):
        y0 = base_y - bh
        if kind == "saw":
            cv2.rectangle(c, (bx, y0 + 28), (bx + bw, base_y), fill_far, -1)
            n_teeth = max(2, bw // 48)
            tw = bw / n_teeth
            for t in range(n_teeth):
                x0_t = int(bx + t * tw)
                x1_t = int(bx + (t + 1) * tw)
                tri = np.array([[x0_t, y0 + 28], [x0_t + 8, y0], [x1_t, y0 + 28]], dtype=np.int32)
                cv2.fillPoly(c, [tri], fill_mid)
        elif kind == "silo":
            n_s = 3
            sw = (bw - 12) // n_s
            for s in range(n_s):
                sx = bx + s * (sw + 4)
                cv2.rectangle(c, (sx, y0 + 18), (sx + sw, base_y), fill_far, -1)
                cv2.ellipse(c, (sx + sw // 2, y0 + 18), (sw // 2, 14), 0, 180, 360, fill_mid, -1)
        elif kind == "stack_plant":
            cv2.rectangle(c, (bx, y0 + 55), (bx + bw, base_y), fill_far, -1)
            for cx_s in (bx + 28, bx + 68):
                cv2.rectangle(c, (cx_s, y0 - 45), (cx_s + 16, y0 + 55), fill_mid, -1)
        else:
            cv2.rectangle(c, (bx, y0), (bx + bw, base_y), fill_far, -1)
            cv2.rectangle(c, (bx + 18, y0 - 22), (bx + bw - 18, y0), fill_mid, -1)
        # Water fill bottom anchor
        cv2.rectangle(c, (0, base_y), (W, H), fill_far, -1)

    for bx, bw, bh, kind in buildings:
        wrap_draw(_draw_bldg, arr, bx, bw, bh, kind)

    # Smooth atmospheric haze bottom fade
    return add_paper_grain(arr, amp=3.0, seed=21)


def build_layer_d() -> np.ndarray:
    """Layer D: Distant construction-site buildings & cranes (orthographic yellow/amber tower cranes & concrete cores)."""
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    base_y = 890
    crane_col = (206, 152, 58, 255)
    crane_hi = (232, 178, 76, 255)
    crane_ink = (72, 82, 94, 255)

    # Multi-story open reinforced-concrete cores under construction (strict flat 2D elevation)
    cores = [(520, 260, 250), (1680, 310, 285), (2940, 240, 230)]
    def _draw_core(c, x, cw, ch):
        y0 = base_y - ch
        cv2.rectangle(c, (x, y0), (x + cw, base_y), (118, 126, 136, 255), -1)
        cv2.rectangle(c, (x, y0), (x + cw, base_y), crane_ink, 2)
        floors = ch // 48
        for f in range(floors):
            fy = y0 + f * 48
            cv2.rectangle(c, (x + 12, fy + 10), (x + cw - 12, fy + 38), (156, 178, 200, 0), -1)
            # Clear open sky inside unfinished floor bays so parallax shows Layer A/B/C behind!
            cols_bay = max(2, cw // 65)
            bw_i = (cw - 24 - (cols_bay - 1) * 12) // cols_bay
            for b in range(cols_bay):
                bx_i = x + 12 + b * (bw_i + 12)
                c[fy + 12 : fy + 40, bx_i : bx_i + bw_i] = 0
                cv2.rectangle(c, (bx_i, fy + 12), (bx_i + bw_i, fy + 40), crane_ink, 2)

    for x, cw, ch in cores:
        wrap_draw(_draw_core, arr, x, cw, ch)

    cranes = [(380, 445, 290, 110), (1520, 495, 320, 120), (2720, 420, 270, 100), (3540, 470, 300, 115)]
    for cx, mh, jr, jl in cranes:
        wrap_draw(draw_ortho_truss_crane, arr, cx, base_y, mh, jr, jl, crane_col, crane_hi, crane_ink, 22)

    return arr


def build_layer_e() -> np.ndarray:
    """Layer E: Middle-distance industrial warehouses, batching silos & steel gantries (strict flat 2D side elevation)."""
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    base_y = 890
    steel_wall = (128, 138, 148, 255)
    steel_dark = (88, 96, 106, 255)
    roof_col = (72, 82, 92, 255)
    warm_trim = (218, 152, 46, 255)

    def _draw_warehouse(c, x, bw, bh, accent):
        y0 = base_y - bh
        cv2.rectangle(c, (x, y0 + 22), (x + bw, base_y), steel_wall, -1)
        # Corrugated vertical siding ribs
        for sx in range(x + 12, x + bw - 8, 16):
            cv2.line(c, (sx, y0 + 24), (sx, base_y), (112, 122, 132, 255), 2)
        # Flat gabled or industrial pitched fascia (pure side view)
        cv2.rectangle(c, (x - 8, y0), (x + bw + 8, y0 + 24), roof_col, -1)
        cv2.rectangle(c, (x - 8, y0), (x + bw + 8, y0 + 24), INK, 2)
        cv2.rectangle(c, (x, y0 + 24), (x + bw, y0 + 36), accent, -1)
        # Roll-up industrial bays & upper clerestory windows
        n_bays = max(2, bw // 125)
        for b in range(n_bays):
            bx = x + 28 + b * ((bw - 40) // n_bays)
            cv2.rectangle(c, (bx, base_y - 96), (bx + 76, base_y), (74, 82, 90, 255), -1)
            for ry in range(base_y - 84, base_y, 12):
                cv2.line(c, (bx + 3, ry), (bx + 73, ry), (56, 62, 70, 255), 2)
            cv2.rectangle(c, (bx, base_y - 96), (bx + 76, base_y), INK, 2)
            cv2.rectangle(c, (bx, y0 + 48), (bx + 76, y0 + 74), (144, 178, 202, 255), -1)
            cv2.rectangle(c, (bx, y0 + 48), (bx + 76, y0 + 74), INK, 2)
        cv2.rectangle(c, (x, y0 + 24), (x + bw, base_y), INK, 2)

    def _draw_batch_silos(c, x):
        # Twin vertical concrete batching silos + truss conveyor bridge
        for idx in range(2):
            sx = x + idx * 96
            cv2.rectangle(c, (sx, base_y - 255), (sx + 74, base_y - 50), (168, 174, 180, 255), -1)
            cv2.rectangle(c, (sx, base_y - 255), (sx + 74, base_y - 50), INK, 2)
            # Support steel legs
            cv2.line(c, (sx + 8, base_y - 50), (sx + 8, base_y), steel_dark, 6)
            cv2.line(c, (sx + 66, base_y - 50), (sx + 66, base_y), steel_dark, 6)
            # Conical hopper base
            tri = np.array([[sx, base_y - 50], [sx + 74, base_y - 50], [sx + 48, base_y - 18], [sx + 26, base_y - 18]], dtype=np.int32)
            cv2.fillPoly(c, [tri], (138, 144, 152, 255))
            cv2.polylines(c, [tri], True, INK, 2)
            # Top safety rail
            cv2.rectangle(c, (sx, base_y - 275), (sx + 74, base_y - 255), warm_trim, 2)

    for wx, ww, wh, acc in [(140, 390, 195, warm_trim), (1120, 440, 215, (72, 130, 172, 255)), (2140, 370, 185, warm_trim), (3180, 420, 205, warm_trim)]:
        wrap_draw(_draw_warehouse, arr, wx, ww, wh, acc)
    for sx in (760, 1820, 2760):
        wrap_draw(_draw_batch_silos, arr, sx)
    return add_paper_grain(arr, amp=3.5, seed=31)


def build_layer_f() -> np.ndarray:
    """Layer F: Near-distance construction site environment (orthographic perimeter fence, flat site containers, utility poles)."""
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    base_y = 890

    # Continuous horizontal utility poles & wrapped sagging overhead power cables (seamless at 0 & W!)
    pole_xs = [160, 800, 1440, 2080, 2720, 3360]  # evenly spaced divisor of 3840 (640 px span!)
    span = 640
    for px in pole_xs:
        cv2.rectangle(arr, (px - 7, base_y - 310), (px + 7, base_y), (116, 92, 68, 255), -1)
        cv2.rectangle(arr, (px - 7, base_y - 310), (px + 7, base_y), INK, 2)
        cv2.rectangle(arr, (px - 28, base_y - 288), (px + 28, base_y - 280), (92, 74, 54, 255), -1)
    # Periodic sagging catenary cables across all 6 spans (wraps seamlessly from 3360 to 3840+160!)
    for i in range(len(pole_xs)):
        x_start = pole_xs[i]
        for wire_dx in (-22, 22):
            pts = []
            for k in range(33):
                t = k / 32.0
                wx = int(round(x_start + wire_dx + t * span)) % W
                sag = 26.0 * math.sin(math.pi * t)
                wy = int(round(base_y - 284 + sag))
                pts.append((wx, wy))
            for k in range(len(pts) - 1):
                if abs(pts[k + 1][0] - pts[k][0]) < span:
                    cv2.line(arr, pts[k], pts[k + 1], (52, 58, 68, 220), 2)

    # Side-view stacked shipping containers & office trailers (90 deg flat side elevation!)
    def _draw_container(c, x, w_c, h_c, y_off, col_main, col_rib):
        y1 = base_y - y_off
        y0 = y1 - h_c
        cv2.rectangle(c, (x, y0), (x + w_c, y1), col_main, -1)
        for rx in range(x + 12, x + w_c - 6, 14):
            cv2.line(c, (rx, y0 + 6), (rx, y1 - 6), col_rib, 4)
        cv2.rectangle(c, (x, y0), (x + w_c, y1), INK, 2)
        cv2.rectangle(c, (x + 4, y0 + 4), (x + w_c - 4, y1 - 4), col_rib, 2)

    wrap_draw(_draw_container, arr, 340, 310, 108, 0, (48, 108, 152, 255), (36, 84, 120, 255))
    wrap_draw(_draw_container, arr, 340, 310, 108, 108, (224, 134, 42, 255), (186, 106, 28, 255))
    wrap_draw(_draw_container, arr, 1620, 320, 108, 0, (222, 226, 232, 255), (188, 194, 202, 255))
    # Office trailer window + door
    cv2.rectangle(arr, (1655, base_y - 80), (1725, base_y - 36), (138, 178, 204, 255), -1)
    cv2.rectangle(arr, (1655, base_y - 80), (1725, base_y - 36), INK, 2)
    cv2.rectangle(arr, (1845, base_y - 90), (1895, base_y), (122, 132, 144, 255), -1)
    cv2.rectangle(arr, (1845, base_y - 90), (1895, base_y), INK, 2)

    # Low continuous site safety fence along perimeter (evenly spaced & seamless at x=0/W)
    fence_y0, fence_y1 = base_y - 68, base_y
    for fx in range(80, W, 160):
        cv2.rectangle(arr, (fx, fence_y0), (fx + 8, fence_y1), (108, 116, 126, 255), -1)
        cv2.rectangle(arr, (fx, fence_y0), (fx + 8, fence_y1), INK, 1)
    cv2.line(arr, (0, fence_y0 + 8), (W - 1, fence_y0 + 8), (226, 166, 46, 255), 5)
    cv2.line(arr, (0, fence_y0 + 34), (W - 1, fence_y0 + 34), (226, 166, 46, 255), 4)
    return add_paper_grain(arr, amp=3.0, seed=41)


def build_layer_g() -> np.ndarray:
    """Layer G: Separate ground horizon transition band (grass berm, compacted gravel shoulder & clean flat road/soil lip)."""
    pad = 24
    pw = W + 2 * pad
    arr = np.zeros((H, pw, 4), dtype=np.uint8)
    xs = np.arange(pw, dtype=np.int32)
    berm_y = periodic_noise_range(-pad, W + pad, W, [(4, 8, 0.2), (11, 4, 1.5), (27, 2.5, 0.9)], base_y=874)
    pts = np.vstack([np.column_stack([xs, berm_y.astype(np.int32)]), [[pw - 1, H - 1], [0, H - 1]]])
    cv2.fillPoly(arr, [pts], (122, 102, 74, 255))
    cv2.polylines(arr, [np.column_stack([xs, berm_y.astype(np.int32)])], False, (52, 46, 36, 255), 2)

    cv2.rectangle(arr, (0, 890), (pw, 955), (138, 132, 122, 255), -1)
    cv2.line(arr, (0, 890), (pw - 1, 890), (48, 44, 38, 255), 3)
    cv2.rectangle(arr, (0, 955), (pw, H), (104, 82, 58, 255), -1)
    cv2.line(arr, (0, 955), (pw - 1, 955), (42, 36, 28, 255), 2)

    rng = np.random.default_rng(55)
    for _ in range(180):
        gx = int(rng.integers(40, W - 40)) + pad
        gy = int(rng.integers(896, 948))
        gr = int(rng.integers(3, 8))
        v = int(rng.integers(95, 162))
        col = (v, v - 4, v - 10, 255)
        cv2.ellipse(arr, (gx, gy), (gr + 2, gr), 0, 0, 360, col, -1)
        cv2.ellipse(arr, (gx, gy), (gr + 2, gr), 0, 0, 360, (54, 52, 48, 255), 1)
    for _ in range(95):
        tx = int(rng.integers(30, W - 30)) + pad
        ty = int(berm_y[tx])
        cv2.line(arr, (tx, ty), (tx - 5, ty - 14), (78, 114, 58, 255), 2)
        cv2.line(arr, (tx, ty), (tx + 4, ty - 16), (92, 132, 66, 255), 2)
    return add_paper_grain(arr[:, pad:-pad], amp=4.0, seed=51)


def seam_mae(arr: np.ndarray) -> float:
    return round(float(np.mean(np.abs(arr[:, 0, :].astype(np.float32) - arr[:, -1, :].astype(np.float32)))), 3)


def main():
    layers = [
        ("bg_layer_a_sky_atmosphere.png", "A: Distant sky and atmospheric layer", build_layer_a()),
        ("bg_layer_b_distant_hills_mountains.png", "B: Distant hills and mountains", build_layer_b()),
        ("bg_layer_c_far_industrial_skyline.png", "C: Far industrial skyline", build_layer_c()),
        ("bg_layer_d_distant_buildings_and_cranes.png", "D: Distant construction-site buildings and cranes", build_layer_d()),
        ("bg_layer_e_midground_industrial_structures.png", "E: Middle-distance industrial structures", build_layer_e()),
        ("bg_layer_f_near_construction_environment.png", "F: Near-distance construction-site environment", build_layer_f()),
        ("bg_layer_g_ground_horizon_transition.png", "G: Separate ground horizon transition", build_layer_g()),
    ]

    bg_meta = []
    comp_abc = None
    comp_all = None

    for idx, (fname, desc, arr) in enumerate(layers):
        p = BG_DIR / fname
        Image.fromarray(arr, mode="RGBA" if fname != "bg_layer_a_sky_atmosphere.png" else "RGBA").save(str(p))
        mae = seam_mae(arr)
        bg_meta.append({
            "filename": fname,
            "layer": desc,
            "width": int(W),
            "height": int(H),
            "mode": "RGBA",
            "wrap_seam_mae": mae,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
        })
        if comp_all is None:
            comp_all = arr.copy()
        else:
            comp_all = alpha_composite_full(comp_all, arr)
        if idx == 2:
            comp_abc = comp_all.copy()

    # Preview 01: Full distant landscape (A + B + C stacked + individual strip thumbnails)
    crop_abc = np.array(Image.fromarray(comp_abc[:, :, :3]).resize((1920, 540), Image.Resampling.LANCZOS))
    im1 = Image.fromarray(crop_abc)
    ImageDraw.Draw(im1).text((18, 14), "PREVIEW 01 - FULL DISTANT LANDSCAPE (LAYERS A SKY + B MOUNTAINS + C FAR INDUSTRIAL SKYLINE)", fill=(25, 35, 50))
    im1.save(str(PREV_DIR / "prev_01_full_distant_landscape.png"))

    # Preview 02: Complete parallax layer composition (all 7 individual layers stacked vertically as a strip inspector)
    strip_w, strip_h = 1280, 180
    stack = np.full((36 + 7 * (strip_h + 24), strip_w, 3), (22, 26, 34), dtype=np.uint8)
    im2 = Image.fromarray(stack)
    d2 = ImageDraw.Draw(im2)
    d2.text((14, 10), "PREVIEW 02 - ALL 7 INDEPENDENT SEAMLESS PARALLAX LAYERS (3840x1080 EACH)", fill=(255, 220, 120))
    for i, (fname, desc, arr) in enumerate(layers):
        y0 = 36 + i * (strip_h + 24)
        # Composite onto dark slate so transparent sky is visible cleanly
        bg_c = np.full((H, W, 3), (32, 38, 48), dtype=np.float32)
        sa = arr[:, :, 3:4].astype(np.float32) / 255.0
        vis = np.clip(sa * arr[:, :, :3].astype(np.float32) + (1.0 - sa) * bg_c, 0, 255).astype(np.uint8)
        sm = np.array(Image.fromarray(vis).resize((strip_w, strip_h), Image.Resampling.LANCZOS))
        im2.paste(Image.fromarray(sm), (0, y0))
        d2.text((10, y0 + strip_h + 3), f"{desc} | {fname} | Wrap Seam MAE = {bg_meta[i]['wrap_seam_mae']}", fill=(200, 230, 255))
    im2.save(str(PREV_DIR / "prev_02_complete_parallax_layer_composition.png"))

    # Preview 03: Industrial construction-site background (Full A..G composited 2x-wrapped test width!)
    sm_all = np.array(Image.fromarray(comp_all[:, :, :3]).resize((2400, 675), Image.Resampling.LANCZOS))
    im3 = Image.fromarray(sm_all)
    ImageDraw.Draw(im3).text((20, 16), "PREVIEW 03 - COMPLETE INDUSTRIAL CONSTRUCTION-SITE BACKGROUND (LAYERS A..G COMPOSITED)", fill=(24, 34, 48))
    im3.save(str(PREV_DIR / "prev_03_industrial_construction_site_background.png"))

    (META_DIR / "parallax_backgrounds_manifest.json").write_text(json.dumps({"layers": bg_meta}, indent=2), encoding="utf-8")
    print("Generated 7 parallax layers + Previews 01-03:")
    for b in bg_meta:
        print(f"  {b['filename']} -> Wrap MAE = {b['wrap_seam_mae']}")


if __name__ == "__main__":
    main()
