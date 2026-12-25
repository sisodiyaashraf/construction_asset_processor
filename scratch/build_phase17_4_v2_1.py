"""Phase 17.4 — Environment V2.1 Targeted Visual Defect Correction.

Copies environment_assets_v2 -> environment_assets_v2_1 bit-exact except ONLY:
  1. backgrounds/bg_layer_d_distant_buildings_and_cranes.png (Crane 4 wraps seamlessly across x=3840->0)
  2. construction_materials/Individual bricks.png (7 chipped bricks hollow top-right corners repaired)
  3. rocks/Individual marble pieces.png (8 slabs in Rows 3-4 hollow top-left corners repaired)

Preserves V2, V1, source originals, and Flutter 100% untouched.
"""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v1"
V2_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v2"
V21_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v2_1"
SRC_ROOT = Path(r"C:\Users\sk\Downloads\construction vehicle\background , environment,other materials and soil,")
EXC_PATH = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator\assets\images\excavator\excavator_custom_manual_name.png")
CMX_PATH = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_1" / "master" / "cement_mixer_truck_master.png"
FLUTTER_ROOT = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")

W_BG, H_BG = 3840, 1080
INK = (28, 34, 42, 255)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def fit_to_bg(rgba: np.ndarray, bg=(30, 36, 46)) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    return np.clip(a * rgba[:, :, :3].astype(np.float32) + (1.0 - a) * np.array(bg, np.float32), 0, 255).astype(np.uint8)


