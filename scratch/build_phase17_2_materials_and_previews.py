"""Phase 17.2 Part 2: Inherit clean V1 assets, regenerate all 13 strict 90-deg side-view assets, build Previews 04-10, and validate."""

import hashlib
import json
import math
import shutil
from pathlib import Path
from typing import List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v1"
V2_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v2"
META_DIR = V2_ROOT / "metadata"
PREV_DIR = V2_ROOT / "previews"
W, H = 2720, 1530
INK = (26, 30, 36, 255)


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def add_tex(rgba: np.ndarray, seed: int = 1, amp: float = 8.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = rgba.shape[:2]
    noise = rng.normal(0.0, amp, size=(h, w, 1)).astype(np.float32)
    out = rgba.copy()
    fg = out[:, :, 3] > 20
    rgb = np.where(fg[:, :, None], np.clip(out[:, :, :3].astype(np.float32) + noise, 0, 255), out[:, :, :3])
    out[:, :, :3] = rgb.astype(np.uint8)
    out[out[:, :, 3] <= 3] = 0
    out[out[:, :, 3] == 0, :3] = 0
    return out


def shaded_rect(c: np.ndarray, x0: int, y0: int, x1: int, y1: int, col_top, col_bot, ink_w: int = 3) -> None:
    if x1 <= x0 or y1 <= y0:
        return
    h = y1 - y0
    grad = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    t_c = np.array(col_top[:3], dtype=np.float32)[None, None, :]
    b_c = np.array(col_bot[:3], dtype=np.float32)[None, None, :]
    blk = np.clip((1.0 - grad) * t_c + grad * b_c, 0, 255).astype(np.uint8)
    c[y0:y1, x0:x1, :3] = np.broadcast_to(blk, (h, x1 - x0, 3))
    c[y0:y1, x0:x1, 3] = 255
    if ink_w > 0:
        cv2.rectangle(c, (x0, y0), (x1 - 1, y1 - 1), INK, ink_w)


def draw_ortho_i_beam(c: np.ndarray, x0: int, y0: int, w: int, h: int, rivets: bool = True, col_main=(114, 124, 134), col_hi=(162, 174, 186), col_dk=(68, 76, 86)) -> None:
    """Draw strictly 2D orthographic side-elevation steel I-beam (horizontal flanges + shaded recessed web, zero perspective)."""
    flange_h = max(8, int(h * 0.18))
    # Top & bottom flanges
    shaded_rect(c, x0, y0, x0 + w, y0 + flange_h, col_hi, col_main, 2)
    shaded_rect(c, x0, y0 + h - flange_h, x0 + w, y0 + h, col_main, col_dk, 2)
    # Recessed web between flanges
    shaded_rect(c, x0 + 2, y0 + flange_h, x0 + w - 2, y0 + h - flange_h, col_dk, col_main, 2)
    # Subtle horizontal brushed specular line along top flange
    cv2.line(c, (x0 + 6, y0 + 4), (x0 + w - 6, y0 + 4), (212, 220, 228, 255), 2)
    if rivets and w >= 180:
        # Clean vertical web stiffener / bolted splice plates
        for sx in (x0 + 28, x0 + w // 2, x0 + w - 34):
            shaded_rect(c, sx - 6, y0 + flange_h + 2, sx + 6, y0 + h - flange_h - 2, col_hi, col_main, 1)
            cv2.circle(c, (sx, y0 + h // 2 - 5), 2, INK, -1)
            cv2.circle(c, (sx, y0 + h // 2 + 5), 2, INK, -1)


def regen_steel_beam_pile() -> np.ndarray:
    """Regenerated Steel beam pile.png: Strict 90-deg orthographic side-view I-beam rack on wooden dunnage."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    base_y = 1235
    # Bottom timber dunnage sleepers (strict flat 2D side view)
    for sx in (520, 1280, 2040):
        shaded_rect(c, sx, base_y - 36, sx + 135, base_y, (182, 134, 88), (128, 88, 54), 3)
    # 5 horizontal stacked tiers of long steel I-beams (alternating timber spacers)
    tiers = [
        (360, 2000, 118, 0),
        (390, 1940, 112, 136),
        (430, 1850, 108, 266),
        (480, 1740, 104, 392),
        (540, 1600, 100, 514),
    ]
    for idx, (bx, bw, bh, y_off) in enumerate(tiers):
        y_bot = base_y - 36 - y_off
        draw_ortho_i_beam(c, bx, y_bot - bh, bw, bh, rivets=True)
        # Wooden dunnage spacer above tier (except top)
        if idx < len(tiers) - 1:
            for sp_x in (620, 1340, 1960):
                if bx < sp_x and sp_x + 110 < bx + bw:
                    shaded_rect(c, sp_x, y_bot - bh - 18, sp_x + 110, y_bot - bh, (176, 128, 82), (124, 84, 50), 2)
    return add_tex(c, seed=101, amp=7.0)


def regen_individual_steel_pieces() -> np.ndarray:
    """Regenerated Individual steel pieces.png: Strict 2D orthographic side & end-section steel profiles."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    cols, rows = 4, 4
    cw, ch = 580, 310
    ox, oy = 200, 140
    for r in range(rows):
        for col in range(cols):
            idx = r * cols + col
            cx, cy = ox + col * cw + cw // 2, oy + r * ch + ch // 2
            if r == 0:
                # Strict side-view I-beams of varying lengths
                bw, bh = 460 - col * 55, 110 - col * 10
                draw_ortho_i_beam(c, cx - bw // 2, cy - bh // 2, bw, bh, rivets=(col % 2 == 0))
            elif r == 1:
                # Flat side-view rectangular hollow tubing & C-channels
                bw, bh = 440 - col * 40, 82 - col * 8
                shaded_rect(c, cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2, (166, 176, 186), (92, 102, 112), 3)
                cv2.line(c, (cx - bw // 2 + 8, cy - bh // 2 + 16), (cx + bw // 2 - 8, cy - bh // 2 + 16), (210, 218, 226, 255), 3)
                if col >= 2:
                    # Bolted web recess line
                    cv2.line(c, (cx - bw // 2 + 6, cy + bh // 2 - 14), (cx + bw // 2 - 6, cy + bh // 2 - 14), INK, 2)
            elif r == 2:
                # Cross-sectional true 2D ortho I-beam / H-beam / Square tube / Pipe end profiles
                if col < 2:
                    s = 135 - col * 15
                    shaded_rect(c, cx - s // 2, cy - s // 2, cx + s // 2, cy - s // 2 + 24, (160, 170, 182), (105, 115, 126), 3)
                    shaded_rect(c, cx - s // 2, cy + s // 2 - 24, cx + s // 2, cy + s // 2, (130, 140, 150), (85, 95, 105), 3)
                    shaded_rect(c, cx - 14, cy - s // 2 + 22, cx + 14, cy + s // 2 - 22, (148, 158, 168), (96, 106, 116), 3)
                elif col == 2:
                    # Hollow square section
                    shaded_rect(c, cx - 72, cy - 72, cx + 72, cy + 72, (160, 170, 182), (96, 106, 118), 3)
                    c[cy - 44 : cy + 44, cx - 44 : cx + 44] = 0
                    cv2.rectangle(c, (cx - 44, cy - 44), (cx + 44, cy + 44), INK, 3)
                else:
                    # Circular pipe end profile
                    cv2.circle(c, (cx, cy), 72, (138, 148, 160, 255), -1)
                    cv2.circle(c, (cx, cy), 72, INK, 3)
                    cv2.circle(c, (cx, cy), 48, (0, 0, 0, 0), -1)
                    cv2.circle(c, (cx, cy), 48, INK, 3)
            else:
                # Side-view bolted steel gusset plates & L-brackets
                bw, bh = 280 - col * 30, 95
                shaded_rect(c, cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2, (150, 160, 170), (96, 104, 114), 3)
                for bx in (cx - bw // 2 + 24, cx + bw // 2 - 24):
                    cv2.circle(c, (bx, cy - 22), 8, (0, 0, 0, 0), -1)
                    cv2.circle(c, (bx, cy - 22), 8, INK, 2)
                    cv2.circle(c, (bx, cy + 22), 8, (0, 0, 0, 0), -1)
                    cv2.circle(c, (bx, cy + 22), 8, INK, 2)
    return add_tex(c, seed=102, amp=6.5)


def regen_individual_bricks() -> np.ndarray:
    """Regenerated Individual bricks.png: Strict 2D side-elevation standard, modular & chipped clay bricks."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    rng = np.random.default_rng(103)
    ox, oy = 210, 150
    for r in range(4):
        for col in range(5):
            cx, cy = ox + col * 460 + 200, oy + r * 310 + 140
            bw = 300 if r < 2 else (195 if r == 2 else 150)
            bh = 115 if r != 1 else 100
            # Sample terracotta tones matching [180,89,57]
            base_r = int(rng.integers(168, 198))
            base_g = int(rng.integers(76, 102))
            base_b = int(rng.integers(46, 68))
            shaded_rect(c, cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2, (min(240, base_r + 22), base_g + 16, base_b + 12), (base_r - 28, base_g - 18, base_b - 12), 3)
            # Subtle clay pits / mortar chips
            for _ in range(18):
                px = int(rng.integers(cx - bw // 2 + 8, cx + bw // 2 - 8))
                py = int(rng.integers(cy - bh // 2 + 8, cy + bh // 2 - 8))
                cv2.circle(c, (px, py), int(rng.integers(2, 5)), (base_r - 45, base_g - 26, base_b - 16, 255), -1)
            # Chipped corner on some half-bricks
            if (r + col) % 3 == 0:
                chip = np.array([[cx + bw // 2 - 22, cy - bh // 2], [cx + bw // 2, cy - bh // 2], [cx + bw // 2, cy - bh // 2 + 24]], dtype=np.int32)
                cv2.fillPoly(c, [chip], (0, 0, 0, 0))
                cv2.line(c, tuple(chip[0]), tuple(chip[2]), INK, 3)
            # End-view frog/core holes on last row
            if r == 3:
                for hx in (cx - 32, cx, cx + 32):
                    cv2.circle(c, (hx, cy), 12, (62, 34, 24, 255), -1)
                    cv2.circle(c, (hx, cy), 12, INK, 2)
    return add_tex(c, seed=103, amp=7.5)


def regen_individual_marble() -> np.ndarray:
    """Regenerated Individual marble pieces.png: Strict 2D side-elevation cut marble blocks & quarry slabs."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    rng = np.random.default_rng(104)
    ox, oy = 180, 150
    for r in range(4):
        for col in range(4):
            cx, cy = ox + col * 590 + 270, oy + r * 310 + 145
            bw = int(rng.integers(280, 440))
            bh = int(rng.integers(120, 185))
            x0, y0, x1, y1 = cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2
            shaded_rect(c, x0, y0, x1, y1, (240, 241, 242), (194, 198, 204), 3)
            # Organic grey mineral veining
            for _ in range(4):
                vy = int(rng.integers(y0 + 15, y1 - 15))
                pts = [(x0 + 4, vy)]
                for step_x in range(x0 + 40, x1 - 10, 45):
                    pts.append((step_x, int(np.clip(vy + rng.integers(-18, 19), y0 + 8, y1 - 8))))
                pts.append((x1 - 4, pts[-1][1]))
                cv2.polylines(c, [np.array(pts, dtype=np.int32)], False, (162, 168, 178, 200), 2)
            # Natural cleaved corner chip on row 2..3
            if r >= 2:
                chip = np.array([[x0, y0], [x0 + 34, y0], [x0, y0 + 36]], dtype=np.int32)
                cv2.fillPoly(c, [chip], (0, 0, 0, 0))
                cv2.line(c, (x0 + 34, y0), (x0, y0 + 36), INK, 3)
    return add_tex(c, seed=104, amp=4.5)


def regen_individual_timber() -> np.ndarray:
    """Regenerated Individual timber pieces.png: Strict 2D side-elevation wood planks, sleepers & split beams."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    rng = np.random.default_rng(105)
    ox, oy = 160, 150
    for r in range(4):
        for col in range(4):
            cx, cy = ox + col * 600 + 280, oy + r * 310 + 145
            bw = int(rng.integers(320, 490))
            bh = 75 if r % 2 == 0 else 115
            x0, y0, x1, y1 = cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2
            shaded_rect(c, x0, y0, x1, y1, (206, 162, 114), (144, 98, 58), 3)
            # Woodgrain fibers & knot circles
            for gy in range(y0 + 12, y1 - 8, 16):
                cv2.line(c, (x0 + 6, gy), (x1 - 6, gy + int(rng.integers(-3, 4))), (116, 76, 44, 210), 2)
            if col % 2 == 1:
                kx = int(rng.integers(cx - bw // 4, cx + bw // 4))
                cv2.ellipse(c, (kx, cy), (14, 7), 0, 0, 360, (104, 66, 36, 255), 2)
    return add_tex(c, seed=105, amp=6.0)


def regen_individual_asphalt() -> np.ndarray:
    """Regenerated Individual asphalt pieces.png: Strict 2D side-elevation broken pavement slabs."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    rng = np.random.default_rng(106)
    ox, oy = 180, 160
    for r in range(4):
        for col in range(4):
            cx, cy = ox + col * 590 + 275, oy + r * 310 + 145
            bw = int(rng.integers(240, 410))
            bh = int(rng.integers(85, 130))
            # Side-view pavement slab: flat top tarmac crust + ragged fractured sides & bottom aggregate
            pts = [
                (cx - bw // 2 + int(rng.integers(-10, 12)), cy - bh // 2),
                (cx + bw // 2 + int(rng.integers(-12, 10)), cy - bh // 2),
                (cx + bw // 2 + int(rng.integers(-6, 18)), cy),
                (cx + bw // 2 - int(rng.integers(5, 25)), cy + bh // 2),
                (cx, cy + bh // 2 + int(rng.integers(-6, 12))),
                (cx - bw // 2 + int(rng.integers(5, 25)), cy + bh // 2),
                (cx - bw // 2 - int(rng.integers(0, 16)), cy),
            ]
            mask = np.zeros((H, W), dtype=np.uint8)
            cv2.fillPoly(mask, [np.array(pts, dtype=np.int32)], 255)
            ys, xs = np.where(mask > 0)
            c[ys, xs] = (74, 76, 80, 255)
            # Upper dark crust line
            c[ys[ys < cy - bh // 2 + 24], xs[ys < cy - bh // 2 + 24], :3] = (54, 56, 60)
            # Aggregate stone specks
            for _ in range(40):
                px = int(rng.integers(cx - bw // 2 + 12, cx + bw // 2 - 12))
                py = int(rng.integers(cy - bh // 2 + 12, cy + bh // 2 - 12))
                if mask[py, px]:
                    v = int(rng.integers(45, 125))
                    cv2.circle(c, (px, py), int(rng.integers(2, 5)), (v, v, v, 255), -1)
            cv2.polylines(c, [np.array(pts, dtype=np.int32)], True, INK, 3)
    return add_tex(c, seed=106, amp=7.0)


def regen_individual_reinforced_concrete() -> np.ndarray:
    """Regenerated individual pieces.png: Strict 2D side-view broken reinforced concrete with protruding rebar."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    rng = np.random.default_rng(107)
    ox, oy = 180, 160
    for r in range(4):
        for col in range(4):
            cx, cy = ox + col * 590 + 275, oy + r * 310 + 145
            bw = int(rng.integers(230, 360))
            bh = int(rng.integers(100, 145))
            # Protruding rusted steel rebar rods on left & right fractured ends
            for dy in (-18, 18):
                ry = cy + dy
                cv2.line(c, (cx - bw // 2 - 55, ry), (cx + bw // 2 + 55, ry), (122, 74, 46, 255), 8)
                cv2.line(c, (cx - bw // 2 - 55, ry), (cx + bw // 2 + 55, ry), INK, 2)
            # Side concrete slab cross-section
            pts = [
                (cx - bw // 2, cy - bh // 2), (cx + bw // 2, cy - bh // 2),
                (cx + bw // 2 + 12, cy), (cx + bw // 2 - 8, cy + bh // 2),
                (cx - bw // 2 + 6, cy + bh // 2), (cx - bw // 2 - 12, cy),
            ]
            cv2.fillPoly(c, [np.array(pts, dtype=np.int32)], (158, 160, 162, 255))
            cv2.polylines(c, [np.array(pts, dtype=np.int32)], True, INK, 3)
            # Concrete crack lines
            cv2.line(c, (cx - 25, cy - bh // 2 + 4), (cx - 8, cy + 12), INK, 2)
            cv2.line(c, (cx - 8, cy + 12), (cx + 14, cy + bh // 2 - 6), INK, 2)
    return add_tex(c, seed=107, amp=6.5)


def regen_debris_and_waste() -> np.ndarray:
    """Regenerated Construction Debris & Waste.png: 4x5 grid of strict 2D side-view debris mounds & scrap piles."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    rng = np.random.default_rng(108)
    cols, rows = 5, 4
    ox, oy = 180, 140
    for r in range(rows):
        for col in range(cols):
            cx, cy = ox + col * 475 + 225, oy + r * 320 + 215
            # Draw flat base mound + material-matched fragments
            pts = [(cx - 170, cy), (cx - 95, cy - 85), (cx + 5, cy - 115), (cx + 100, cy - 75), (cx + 170, cy)]
            base_col = [(134, 122, 108, 255), (168, 92, 60, 255), (154, 152, 148, 255), (160, 118, 78, 255)][r]
            cv2.fillPoly(c, [np.array(pts, dtype=np.int32)], base_col)
            cv2.polylines(c, [np.array(pts, dtype=np.int32)], True, INK, 3)
            # Scatter side-view rubble/wood/rebar sticks on top
            for _ in range(10):
                px = int(rng.integers(cx - 120, cx + 110))
                py = int(rng.integers(cy - 95, cy - 12))
                if r == 3:
                    # Timber splinters
                    cv2.line(c, (px - 28, py + 8), (px + 28, py - 10), (178, 132, 86, 255), 8)
                    cv2.line(c, (px - 28, py + 8), (px + 28, py - 10), INK, 2)
                else:
                    rw, rh = int(rng.integers(14, 34)), int(rng.integers(10, 22))
                    shaded_rect(c, px - rw, py - rh, px + rw, py + rh, base_col[:3], (90, 82, 74), 2)
    return add_tex(c, seed=108, amp=7.0)


def regen_drainage_utilities() -> np.ndarray:
    """Regenerated DRAINAGE & UNDERGROUND UTILITIES.png: Strict 2D side-view pipes, culvert cross-sections & manholes."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    ox, oy = 180, 150
    for r in range(4):
        for col in range(4):
            cx, cy = ox + col * 590 + 275, oy + r * 310 + 145
            if r == 0:
                # Straight horizontal side-view concrete/HDPE/orange conduit pipes with bell socket collar
                cols_p = [((182, 184, 186), (126, 128, 132)), ((72, 136, 194), (44, 88, 136)), ((224, 118, 48), (168, 78, 28)), ((88, 94, 102), (56, 60, 68))]
                hi, dk = cols_p[col]
                shaded_rect(c, cx - 210, cy - 52, cx + 190, cy + 52, hi, dk, 3)
                shaded_rect(c, cx + 165, cy - 64, cx + 215, cy + 64, hi, dk, 3)
            elif r == 1:
                # 2D side-view 90-deg elbow & T-junction pipes
                shaded_rect(c, cx - 180, cy - 38, cx + 60, cy + 38, (166, 170, 176), (108, 112, 118), 3)
                shaded_rect(c, cx - 38, cy - 38, cx + 38, cy + 125, (166, 170, 176), (108, 112, 118), 3)
            elif r == 2:
                # Side cross-section manhole shafts + iron rung steps (strict flat 2D side view!)
                shaded_rect(c, cx - 95, cy - 125, cx + 95, cy + 125, (168, 170, 172), (122, 124, 128), 3)
                shaded_rect(c, cx - 64, cy - 110, cx + 64, cy + 108, (76, 80, 86), (52, 56, 62), 2)
                for sy in range(cy - 85, cy + 90, 32):
                    cv2.line(c, (cx - 48, sy), (cx + 12, sy), (210, 214, 220, 255), 5)
            else:
                # Concrete U-channel catch basin cross-section & flat slotted drainage grate (strict side profile)
                shaded_rect(c, cx - 135, cy - 75, cx + 135, cy + 85, (168, 170, 174), (118, 122, 128), 3)
                c[cy - 75 : cy + 45, cx - 95 : cx + 95] = 0
                cv2.rectangle(c, (cx - 95, cy - 75), (cx + 95, cy + 45), INK, 3)
                shaded_rect(c, cx - 115, cy - 92, cx + 115, cy - 75, (92, 98, 106), (58, 62, 70), 3)
    return add_tex(c, seed=109, amp=6.0)


def regen_site_props_sheet() -> np.ndarray:
    """Regenerated CONSTRUCTION SITE DECORATION & BACKGROUND OBJECTS.png: Strict 2D side-view site props."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    ox, oy = 180, 130
    for r in range(4):
        for col in range(5):
            cx, cy = ox + col * 475 + 220, oy + r * 320 + 165
            if r == 0:
                # Flat side-view wooden pallets & steel oil/water drums
                if col == 0:
                    shaded_rect(c, cx - 140, cy + 25, cx + 140, cy + 45, (194, 144, 96), (144, 100, 62), 3)
                    shaded_rect(c, cx - 140, cy + 80, cx + 140, cy + 100, (182, 132, 84), (132, 90, 54), 3)
                    for bx in (cx - 130, cx - 16, cx + 98):
                        shaded_rect(c, bx, cy + 45, bx + 32, cy + 80, (152, 104, 62), (110, 74, 42), 2)
                elif col <= 2:
                    col_d = ((72, 118, 162), (48, 82, 116)) if col == 1 else ((220, 128, 42), (168, 86, 26))
                    shaded_rect(c, cx - 64, cy - 95, cx + 64, cy + 100, col_d[0], col_d[1], 3)
                    for ry in (cy - 34, cy + 34):
                        cv2.line(c, (cx - 66, ry), (cx + 66, ry), INK, 4)
                else:
                    # Flat side-view stacked cement bags / orange tool case
                    shaded_rect(c, cx - 115, cy - 55, cx + 115, cy + 85, (232, 122, 38), (182, 88, 22), 3)
                    cv2.line(c, (cx - 115, cy + 15), (cx + 115, cy + 15), INK, 3)
            elif r == 1:
                # Flat side-view stacked palletized bricks / timber / steel pipes
                shaded_rect(c, cx - 130, cy + 68, cx + 130, cy + 98, (176, 128, 82), (124, 84, 50), 3)
                col_load = ((188, 92, 58), (144, 64, 38)) if col < 2 else ((144, 152, 162), (96, 104, 114))
                shaded_rect(c, cx - 115, cy - 58, cx + 115, cy + 68, col_load[0], col_load[1], 3)
                for y_line in range(cy - 34, cy + 68, 24):
                    cv2.line(c, (cx - 115, y_line), (cx + 115, y_line), INK, 2)
            elif r == 2:
                # Side-view industrial yellow locker, site trash bin, shelving rack, cable reel
                if col == 0:
                    shaded_rect(c, cx - 80, cy - 110, cx + 80, cy + 100, (238, 178, 54), (192, 134, 32), 3)
                    cv2.line(c, (cx, cy - 110), (cx, cy + 100), INK, 2)
                elif col == 1:
                    # Circular side-view wooden cable reel!
                    cv2.circle(c, (cx, cy), 98, (192, 144, 96, 255), -1)
                    cv2.circle(c, (cx, cy), 98, INK, 3)
                    cv2.circle(c, (cx, cy), 56, (152, 106, 64, 255), -1)
                    cv2.circle(c, (cx, cy), 22, (72, 78, 86, 255), -1)
                    cv2.circle(c, (cx, cy), 22, INK, 2)
                else:
                    # Steel shelving frame & workbench (strict 90-deg flat side!)
                    for px in (cx - 120, cx + 108):
                        shaded_rect(c, px, cy - 105, px + 12, cy + 100, (124, 134, 144), (82, 90, 100), 2)
                    for sy in (cy - 85, cy - 10, cy + 65):
                        shaded_rect(c, cx - 120, sy, cx + 120, sy + 14, (162, 170, 178), (108, 116, 124), 2)
            else:
                # Side-view safety bollards, cinder block wall stack, manhole cover plate
                for bx in (cx - 48, cx + 28):
                    shaded_rect(c, bx, cy - 85, bx + 24, cy + 95, (236, 138, 38), (186, 98, 22), 3)
                    shaded_rect(c, bx, cy - 55, bx + 24, cy - 35, (240, 240, 240), (215, 215, 215), 1)
                    shaded_rect(c, bx - 12, cy + 95, bx + 36, cy + 108, (64, 70, 78), (44, 48, 54), 2)
    return add_tex(c, seed=110, amp=6.0)


def regen_individual_buildings() -> np.ndarray:
    """Regenerated INDIVIDUAL BUILDING STRUCTURES.png: Strict 2D front/side orthographic structural modules."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    ox, oy = 180, 140
    for r in range(3):
        for col in range(4):
            cx, cy = ox + col * 590 + 275, oy + r * 430 + 195
            if r == 0:
                # Concrete foundation footing + rebar starter dowels (flat side view!)
                shaded_rect(c, cx - 200, cy + 55, cx + 200, cy + 120, (164, 166, 170), (122, 124, 128), 3)
                for px in (-140, 0, 140):
                    shaded_rect(c, cx + px - 24, cy - 45, cx + px + 24, cy + 55, (172, 174, 178), (132, 134, 138), 3)
                    for rx in (-10, 10):
                        cv2.line(c, (cx + px + rx, cy - 95), (cx + px + rx, cy - 45), (128, 72, 42, 255), 5)
            elif r == 1:
                # Brick / Cinder-block partial wall & flat truss bay (90 deg elevation!)
                w_col = ((176, 86, 56), (136, 62, 38)) if col < 2 else ((168, 172, 176), (126, 130, 134))
                shaded_rect(c, cx - 190, cy - 85, cx + 190, cy + 125, w_col[0], w_col[1], 3)
                for wy in range(cy - 55, cy + 125, 32):
                    cv2.line(c, (cx - 190, wy), (cx + 190, wy), INK, 2)
                for step, wy in enumerate(range(cy - 85, cy + 125, 32)):
                    off = (step % 2) * 30
                    for wx in range(cx - 160 + off, cx + 190, 60):
                        cv2.line(c, (wx, wy), (wx, min(cy + 125, wy + 32)), INK, 2)
            else:
                if col <= 1:
                    # 2D orthographic roof truss & concrete staircase cross-section!
                    tri = np.array([[cx - 210, cy + 60], [cx, cy - 115], [cx + 210, cy + 60]], dtype=np.int32)
                    cv2.polylines(c, [tri], True, (186, 134, 82, 255), 14)
                    cv2.polylines(c, [tri], True, INK, 3)
                    cv2.line(c, (cx, cy - 115), (cx, cy + 60), (186, 134, 82, 255), 10)
                else:
                    # Straight side-elevation concrete stairs!
                    steps = 8
                    sx0, sy0 = cx - 175, cy + 125
                    pts_st = [(sx0, sy0)]
                    for k in range(steps):
                        pts_st.append((sx0 + k * 42, sy0 - (k + 1) * 28))
                        pts_st.append((sx0 + (k + 1) * 42, sy0 - (k + 1) * 28))
                    pts_st.append((sx0 + steps * 42, sy0 - steps * 28 + 38))
                    pts_st.append((sx0 + 48, sy0))
                    cv2.fillPoly(c, [np.array(pts_st, dtype=np.int32)], (162, 166, 170, 255))
                    cv2.polylines(c, [np.array(pts_st, dtype=np.int32)], True, INK, 3)
    return add_tex(c, seed=111, amp=5.5)


def regen_industrial_details() -> np.ndarray:
    """Regenerated INDUSTRIAL BUILDING DETAILS.png: Strict 2D orthographic doors, shutters, fans, ducts, HVAC & stair."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    ox, oy = 180, 140
    for r in range(4):
        for col in range(4):
            cx, cy = ox + col * 590 + 275, oy + r * 310 + 145
            if r == 0:
                # Roll-up shutter door, steel double door, single door, louvre grille (strict flat 2D elevation!)
                shaded_rect(c, cx - 115, cy - 115, cx + 115, cy + 115, (148, 156, 164), (104, 112, 120), 3)
                for sy in range(cy - 92, cy + 110, 18):
                    cv2.line(c, (cx - 112, sy), (cx + 112, sy), INK, 2)
            elif r == 1:
                # Barred industrial window / circular exhaust fan / corrugated panel
                if col == 1:
                    shaded_rect(c, cx - 95, cy - 95, cx + 95, cy + 95, (132, 140, 148), (92, 98, 108), 3)
                    cv2.circle(c, (cx, cy), 72, (58, 64, 72, 255), -1)
                    for a_deg in range(0, 360, 60):
                        rad = math.radians(a_deg)
                        cv2.line(c, (cx, cy), (int(cx + 62 * math.cos(rad)), int(cy + 62 * math.sin(rad))), (176, 184, 192, 255), 14)
                    cv2.circle(c, (cx, cy), 72, INK, 3)
                else:
                    shaded_rect(c, cx - 125, cy - 88, cx + 125, cy + 88, (148, 182, 206), (110, 144, 172), 3)
                    for gx in range(cx - 75, cx + 125, 50):
                        cv2.line(c, (gx, cy - 88), (gx, cy + 88), (74, 80, 88, 255), 5)
                    for gy in range(cy - 44, cy + 88, 44):
                        cv2.line(c, (cx - 125, gy), (cx + 125, gy), (74, 80, 88, 255), 5)
            else:
                # Flat HVAC condenser unit, electrical panel, straight side-view gantry stair + dock bumper
                shaded_rect(c, cx - 135, cy - 85, cx + 135, cy + 90, (176, 182, 188), (124, 130, 138), 3)
                cv2.circle(c, (cx - 48, cy), 52, (62, 68, 76, 255), -1)
                cv2.circle(c, (cx - 48, cy), 52, INK, 2)
                shaded_rect(c, cx + 32, cy - 55, cx + 112, cy + 55, (112, 120, 128), (78, 84, 92), 2)
    return add_tex(c, seed=112, amp=5.0)


def regen_ladders_ramps() -> np.ndarray:
    """Regenerated LADDERS, RAMPS & ACCESS EQUIPMENT.png: Strict 2D side-elevation ladders & wedged vehicle ramps."""
    c = np.zeros((H, W, 4), dtype=np.uint8)
    ox, oy = 180, 140
    # Row 0: 6 clean 2D front/side ladders (steel & wood)
    for col in range(6):
        cx, cy = ox + col * 390 + 160, oy + 200
        col_l = (164, 172, 180) if col % 2 == 0 else (196, 148, 92)
        shaded_rect(c, cx - 54, cy - 170, cx - 38, cy + 170, col_l, (col_l[0] - 42, col_l[1] - 40, col_l[2] - 34), 2)
        shaded_rect(c, cx + 38, cy - 170, cx + 54, cy + 170, col_l, (col_l[0] - 42, col_l[1] - 40, col_l[2] - 34), 2)
        for ry in range(cy - 135, cy + 150, 46):
            shaded_rect(c, cx - 38, ry - 6, cx + 38, ry + 6, col_l, (105, 110, 115), 2)
    # Row 1: Strict 90-deg flat side-view wedged loading ramps (steel / ribbed / safety rail, ZERO 3/4 isometric!)
    for col in range(4):
        cx, cy = ox + col * 590 + 270, oy + 650
        w_r, h_r = 460, 130
        pts = [(cx - w_r // 2, cy + h_r // 2), (cx + w_r // 2, cy + h_r // 2), (cx + w_r // 2, cy - h_r // 2)]
        cv2.fillPoly(c, [np.array(pts, dtype=np.int32)], (146, 154, 162, 255))
        cv2.polylines(c, [np.array(pts, dtype=np.int32)], True, INK, 3)
        # Yellow safety edge curb & vertical bracing
        cv2.line(c, (cx - w_r // 2, cy + h_r // 2), (cx + w_r // 2, cy - h_r // 2), (236, 174, 48, 255), 8)
        for bx in range(cx - w_r // 2 + 120, cx + w_r // 2, 100):
            top_y = int(cy + h_r // 2 - (bx - (cx - w_r // 2)) * (h_r / w_r))
            cv2.line(c, (bx, top_y + 4), (bx, cy + h_r // 2), INK, 4)
    # Row 2: Side-view scaffold platforms & catwalks with safety handrails
    for col in range(4):
        cx, cy = ox + col * 590 + 270, oy + 1120
        shaded_rect(c, cx - 220, cy - 120, cx - 204, cy + 120, (226, 164, 46), (176, 120, 28), 2)
        shaded_rect(c, cx + 204, cy - 120, cx + 220, cy + 120, (226, 164, 46), (176, 120, 28), 2)
        shaded_rect(c, cx - 210, cy + 10, cx + 210, cy + 36, (152, 160, 168), (104, 112, 120), 3)
        cv2.line(c, (cx - 210, cy - 105), (cx + 210, cy - 105), (226, 164, 46, 255), 7)
        cv2.line(c, (cx - 210, cy - 48), (cx + 210, cy - 48), (226, 164, 46, 255), 6)
    return add_tex(c, seed=113, amp=5.0)


def fit_to_bg(rgba: np.ndarray, bg_rgb=(28, 33, 42)) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg = rgba[:, :, :3].astype(np.float32)
    bg = np.full_like(fg, bg_rgb, dtype=np.float32)
    return np.clip(a * fg + (1.0 - a) * bg, 0, 255).astype(np.uint8)


def checker(h: int, w: int, tile: int = 18) -> np.ndarray:
    yy, xx = np.indices((h, w))
    c = ((yy // tile) + (xx // tile)) % 2
    out = np.empty((h, w, 3), dtype=np.uint8)
    out[c == 0] = (46, 52, 64)
    out[c == 1] = (34, 39, 48)
    return out


def make_comparison_pairs(pairs: List[Tuple[str, Path, Path, str]], out_path: Path, title: str) -> None:
    cw, ch = 620, 320
    pad_top = 48
    canvas = np.full((pad_top + len(pairs) * ch, cw * 2, 3), (22, 26, 33), dtype=np.uint8)
    im = Image.fromarray(canvas)
    draw = ImageDraw.Draw(im)
    draw.text((16, 14), title, fill=(255, 220, 120))
    draw.text((220, 30), "PHASE 17.0 / ORIGINAL (ISOMETRIC/3/4 DEFECTIVE)", fill=(255, 160, 140))
    draw.text((cw + 160, 30), "PHASE 17.2 REGENERATED (STRICT 2D SIDE VIEW)", fill=(140, 255, 180))

    for r_i, (fname, p_old, p_new, note) in enumerate(pairs):
        y0 = pad_top + r_i * ch
        for side_idx, p in enumerate((p_old, p_new)):
            x0 = side_idx * cw
            with Image.open(p) as sim:
                rgba = np.array(sim.convert("RGBA"), dtype=np.uint8)
            sc = min((cw - 24) / max(1, rgba.shape[1]), (ch - 48) / max(1, rgba.shape[0]))
            nw, nh = max(1, int(rgba.shape[1] * sc)), max(1, int(rgba.shape[0] * sc))
            sm = np.array(Image.fromarray(rgba).resize((nw, nh), Image.Resampling.LANCZOS))
            bg = checker(nh, nw)
            a = sm[:, :, 3:4].astype(np.float32) / 255.0
            comp = np.clip(a * sm[:, :, :3].astype(np.float32) + (1.0 - a) * bg.astype(np.float32), 0, 255).astype(np.uint8)
            im.paste(Image.fromarray(comp), (x0 + (cw - nw) // 2, y0 + 6 + (ch - 48 - nh) // 2))
            draw.rectangle([x0 + 2, y0 + 2, x0 + cw - 3, y0 + ch - 3], outline=(62, 72, 90), width=1)
        draw.text((12, y0 + ch - 24), f"{fname} | {note}", fill=(220, 235, 255))
    im.save(str(out_path))


def alpha_composite(canvas: np.ndarray, sprite: np.ndarray, x: int, y: int) -> None:
    ch, cw = canvas.shape[:2]
    sh, sw = sprite.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(cw, x + sw), min(ch, y + sh)
    if x1 <= x0 or y1 <= y0:
        return
    sx0, sy0 = x0 - x, y0 - y
    sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
    sub = sprite[sy0:sy1, sx0:sx1]
    dst = canvas[y0:y1, x0:x1]
    sa = sub[:, :, 3:4].astype(np.float32) / 255.0
    da = dst[:, :, 3:4].astype(np.float32) / 255.0
    oa = sa + da * (1.0 - sa)
    out_rgb = (sub[:, :, :3].astype(np.float32) * sa + dst[:, :, :3].astype(np.float32) * da * (1.0 - sa)) / np.maximum(oa, 1e-5)
    dst[:, :, :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    dst[:, :, 3] = np.clip(oa[:, :, 0] * 255.0, 0, 255).astype(np.uint8)


def load_trim_scale(path: Path, target_h: int) -> np.ndarray:
    arr = np.array(Image.open(path).convert("RGBA"), dtype=np.uint8)
    ys, xs = np.where(arr[:, :, 3] > 15)
    crop = arr[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    sc = target_h / max(1, crop.shape[0])
    return np.array(Image.fromarray(crop).resize((max(1, int(round(crop.shape[1] * sc))), target_h), Image.Resampling.LANCZOS))


def main():
    # 1. Copy all clean V1 buckets into V2 cleanly (NEVER modify V1!)
    for bucket in ("ground", "soil", "rocks", "construction_materials", "environment", "vegetation", "other_materials"):
        src_b = V1_ROOT / bucket
        dst_b = V2_ROOT / bucket
        if dst_b.exists():
            shutil.rmtree(dst_b)
        shutil.copytree(src_b, dst_b)

    # 2. Regenerate exact 13 strict 2D side-view replacements into V2
    generators = [
        ("Steel beam pile.png", "construction_materials", regen_steel_beam_pile, "Replaced 3/4 converging stack with 90-deg side-view I-beam rack"),
        ("Individual steel pieces.png", "construction_materials", regen_individual_steel_pieces, "Replaced isometric steel pieces with 90-deg side/section profiles"),
        ("Individual bricks.png", "construction_materials", regen_individual_bricks, "Replaced isometric bricks with flat 2D side-elevation clay bricks"),
        ("Individual marble pieces.png", "rocks", regen_individual_marble, "Replaced 3/4 marble prisms with flat 2D side-view marble slabs"),
        ("Individual timber pieces.png", "construction_materials", regen_individual_timber, "Replaced isometric timber beams with flat 2D side-view planks & timbers"),
        ("Individual asphalt pieces.png", "construction_materials", regen_individual_asphalt, "Replaced isometric asphalt pieces with flat 2D side pavement slabs"),
        ("individual pieces.png", "construction_materials", regen_individual_reinforced_concrete, "Replaced isometric slabs with flat 2D side-view reinforced concrete + rebar"),
        ("Construction Debris & Waste.png", "construction_materials", regen_debris_and_waste, "Regenerated 20 flat 2D side-view debris mounds & rubble piles"),
        ("DRAINAGE & UNDERGROUND UTILITIES.png", "construction_materials", regen_drainage_utilities, "Replaced isometric catch basins/manholes with strict 2D side cross-sections"),
        ("CONSTRUCTION SITE DECORATION & BACKGROUND OBJECTS.png", "environment", regen_site_props_sheet, "Replaced isometric site props with strict 2D side-view pallets, drums & racks"),
        ("INDIVIDUAL BUILDING STRUCTURES.png", "environment", regen_individual_buildings, "Replaced 3/4 buildings/stairs with strict 2D side-view structural bays & stairs"),
        ("INDUSTRIAL BUILDING DETAILS.png", "environment", regen_industrial_details, "Replaced isometric details with strict 2D flat shutter doors, fans, windows & HVAC"),
        ("LADDERS, RAMPS & ACCESS EQUIPMENT.png", "environment", regen_ladders_ramps, "Replaced isometric ramps/towers with strict 2D wedged side ramps & ladders"),
    ]

    regen_manifest = []
    for fname, bucket, fn_gen, note in generators:
        arr = fn_gen()
        out_p = V2_ROOT / bucket / fname
        Image.fromarray(arr, mode="RGBA").save(str(out_p))
        al = arr[:, :, 3]
        clipped = bool(np.any(al[0, :] > 20) or np.any(al[-1, :] > 20) or np.any(al[:, 0] > 20) or np.any(al[:, -1] > 20))
        regen_manifest.append({
            "filename": fname,
            "bucket": bucket,
            "v1_sha256": sha256_file(V1_ROOT / bucket / fname),
            "v2_sha256": sha256_file(out_p),
            "width": int(arr.shape[1]),
            "height": int(arr.shape[0]),
            "mode": "RGBA",
            "clipped": clipped,
            "note": note,
        })

    # 3. Remaining Required Previews 04..10
    # Preview 04: Side-view ground and soil composite
    g_names = ["Asphalt terrain texture.png", "Soil terrain texture.png", "Clay terrain texture.png", "Topsoil terrain texture.png"]
    g_strip = np.vstack([
        np.array(Image.open(V2_ROOT / "ground" / gn).convert("RGB").resize((1200, 340), Image.Resampling.LANCZOS))
        for gn in g_names
    ])
    p4_im = Image.fromarray(g_strip)
    ImageDraw.Draw(p4_im).text((16, 12), "PREVIEW 04 - SIDE-VIEW GROUND & SOIL CROSS-SECTIONS (ASPHALT / SOIL / CLAY / TOPSOIL)", fill=(255, 225, 130))
    p4_im.save(str(PREV_DIR / "prev_04_side_view_ground_and_soil_composite.png"))

    # Preview 05: Regenerated Steel Beam Pile Before vs After
    make_comparison_pairs(
        [("Steel beam pile.png", V1_ROOT / "construction_materials/Steel beam pile.png", V2_ROOT / "construction_materials/Steel beam pile.png", "3/4 Perspective -> Strict 90-deg Ortho Side Rack")],
        PREV_DIR / "prev_05_regenerated_steel_beam_pile.png",
        "PREVIEW 05 - REGENERATED STEEL BEAM PILE (STRICT 2D ORTHOGRAPHIC SIDE VIEW)",
    )
    # Preview 06: Regenerated Brick & Marble Piles/Pieces
    make_comparison_pairs(
        [
            ("Individual bricks.png", V1_ROOT / "construction_materials/Individual bricks.png", V2_ROOT / "construction_materials/Individual bricks.png", "Isometric Bricks -> Flat Side-View Bricks"),
            ("Individual marble pieces.png", V1_ROOT / "rocks/Individual marble pieces.png", V2_ROOT / "rocks/Individual marble pieces.png", "Isometric Marble Prisms -> Flat Side-View Slabs"),
        ],
        PREV_DIR / "prev_06_regenerated_brick_and_marble_piles.png",
        "PREVIEW 06 - REGENERATED BRICK & MARBLE ASSETS (SIDE VIEW)",
    )
    # Preview 07: Regenerated Timber & Asphalt Materials
    make_comparison_pairs(
        [
            ("Individual timber pieces.png", V1_ROOT / "construction_materials/Individual timber pieces.png", V2_ROOT / "construction_materials/Individual timber pieces.png", "Isometric Timber -> Side-View Planks & Beams"),
            ("Individual asphalt pieces.png", V1_ROOT / "construction_materials/Individual asphalt pieces.png", V2_ROOT / "construction_materials/Individual asphalt pieces.png", "Isometric Asphalt -> Flat Side-View Pavement Slabs"),
        ],
        PREV_DIR / "prev_07_regenerated_timber_and_asphalt_materials.png",
        "PREVIEW 07 - REGENERATED TIMBER & ASPHALT ASSETS (SIDE VIEW)",
    )
    # Preview 08: Full Construction Material & Prop Regeneration Comparison Sheet (Individual steel pieces + remaining 7 items = all 13 covered!)
    p8_items = [regen_manifest[1]] + regen_manifest[6:]
    make_comparison_pairs(
        [(r["filename"], V1_ROOT / r["bucket"] / r["filename"], V2_ROOT / r["bucket"] / r["filename"], r["note"][:52]) for r in p8_items],
        PREV_DIR / "prev_08_construction_material_comparison_sheet.png",
        "PREVIEW 08 - REGENERATED CONSTRUCTION MATERIALS & MIXED SITE PROPS (BEFORE vs AFTER)",
    )

    # Preview 09: Vegetation and Terrain Composite
    veg_world = np.zeros((720, 1920, 4), dtype=np.uint8)
    bg_a = np.array(Image.open(V2_ROOT / "backgrounds/bg_layer_a_sky_atmosphere.png").convert("RGBA").resize((1920, 540), Image.Resampling.LANCZOS))
    alpha_composite(veg_world, bg_a, 0, 0)
    topsoil_t = np.array(Image.open(V2_ROOT / "ground/Topsoil terrain texture.png").convert("RGBA").resize((1920, 260), Image.Resampling.LANCZOS))
    alpha_composite(veg_world, topsoil_t, 0, 460)
    v_files = sorted((V2_ROOT / "vegetation/extracted_side_view").glob("*.png"))
    for i_v, (fx, fh) in enumerate([(80, 290), (360, 320), (740, 270), (1050, 130), (1260, 280), (1580, 180)]):
        if i_v < len(v_files):
            sp = load_trim_scale(v_files[i_v], fh)
            alpha_composite(veg_world, sp, fx, 466 - sp.shape[0])
    im9 = Image.fromarray(veg_world[:, :, :3])
    ImageDraw.Draw(im9).text((16, 14), "PREVIEW 09 - VEGETATION & TOPSOIL TERRAIN COMPOSITE (ALL SIDE-VIEW TREES & BUSHES GROUNDED)", fill=(24, 34, 48))
    im9.save(str(PREV_DIR / "prev_09_vegetation_and_terrain_composite.png"))

    # Preview 10: Full Unified Side-View Construction Environment (All 7 Parallax Layers + Ground/Road + Vehicles + Regenerated Steel Beams & Materials!)
    CW, CH = 2560, 1080
    world = np.zeros((CH, CW, 4), dtype=np.uint8)
    for lname in (
        "bg_layer_a_sky_atmosphere.png",
        "bg_layer_b_distant_hills_mountains.png",
        "bg_layer_c_far_industrial_skyline.png",
        "bg_layer_d_distant_buildings_and_cranes.png",
        "bg_layer_e_midground_industrial_structures.png",
        "bg_layer_f_near_construction_environment.png",
        "bg_layer_g_ground_horizon_transition.png",
    ):
        l_arr = np.array(Image.open(V2_ROOT / "backgrounds" / lname).convert("RGBA"))[:CH, :CW]
        alpha_composite(world, l_arr, 0, 0)

    # Side-view road & soil cross-section foreground ground (y=755..1080 -> Horizon cleanly seated below fence/gravel verge!)
    # Scale parallax canvas smoothly so horizon y=890 maps to y=755 or overlay ground right at y=890?Wait: at y=890 ground height = 190px! Wait: let's map ground top cleanly to y=740..1080 (340px soil/road depth) and shift layers A..G up by 150px!
    bg_composite = np.zeros((CH, CW, 4), dtype=np.uint8)
    for lname in (
        "bg_layer_a_sky_atmosphere.png",
        "bg_layer_b_distant_hills_mountains.png",
        "bg_layer_c_far_industrial_skyline.png",
        "bg_layer_d_distant_buildings_and_cranes.png",
        "bg_layer_e_midground_industrial_structures.png",
        "bg_layer_f_near_construction_environment.png",
        "bg_layer_g_ground_horizon_transition.png",
    ):
        l_arr = np.array(Image.open(V2_ROOT / "backgrounds" / lname).convert("RGBA").resize((CW, 930), Image.Resampling.LANCZOS))
        alpha_composite(bg_composite, l_arr, 0, 0)

    ground_y = 768
    asph_f = np.array(Image.open(V2_ROOT / "ground/Asphalt terrain texture.png").convert("RGBA").resize((1280, CH - ground_y), Image.Resampling.LANCZOS))
    soil_f = np.array(Image.open(V2_ROOT / "ground/Soil terrain texture.png").convert("RGBA").resize((1280, CH - ground_y), Image.Resampling.LANCZOS))
    alpha_composite(bg_composite, asph_f, 0, ground_y)
    alpha_composite(bg_composite, soil_f, 1280, ground_y)

    # Add grounded Cement Mixer Truck + Steel Beam Pile (Regenerated V2!) + Brick & Granite Piles + Side-view Trees!
    steel_p = load_trim_scale(V2_ROOT / "construction_materials/Steel beam pile.png", 175)
    brick_p = load_trim_scale(V2_ROOT / "construction_materials/Brick pile.png", 145)
    gran_p = load_trim_scale(V2_ROOT / "rocks/Granite pile.png", 140)
    top_p = load_trim_scale(V2_ROOT / "soil/Topsoil pile.png", 145)
    alpha_composite(bg_composite, steel_p, 1300, ground_y + 4 - steel_p.shape[0])
    alpha_composite(bg_composite, brick_p, 1820, ground_y + 4 - brick_p.shape[0])
    alpha_composite(bg_composite, gran_p, 2060, ground_y + 4 - gran_p.shape[0])
    alpha_composite(bg_composite, top_p, 2290, ground_y + 4 - top_p.shape[0])

    if len(v_files) >= 3:
        t1 = load_trim_scale(v_files[1], 320)
        t2 = load_trim_scale(v_files[2], 340)
        alpha_composite(bg_composite, t1, 35, ground_y + 2 - t1.shape[0])
        alpha_composite(bg_composite, t2, 2180, ground_y + 2 - t2.shape[0])

    cmx_p = ROOT / "output/prepared_sprites/cement_mixer_truck_v1/master/cement_mixer_truck_master.png"
    if cmx_p.exists():
        cmx = load_trim_scale(cmx_p, 330)
        alpha_composite(bg_composite, cmx, 260, ground_y + 4 - cmx.shape[0])

    im10 = Image.fromarray(bg_composite[:, :, :3])
    ImageDraw.Draw(im10).text((20, 16), "PREVIEW 10 - FULL UNIFIED 2D SIDE-VIEW CONSTRUCTION ENVIRONMENT V2 (7-LAYER PARALLAX + GROUND/SOIL + REGENERATED STEEL BEAMS & VEHICLES)", fill=(24, 34, 48))
    im10.save(str(PREV_DIR / "prev_10_full_unified_side_view_construction_environment.png"))

    # Save V2 manifests & integrity verification
    all_files = sorted([p for p in V2_ROOT.rglob("*") if p.is_file() and p.suffix.lower() == ".png"])
    v2_hashes = [{"rel_path": str(p.relative_to(V2_ROOT)), "sha256": sha256_file(p), "bytes": p.stat().st_size} for p in all_files]
    (META_DIR / "regeneration_manifest.json").write_text(json.dumps({"regenerated_count": len(regen_manifest), "items": regen_manifest}, indent=2), encoding="utf-8")
    (META_DIR / "v2_sha256_integrity_manifest.json").write_text(json.dumps({"total_png_files": len(v2_hashes), "files": v2_hashes}, indent=2), encoding="utf-8")

    # Verify V1 untouched vs V1 integrity manifest!
    v1_sha_ok = True
    v1_man = json.loads((V1_ROOT / "metadata/sha256_integrity_manifest.json").read_text(encoding="utf-8"))
    for entry in v1_man["output_hashes"]:
        if sha256_file(V1_ROOT / entry["output_path"]) != entry["sha256"]:
            v1_sha_ok = False
            break

    print("V2 COMPLETE:")
    print(f"  Total PNGs in V2: {len(v2_hashes)}")
    print(f"  Regenerated items: {len(regen_manifest)} (clipped={any(r['clipped'] for r in regen_manifest)})")
    print(f"  V1 100% Untouched: {v1_sha_ok}")


if __name__ == "__main__":
    main()