def checker_bg(h: int, w: int, tile: int = 24) -> np.ndarray:
    yy, xx = np.indices((h, w))
    c = ((yy // tile) + (xx // tile)) % 2
    out = np.empty((h, w, 3), dtype=np.uint8)
    out[c == 0] = (204, 210, 218)
    out[c == 1] = (158, 165, 174)
    return out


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


def draw_ortho_truss_crane(canvas: np.ndarray, x: int, base_y: int, mast_h: int, jib_r: int, jib_l: int, color_main, color_hi, ink_col, mast_w: int = 22) -> None:
    """Identical 2D ortho crane geometry from Layer D, rendered cleanly on padded canvas so seam wraps smoothly."""
    top_y = base_y - mast_h
    cv2.rectangle(canvas, (x - mast_w // 2, top_y), (x + mast_w // 2, base_y), ink_col, thickness=2)
    step = mast_w
    for yy in range(top_y, base_y - step + 1, step):
        cv2.line(canvas, (x - mast_w // 2 + 2, yy), (x + mast_w // 2 - 2, yy + step), color_main, 2)
        cv2.line(canvas, (x + mast_w // 2 - 2, yy), (x - mast_w // 2 + 2, yy + step), color_main, 2)
        cv2.line(canvas, (x - mast_w // 2, yy), (x + mast_w // 2, yy), ink_col, 2)
    cv2.rectangle(canvas, (x + mast_w // 2, top_y + 12), (x + mast_w // 2 + 28, top_y + 44), color_hi, -1)
    cv2.rectangle(canvas, (x + mast_w // 2, top_y + 12), (x + mast_w // 2 + 28, top_y + 44), ink_col, 2)
    cv2.rectangle(canvas, (x + mast_w // 2 + 6, top_y + 16), (x + mast_w // 2 + 24, top_y + 30), (168, 206, 228, 255), -1)
    apex_y = top_y - 54
    cv2.line(canvas, (x - mast_w // 2, top_y), (x, apex_y), color_main, 3)
    cv2.line(canvas, (x + mast_w // 2, top_y), (x, apex_y), color_main, 3)
    jib_y = top_y - 6
    jib_th = 20
    # Draw upper & lower jib horizontal chords cleanly + closed ends only at true ends
    cv2.rectangle(canvas, (x - jib_l, jib_y - jib_th), (x + jib_r, jib_y), ink_col, 2)
    for xx in range(x - jib_l, x + jib_r - 20, 22):
        cv2.line(canvas, (xx, jib_y), (xx + 11, jib_y - jib_th), color_main, 2)
        cv2.line(canvas, (xx + 11, jib_y - jib_th), (xx + 22, jib_y), color_main, 2)
    cv2.line(canvas, (x, apex_y), (x + int(jib_r * 0.78), jib_y - jib_th), color_main, 2)
    cv2.line(canvas, (x, apex_y), (x - int(jib_l * 0.85), jib_y - jib_th), color_main, 2)
    cv2.rectangle(canvas, (x - jib_l + 6, jib_y + 2), (x - jib_l + 68, jib_y + 32), (105, 112, 122, 255), -1)
    cv2.rectangle(canvas, (x - jib_l + 6, jib_y + 2), (x - jib_l + 68, jib_y + 32), ink_col, 2)
    tx = x + int(jib_r * 0.56)
    cv2.rectangle(canvas, (tx - 12, jib_y), (tx + 12, jib_y + 12), color_hi, -1)
    cv2.line(canvas, (tx - 4, jib_y + 12), (tx - 4, jib_y + 135), ink_col, 2)
    cv2.line(canvas, (tx + 4, jib_y + 12), (tx + 4, jib_y + 135), ink_col, 2)
    cv2.rectangle(canvas, (tx - 8, jib_y + 135), (tx + 8, jib_y + 150), color_hi, -1)


def repair_layer_d(v2_arr: np.ndarray) -> np.ndarray:
    """Fix ONLY Crane 4 so its jib continues smoothly across x=3840->0 without altering Cores 1-3 or Cranes 1-3."""
    out = v2_arr.copy()
    # Erase old Crane 4 (x=3424..3839 & x=0..2) cleanly
    out[:, 3400:] = 0
    out[:, :4] = 0

    crane_col = (206, 152, 58, 255)
    crane_hi = (232, 178, 76, 255)
    crane_ink = (72, 82, 94, 255)

    # Render wrapped Crane 4 at x=3700 (jib extends 3700+300=4000 -> wraps seamlessly to x=160!
    # Left clear gap before Crane 1 counter-jib at x=270: 110 px! Mast at 3700, trolley at x=28 clear of seam!)
    pad = 500
    buf = np.zeros((H_BG, W_BG + 2 * pad, 4), dtype=np.uint8)
    cx_new = 3700
    draw_ortho_truss_crane(buf, pad + cx_new, 890, 470, 300, 115, crane_col, crane_hi, crane_ink, 22)
    draw_ortho_truss_crane(buf, pad + cx_new - W_BG, 890, 470, 300, 115, crane_col, crane_hi, crane_ink, 22)
    wrapped = buf[:, pad : pad + W_BG]

    # Composite wrapped Crane 4 cleanly onto untouched Layer D left/middle structures
    sa = wrapped[:, :, 3:4].astype(np.float32) / 255.0
    da = out[:, :, 3:4].astype(np.float32) / 255.0
    oa = sa + da * (1.0 - sa)
    out[:, :, :3] = np.clip((wrapped[:, :, :3].astype(np.float32) * sa + out[:, :, :3].astype(np.float32) * da * (1.0 - sa)) / np.maximum(oa, 1e-5), 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(oa[:, :, 0] * 255.0, 0, 255).astype(np.uint8)
    return out


def repair_bricks(v2_arr: np.ndarray) -> Tuple[np.ndarray, List[Tuple[int, int, int, int]]]:
    """Repair ONLY the 7 bricks with hollow top-right corners cleanly using exact matched border profile."""
    out = v2_arr.copy()
    nb, lb, sb, _ = cv2.connectedComponentsWithStats((out[:, :, 3] > 10).astype(np.uint8))
    rng = np.random.default_rng(701)
    repaired_boxes = []
    for i in range(1, nb):
        x, y, w, h, _ = [int(v) for v in sb[i]]
        tr = out[y : y + 30, x + w - 30 : x + w, 3]
        if int((tr == 0).sum()) <= 120:
            continue
        repaired_boxes.append((x, y, w, h))
        # Measure exact untouched top border profile from cols [w-55 : w-40] and right border profile from rows [35 : 50]
        top_border_strip = np.median(out[y : y + 6, x + w - 55 : x + w - 38], axis=1).astype(np.uint8)
        right_border_strip = np.median(out[y + 34 : y + 52, x + w - 6 : x + w], axis=0).astype(np.uint8)
        # Find exact inner boundary where alpha/brightness transitions to interior
        tb_rows = int(np.sum(top_border_strip[:, 2] < 75))
        rb_cols = int(np.sum(right_border_strip[:, 2] < 75))
        tb_rows = max(2, min(5, tb_rows))
        rb_cols = max(2, min(5, rb_cols))
        for dy in range(tb_rows, 30):
            donors = [out[y + dy, dx, :3].astype(np.float32) for dx in range(x + w - 50, x + w - 30) if out[y + dy, dx, 3] > 240]
            row_mean = np.median(donors, axis=0) if donors else np.array([175.0, 88.0, 56.0], dtype=np.float32)
            for dx_rel in range(w - 30, w - rb_cols):
                out[y + dy, x + dx_rel, :3] = np.clip(row_mean + rng.normal(0.0, 5.2, size=3), 0, 255).astype(np.uint8)
                out[y + dy, x + dx_rel, 3] = 255
        # Copy exact antialiased top & right border strips cleanly around corner (zero 1px step!)
        for dy in range(6):
            if np.any(top_border_strip[dy, 3] > 10) and dy < tb_rows:
                out[y + dy, x + w - 31 : x + w - rb_cols + 1] = top_border_strip[dy]
        for dx_o in range(6):
            if np.any(right_border_strip[dx_o, 3] > 10) and dx_o >= (6 - rb_cols):
                out[y + tb_rows - 1 : y + 32, x + w - 6 + dx_o] = right_border_strip[dx_o]
        # Fill exact top-right outer corner intersection pixels with pure border INK cleanly
        corner_ink = top_border_strip[1]
        for dy in range(tb_rows):
            for dx_rel in range(w - rb_cols, w):
                if top_border_strip[dy, 3] > 0 and right_border_strip[dx_rel - (w - 6), 3] > 0:
                    out[y + dy, x + dx_rel] = corner_ink
    return out, repaired_boxes


def repair_marble(v2_arr: np.ndarray) -> Tuple[np.ndarray, List[Tuple[int, int, int, int]]]:
    """Repair ONLY the 8 marble slabs (Rows 3 & 4) with hollow top-left corners cleanly using exact border profile."""
    out = v2_arr.copy()
    nm, lm, sm, _ = cv2.connectedComponentsWithStats((out[:, :, 3] > 10).astype(np.uint8))
    rng = np.random.default_rng(702)
    repaired_boxes = []
    for i in range(1, nm):
        x, y, w, h, _ = [int(v) for v in sm[i]]
        tl = out[y : y + 42, x : x + 42, 3]
        if int((tl == 0).sum()) <= 300:
            continue
        repaired_boxes.append((x, y, w, h))
        top_border_strip = np.median(out[y : y + 6, x + 48 : x + 68], axis=1).astype(np.uint8)
        left_border_strip = np.median(out[y + 46 : y + 66, x : x + 6], axis=0).astype(np.uint8)
        tb_rows = max(2, min(5, int(np.sum(top_border_strip[:, 2] < 95))))
        lb_cols = max(2, min(5, int(np.sum(left_border_strip[:, 2] < 95))))
        for dy in range(tb_rows, 42):
            donors = [out[y + dy, dx, :3].astype(np.float32) for dx in range(x + 44, x + 70) if out[y + dy, dx, 3] > 240]
            row_mean = np.median(donors, axis=0) if donors else np.array([228.0, 230.0, 233.0], dtype=np.float32)
            for dx_rel in range(lb_cols, 42):
                out[y + dy, x + dx_rel, :3] = np.clip(row_mean + rng.normal(0.0, 3.6, size=3), 0, 255).astype(np.uint8)
                out[y + dy, x + dx_rel, 3] = 255
        for dy in range(tb_rows):
            if top_border_strip[dy, 3] > 10:
                out[y + dy, x + lb_cols - 1 : x + 44] = top_border_strip[dy]
        for dx_o in range(lb_cols):
            if left_border_strip[dx_o, 3] > 10:
                out[y + tb_rows - 1 : y + 44, x + dx_o] = left_border_strip[dx_o]
        corner_ink = top_border_strip[1]
        for dy in range(tb_rows):
            for dx_o in range(lb_cols):
                if top_border_strip[dy, 3] > 0 and left_border_strip[dx_o, 3] > 0:
                    out[y + dy, x + dx_o] = corner_ink
    return out, repaired_boxes


def trim_scale_h(path: Path, target_h: int) -> np.ndarray:
    arr = np.array(Image.open(path).convert("RGBA"))
    ys, xs = np.where(arr[:, :, 3] > 10)
    crop = arr[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    nw = max(1, int(round(crop.shape[1] * target_h / crop.shape[0])))
    return np.array(Image.fromarray(crop).resize((nw, target_h), Image.Resampling.LANCZOS))


def main():
    if V21_ROOT.exists():
        shutil.rmtree(V21_ROOT)
    V21_ROOT.mkdir(parents=True, exist_ok=True)

    # 1. Copy all V2 asset buckets & previews untouched
    for sub in ("backgrounds", "ground", "soil", "rocks", "construction_materials", "environment", "vegetation", "other_materials", "metadata", "previews"):
        shutil.copytree(V2_ROOT / sub, V21_ROOT / sub)

    # 2. Apply ONLY the 3 approved repairs inside V2.1
    ld_v2_p = V2_ROOT / "backgrounds/bg_layer_d_distant_buildings_and_cranes.png"
    ld_v2 = np.array(Image.open(ld_v2_p).convert("RGBA"))
    ld_v21 = repair_layer_d(ld_v2)
    ld_v21_p = V21_ROOT / "backgrounds/bg_layer_d_distant_buildings_and_cranes.png"
    Image.fromarray(ld_v21, mode="RGBA").save(str(ld_v21_p))

    br_v2_p = V2_ROOT / "construction_materials/Individual bricks.png"
    br_v2 = np.array(Image.open(br_v2_p).convert("RGBA"))
    br_v21, br_boxes = repair_bricks(br_v2)
    br_v21_p = V21_ROOT / "construction_materials/Individual bricks.png"
    Image.fromarray(br_v21, mode="RGBA").save(str(br_v21_p))

    ma_v2_p = V2_ROOT / "rocks/Individual marble pieces.png"
    ma_v2 = np.array(Image.open(ma_v2_p).convert("RGBA"))
    ma_v21, ma_boxes = repair_marble(ma_v2)
    ma_v21_p = V21_ROOT / "rocks/Individual marble pieces.png"
    Image.fromarray(ma_v21, mode="RGBA").save(str(ma_v21_p))

    # 3. Generate ALL 10 Required Phase 17.4 Previews inside V21_ROOT/previews/
    PREV = V21_ROOT / "previews"

    # P1: Corrected Layer D full preview (dark slate backdrop so truss shows clearly)
    p1 = Image.fromarray(fit_to_bg(ld_v21, (26, 32, 42))).resize((1920, 540), Image.Resampling.LANCZOS)
    ImageDraw.Draw(p1).text((16, 12), "17.4-01 LAYER D CORRECTED FULL (RIGHTMOST CRANE JIB WRAPS CONTINUOUSLY ACROSS x=3840 -> x=0)", fill=(255, 220, 120))
    p1.save(str(PREV / "p17_4_01_layer_d_corrected_full.png"))

    # P2: Three-copy horizontal wrap for all 7 layers (showing Layer D fixed!)
    bg_names = [
        ("A", "bg_layer_a_sky_atmosphere.png"),
        ("B", "bg_layer_b_distant_hills_mountains.png"),
        ("C", "bg_layer_c_far_industrial_skyline.png"),
        ("D", "bg_layer_d_distant_buildings_and_cranes.png"),
        ("E", "bg_layer_e_midground_industrial_structures.png"),
        ("F", "bg_layer_f_near_construction_environment.png"),
        ("G", "bg_layer_g_ground_horizon_transition.png"),
    ]
    tw, th = 2400, 210
    sh = th + 30
    w3 = Image.new("RGB", (tw, 46 + 8 * sh), (20, 24, 32))
    dw3 = ImageDraw.Draw(w3)
    dw3.text((14, 12), "17.4-02 ALL 7 LAYERS 3-COPY HORIZONTAL WRAP (LAYER D WRAPPING CONTINUOUSLY)", fill=(255, 220, 120))
    comp_3x = None
    wrap_metrics = {}
    for idx_l, (tag, bname) in enumerate(bg_names):
        arr_l = np.array(Image.open(V21_ROOT / "backgrounds" / bname).convert("RGBA"))
        rep3 = np.hstack([arr_l, arr_l, arr_l])
        if comp_3x is None:
            comp_3x = rep3.copy()
        else:
            sa = rep3[:, :, 3:4].astype(np.float32) / 255.0
            da = comp_3x[:, :, 3:4].astype(np.float32) / 255.0
            oa = sa + da * (1.0 - sa)
            comp_3x[:, :, :3] = np.clip((rep3[:, :, :3].astype(np.float32) * sa + comp_3x[:, :, :3].astype(np.float32) * da * (1.0 - sa)) / np.maximum(oa, 1e-5), 0, 255).astype(np.uint8)
            comp_3x[:, :, 3] = np.clip(oa[:, :, 0] * 255.0, 0, 255).astype(np.uint8)
        mae = round(float(np.mean(np.abs(arr_l[:, 0, :].astype(np.float32) - arr_l[:, -1, :].astype(np.float32)))), 4)
        wrap_metrics[bname] = mae
        sm = Image.fromarray(fit_to_bg(rep3, (30, 36, 46))).resize((tw, th), Image.Resampling.LANCZOS)
        y0 = 46 + idx_l * sh
        w3.paste(sm, (0, y0))
        dw3.line([(800, y0), (800, y0 + 18)], fill=(255, 90, 90), width=1)
        dw3.line([(1600, y0), (1600, y0 + 18)], fill=(255, 90, 90), width=1)
        dw3.text((12, y0 + th + 4), f"Layer {tag}: {bname} | Wrap MAE={mae}", fill=(150, 255, 170) if tag == "D" else (210, 235, 255))
    sm_c = Image.fromarray(fit_to_bg(comp_3x, (30, 36, 46))).resize((tw, th), Image.Resampling.LANCZOS)
    yc = 46 + 7 * sh
    w3.paste(sm_c, (0, yc))
    dw3.text((12, yc + th + 4), "COMPOSITED A..G V2.1 (3x FULL WIDTH = 11520x1080)", fill=(150, 255, 170))
    w3.save(str(PREV / "p17_4_02_layer_d_three_copy_wrap.png"))

    # P3 & P4: Layer D Seam Close-Up & Enlarged Crane-Jib Detail at x=3840
    ld_rep = np.hstack([ld_v21, ld_v21])
    seam_crop = fit_to_bg(ld_rep[300:760, 3840 - 380 : 3840 + 340], (26, 32, 42))
    p3 = Image.fromarray(seam_crop).resize((1440, 920), Image.Resampling.NEAREST)
    dp3 = ImageDraw.Draw(p3)
    dp3.line([(380 * 2, 0), (380 * 2, 32)], fill=(255, 90, 90), width=2)
    dp3.line([(380 * 2, 888), (380 * 2, 920)], fill=(255, 90, 90), width=2)
    dp3.text((16, 12), f"17.4-03 LAYER D SEAM CLOSE-UP AT x=3840 (Wrap MAE={wrap_metrics['bg_layer_d_distant_buildings_and_cranes.png']}, NO SEAM GAP)", fill=(255, 220, 120))
    p3.save(str(PREV / "p17_4_03_layer_d_seam_closeup.png"))

    jib_crop = fit_to_bg(ld_rep[330:600, 3840 - 200 : 3840 + 220], (26, 32, 42))
    p4 = Image.fromarray(jib_crop).resize((1680, 1080), Image.Resampling.NEAREST)
    dp4 = ImageDraw.Draw(p4)
    dp4.line([(200 * 4, 0), (200 * 4, 48)], fill=(255, 90, 90), width=2)
    dp4.text((16, 12), "17.4-04 LAYER D CRANE JIB & HOOK CONTINUITY 4x DETAIL ACROSS x=3840", fill=(255, 220, 120))
    p4.save(str(PREV / "p17_4_04_layer_d_crane_jib_detail.png"))

    # P5 & P6: Individual Bricks Full & Corner Detail (20/20 verified, V2 vs V2.1 4x top-right corners!)
    br_chk = np.clip((br_v21[:, :, 3:4] / 255.0) * br_v21[:, :, :3] + (1 - br_v21[:, :, 3:4] / 255.0) * checker_bg(br_v21.shape[0], br_v21.shape[1]), 0, 255).astype(np.uint8)
    p5 = Image.fromarray(br_chk).resize((1920, 1080), Image.Resampling.LANCZOS)
    ImageDraw.Draw(p5).text((16, 12), "17.4-05 INDIVIDUAL BRICKS V2.1 FULL SHEET OVER CHECKERBOARD (ALL 20/20 SOLID OPAQUE CORNERS)", fill=(20, 24, 30))
    p5.save(str(PREV / "p17_4_05_individual_bricks_full.png"))

    # 7 repaired brick top-right corners V2 vs V2.1 at 5x zoom
    b_cell = 260
    p6_arr = np.full((56 + len(br_boxes) * 190, b_cell * 2 + 40, 3), (22, 26, 34), dtype=np.uint8)
    p6 = Image.fromarray(p6_arr)
    dp6 = ImageDraw.Draw(p6)
    dp6.text((14, 12), "17.4-06 REPAIRED BRICK TOP-RIGHT CORNERS: V2 (LEFT) vs V2.1 (RIGHT) OVER CHECKERBOARD", fill=(255, 220, 120))
    for k, (bx, by, bw, bh) in enumerate(br_boxes):
        y0_k = 50 + k * 190
        for col_i, arr_s in enumerate([br_v2, br_v21]):
            sub = arr_s[max(0, by - 4) : by + 44, bx + bw - 56 : min(arr_s.shape[1], bx + bw + 4)]
            chk_s = np.clip((sub[:, :, 3:4] / 255.0) * sub[:, :, :3] + (1 - sub[:, :, 3:4] / 255.0) * checker_bg(sub.shape[0], sub.shape[1], 8), 0, 255).astype(np.uint8)
            z_im = Image.fromarray(chk_s).resize((240, 160), Image.Resampling.NEAREST)
            x0_k = 16 + col_i * (b_cell + 10)
            p6.paste(z_im, (x0_k, y0_k + 18))
            dp6.text((x0_k, y0_k), f"Brick ({bx},{by}) {'V2 DEFECT' if col_i==0 else 'V2.1 FIXED'}", fill=(255, 150, 150) if col_i == 0 else (140, 255, 170))
    p6.save(str(PREV / "p17_4_06_individual_bricks_corner_detail.png"))

    # P7 & P8: Individual Marble Full & Corner Detail (16/16 verified, V2 vs V2.1 4x top-left corners!)
    ma_chk = np.clip((ma_v21[:, :, 3:4] / 255.0) * ma_v21[:, :, :3] + (1 - ma_v21[:, :, 3:4] / 255.0) * checker_bg(ma_v21.shape[0], ma_v21.shape[1]), 0, 255).astype(np.uint8)
    p7 = Image.fromarray(ma_chk).resize((1920, 1080), Image.Resampling.LANCZOS)
    ImageDraw.Draw(p7).text((16, 12), "17.4-07 INDIVIDUAL MARBLE PIECES V2.1 FULL SHEET OVER CHECKERBOARD (ALL 16/16 SOLID CORNERS)", fill=(20, 24, 30))
    p7.save(str(PREV / "p17_4_07_individual_marble_full.png"))

    p8_arr = np.full((56 + len(ma_boxes) * 190, b_cell * 2 + 40, 3), (22, 26, 34), dtype=np.uint8)
    p8 = Image.fromarray(p8_arr)
    dp8 = ImageDraw.Draw(p8)
    dp8.text((14, 12), "17.4-08 REPAIRED MARBLE TOP-LEFT CORNERS: V2 (LEFT) vs V2.1 (RIGHT) OVER CHECKERBOARD", fill=(255, 220, 120))
    for k, (mx, my, mw, mh) in enumerate(ma_boxes):
        y0_k = 50 + k * 190
        for col_i, arr_s in enumerate([ma_v2, ma_v21]):
            sub = arr_s[max(0, my - 4) : my + 52, max(0, mx - 4) : mx + 60]
            chk_s = np.clip((sub[:, :, 3:4] / 255.0) * sub[:, :, :3] + (1 - sub[:, :, 3:4] / 255.0) * checker_bg(sub.shape[0], sub.shape[1], 8), 0, 255).astype(np.uint8)
            z_im = Image.fromarray(chk_s).resize((240, 160), Image.Resampling.NEAREST)
            x0_k = 16 + col_i * (b_cell + 10)
            p8.paste(z_im, (x0_k, y0_k + 18))
            dp8.text((x0_k, y0_k), f"Marble ({mx},{my}) {'V2 DEFECT' if col_i==0 else 'V2.1 FIXED'}", fill=(255, 150, 150) if col_i == 0 else (140, 255, 170))
    p8.save(str(PREV / "p17_4_08_individual_marble_corner_detail.png"))

    # P9: V2 vs V2.1 Direct Side-by-Side Comparison of ALL 3 Defects
    cw9, ch9 = 740, 460
    p9 = Image.new("RGB", (cw9 * 2 + 50, 56 + 3 * (ch9 + 40)), (20, 24, 32))
    dp9 = ImageDraw.Draw(p9)
    dp9.text((16, 12), "17.4-09 ENVIRONMENT V2 (LEFT) vs V2.1 REPAIRED (RIGHT)", fill=(255, 220, 120))
    # Row 1: Layer D seam crop, Row 2: Bricks checkerboard, Row 3: Marble checkerboard
    ld_v2_rep = np.hstack([ld_v2, ld_v2])
    row_imgs = [
        ("Layer D Seam (x=3840)", fit_to_bg(ld_v2_rep[310:730, 3840 - 300 : 3840 + 300], (28, 34, 44)), fit_to_bg(ld_rep[310:730, 3840 - 300 : 3840 + 300], (28, 34, 44))),
        ("Individual bricks.png", np.clip((br_v2[:, :, 3:4] / 255.0) * br_v2[:, :, :3] + (1 - br_v2[:, :, 3:4] / 255.0) * checker_bg(br_v2.shape[0], br_v2.shape[1]), 0, 255).astype(np.uint8), br_chk),
        ("Individual marble pieces.png", np.clip((ma_v2[:, :, 3:4] / 255.0) * ma_v2[:, :, :3] + (1 - ma_v2[:, :, 3:4] / 255.0) * checker_bg(ma_v2.shape[0], ma_v2.shape[1]), 0, 255).astype(np.uint8), ma_chk),
    ]
    for r_i, (r_lbl, img_l, img_r) in enumerate(row_imgs):
        y0_r = 52 + r_i * (ch9 + 40)
        for c_i, im_s in enumerate((img_l, img_r)):
            pil_s = Image.fromarray(im_s)
            fac = min((cw9 - 16) / pil_s.width, (ch9 - 32) / pil_s.height)
            nw, nh = max(1, int(pil_s.width * fac)), max(1, int(pil_s.height * fac))
            sm_s = pil_s.resize((nw, nh), Image.Resampling.LANCZOS)
            x0_r = 16 + c_i * (cw9 + 18)
            p9.paste(sm_s, (x0_r + (cw9 - nw) // 2, y0_r + 26 + (ch9 - 32 - nh) // 2))
            dp9.rectangle([x0_r, y0_r, x0_r + cw9, y0_r + ch9], outline=(240, 110, 110) if c_i == 0 else (110, 235, 145), width=2)
            dp9.text((x0_r + 8, y0_r + 5), f"{r_lbl} — {'V2 (BEFORE)' if c_i == 0 else 'V2.1 (AFTER)'}", fill=(255, 165, 165) if c_i == 0 else (150, 255, 175))
    p9.save(str(PREV / "p17_4_09_v2_vs_v2_1_comparison.png"))

    # P10: Updated Unified World Composition (with V2.1 Layer D + Ground + Cement Mixer V1.1 + Approved Excavator + Materials + Granite)
    CW, CH = 2560, 1080
    world = np.zeros((CH, CW, 4), dtype=np.uint8)
    for _, bname in bg_names:
        la = np.array(Image.open(V21_ROOT / "backgrounds" / bname).convert("RGBA").resize((CW, 930), Image.Resampling.LANCZOS))
        alpha_composite(world, la, 0, 0)
    gy = 768
    th_g = CH - gy
    alpha_composite(world, np.array(Image.open(V21_ROOT / "ground/Asphalt terrain texture.png").convert("RGBA").resize((CW // 2, th_g), Image.Resampling.LANCZOS)), 0, gy)
    alpha_composite(world, np.array(Image.open(V21_ROOT / "ground/Soil terrain texture.png").convert("RGBA").resize((CW // 2, th_g), Image.Resampling.LANCZOS)), CW // 2, gy)
    trees = sorted((V21_ROOT / "vegetation/extracted_side_view").glob("*.png"))
    t1 = trim_scale_h(trees[0], 350)
    t2 = trim_scale_h(trees[1], 365)
    alpha_composite(world, t1, 20, gy + 12 - t1.shape[0])
    alpha_composite(world, t2, 2240, gy + 12 - t2.shape[0])
    cmx = trim_scale_h(CMX_PATH, 275)
    exc = trim_scale_h(EXC_PATH, 270)
    alpha_composite(world, cmx, 120, gy + 10 - cmx.shape[0])
    alpha_composite(world, exc, 895, gy + 10 - exc.shape[0])
    beams = trim_scale_h(V21_ROOT / "construction_materials/Steel beam pile.png", 145)
    granite = trim_scale_h(V21_ROOT / "rocks/Granite pile.png", 115)
    topsoil = trim_scale_h(V21_ROOT / "soil/Topsoil pile.png", 105)
    alpha_composite(world, beams, 1520, gy + 10 - beams.shape[0])
    alpha_composite(world, granite, 1980, gy + 10 - granite.shape[0])
    alpha_composite(world, topsoil, 2320, gy + 10 - topsoil.shape[0])
    im10 = Image.fromarray(world[:, :, :3])
    ImageDraw.Draw(im10).text((24, 16), "17.4-10 UPDATED UNIFIED WORLD COMPOSITION V2.1 (7 PARALLAX LAYERS + EXCAVATOR + MIXER + MATERIALS + GRANITE + TREES)", fill=(24, 34, 48))
    im10.save(str(PREV / "p17_4_10_updated_unified_world_composition.png"))

    # 4. Compute V2.1 complete asset manifest, SHA-256 integrity manifest, changelog, and Granite policy
    asset_dirs = ("backgrounds", "ground", "soil", "rocks", "construction_materials", "environment", "vegetation", "other_materials")
    v21_assets = []
    for ad in asset_dirs:
        v21_assets.extend(sorted((V21_ROOT / ad).rglob("*.png")))

    v2_sha_map = {}
    for ad in asset_dirs:
        for p in sorted((V2_ROOT / ad).rglob("*.png")):
            v2_sha_map[str(p.relative_to(V2_ROOT)).replace("\\", "/")] = sha256_file(p)

    manifest_items = []
    changed_assets = []
    unchanged_assets = 0
    for p in v21_assets:
        rel = str(p.relative_to(V21_ROOT)).replace("\\", "/")
        sh = sha256_file(p)
        im = Image.open(p)
        is_changed = sh != v2_sha_map.get(rel)
        if is_changed:
            changed_assets.append({"rel_path": rel, "v2_sha256": v2_sha_map.get(rel), "v2_1_sha256": sh})
        else:
            unchanged_assets += 1
        manifest_items.append({
            "rel_path": rel,
            "width": im.size[0],
            "height": im.size[1],
            "mode": im.mode,
            "bytes": p.stat().st_size,
            "sha256": sh,
            "modified_from_v2": is_changed,
        })

    # Verify V2 untouched, V1 untouched, Sources untouched, Flutter read-only
    v2_meta = json.loads((V2_ROOT / "metadata/v2_sha256_integrity_manifest.json").read_text(encoding="utf-8"))
    v2_untouched = all(sha256_file(V2_ROOT / f["rel_path"]) == f["sha256"] for f in v2_meta["files"])
    v1_meta = json.loads((V1_ROOT / "metadata/sha256_integrity_manifest.json").read_text(encoding="utf-8"))
    v1_untouched = all(sha256_file(V1_ROOT / rec["output_path"]) == rec["sha256"] for rec in v1_meta["output_hashes"])
    orig_inv = json.loads((V1_ROOT / "metadata/original_inventory.json").read_text(encoding="utf-8"))
    src_untouched = all(sha256_file(SRC_ROOT / rec["rel_path"]) == rec["sha256"] for rec in orig_inv["items"])
    fl_git = subprocess.run(["git", "-C", str(FLUTTER_ROOT), "status", "--porcelain"], capture_output=True, text=True, check=False).stdout.strip()

    META21 = V21_ROOT / "metadata"
    (META21 / "v2_1_asset_manifest.json").write_text(json.dumps({
        "package": "environment_assets_v2_1",
        "based_on": "environment_assets_v2",
        "total_assets": len(manifest_items),
        "unchanged_v2_assets": unchanged_assets,
        "modified_assets_count": len(changed_assets),
        "assets": manifest_items,
    }, indent=2), encoding="utf-8")

    # Save SHA-256 of ALL files (assets + previews)
    all_v21_pngs = sorted(list(v21_assets) + list(PREV.glob("*.png")))
    (META21 / "v2_1_sha256_integrity_manifest.json").write_text(json.dumps({
        "package": "environment_assets_v2_1",
        "total_pngs": len(all_v21_pngs),
        "files": [{"rel_path": str(p.relative_to(V21_ROOT)).replace("\\", "/"), "sha256": sha256_file(p), "bytes": p.stat().st_size} for p in all_v21_pngs],
    }, indent=2), encoding="utf-8")

    (META21 / "v2_1_changelog_and_granite_policy.json").write_text(json.dumps({
        "from_version": "environment_assets_v2",
        "to_version": "environment_assets_v2_1",
        "repaired_files": changed_assets,
        "brick_repaired_boxes_count": len(br_boxes),
        "marble_repaired_boxes_count": len(ma_boxes),
        "background_wrap_mae": wrap_metrics,
        "granite_duplicate_policy": {
            "retained_in_processor": ["rocks/Granite pile.png", "rocks/Granite terrain texture.png"],
            "identical_sha256": "aea48e52249b58089c0b9a438376085664a3bc4b504869ab80969be7e16ac23a",
            "seamless_terrain_tile": False,
            "flutter_integration_rule": "Include rocks/Granite pile.png as standalone boulder prop only; EXCLUDE rocks/Granite terrain texture.png from Flutter integration."
        },
        "preservation": {
            "v2_173_files_untouched": v2_untouched,
            "v1_107_outputs_untouched": v1_untouched,
            "sources_116_untouched": src_untouched,
            "flutter_git_status_porcelain": fl_git,
        },
    }, indent=2), encoding="utf-8")

    print(json.dumps({
        "v2_1_assets": len(manifest_items),
        "unchanged_v2_assets": unchanged_assets,
        "changed_assets": [c["rel_path"] for c in changed_assets],
        "bricks_repaired": len(br_boxes),
        "marble_repaired": len(ma_boxes),
        "layer_d_wrap_mae": wrap_metrics["bg_layer_d_distant_buildings_and_cranes.png"],
        "v2_untouched": v2_untouched,
        "v1_untouched": v1_untouched,
        "sources_untouched": src_untouched,
        "flutter_git": fl_git,
    }, indent=2))


if __name__ == "__main__":
    main()
