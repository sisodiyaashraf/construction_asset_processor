"""Render Phase 17.1.3 V1.2 previews, 0/90/180 articulation & Before (V1.1) vs After (V1.2) closeups."""

import json
import math
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_1_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_1"
V1_2_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_2"
MASTER_PATH = V1_2_ROOT / "master" / "cement_mixer_truck_master.png"
COMP_DIR = V1_2_ROOT / "components"
META_DIR = V1_2_ROOT / "metadata"
MAN_DIR = V1_2_ROOT / "manifests"
PREV_DIR = V1_2_ROOT / "previews"


def fit_to_bg(rgba: np.ndarray, bg_rgb: Tuple[int, int, int]) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg = rgba[:, :, :3].astype(np.float32)
    bg = np.full_like(fg, bg_rgb, dtype=np.float32)
    return np.clip(a * fg + (1.0 - a) * bg, 0, 255).astype(np.uint8)


def checker_bg(h: int, w: int, tile: int = 12) -> np.ndarray:
    yy, xx = np.indices((h, w))
    c = ((yy // tile) + (xx // tile)) % 2
    out = np.empty((h, w, 3), dtype=np.uint8)
    out[c == 0] = (205, 210, 218)
    out[c == 1] = (155, 162, 172)
    return out


def over_checker(rgba: np.ndarray, tile: int = 10) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    bg = checker_bg(rgba.shape[0], rgba.shape[1], tile=tile).astype(np.float32)
    return np.clip(a * rgba[:, :, :3].astype(np.float32) + (1.0 - a) * bg, 0, 255).astype(np.uint8)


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
    out_a = sa + da * (1.0 - sa)
    out_rgb = (sub[:, :, :3].astype(np.float32) * sa + dst[:, :, :3].astype(np.float32) * da * (1.0 - sa)) / np.maximum(out_a, 1e-5)
    dst[:, :, :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    dst[:, :, 3] = np.clip(out_a[:, :, 0] * 255.0, 0, 255).astype(np.uint8)


def rotate_point_cv2(pt: Tuple[float, float], piv: Tuple[float, float], angle_ccw_deg: float) -> Tuple[float, float]:
    th = math.radians(angle_ccw_deg)
    dx, dy = pt[0] - piv[0], pt[1] - piv[1]
    return (
        piv[0] + dx * math.cos(th) + dy * math.sin(th),
        piv[1] - dx * math.sin(th) + dy * math.cos(th),
    )


def place_rotated(canvas: np.ndarray, sprite: np.ndarray, pivot_local: Tuple[float, float], target_world: Tuple[float, float], angle_ccw_deg: float) -> None:
    sh, sw = sprite.shape[:2]
    pad = int(math.hypot(sw, sh)) + 16
    tmp = np.zeros((pad * 2, pad * 2, 4), dtype=np.uint8)
    cx_t, cy_t = pad, pad
    ox = int(round(cx_t - pivot_local[0]))
    oy = int(round(cy_t - pivot_local[1]))
    alpha_composite(tmp, sprite, ox, oy)
    M = cv2.getRotationMatrix2D((cx_t, cy_t), angle_ccw_deg, 1.0)
    rot = cv2.warpAffine(tmp, M, (pad * 2, pad * 2), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    alpha_composite(canvas, rot, int(round(target_world[0] - cx_t)), int(round(target_world[1] - cy_t)))


def assemble_subset(entries: List[dict], sprites: Dict[str, Tuple[np.ndarray, Tuple[int, int]]], W: int, H: int, allowed_ids=None) -> np.ndarray:
    c = np.zeros((H, W, 4), dtype=np.uint8)
    for e in entries:
        cid = e["component_id"]
        if allowed_ids is not None and cid not in allowed_ids:
            continue
        sp, (wx, wy) = sprites[cid]
        alpha_composite(c, sp, wx, wy)
    return c


def crop_tight(arr: np.ndarray, pad: int = 30) -> Tuple[np.ndarray, Tuple[int, int]]:
    ys, xs = np.where(arr[:, :, 3] > 5)
    if len(xs) == 0:
        return arr, (0, 0)
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(arr.shape[1], int(xs.max()) + pad)
    y1 = min(arr.shape[0], int(ys.max()) + pad)
    return arr[y0:y1, x0:x1], (x0, y0)


def render_chute_pose(entries, sprites, W, H, unfold_deg: float, chute_tilt_deg: float) -> np.ndarray:
    skip = {"cmx_discharge_chute_main", "cmx_discharge_chute_extension", "cmx_chute_hydraulic_barrel", "cmx_chute_hydraulic_piston"}
    canvas = np.zeros((H, W, 4), dtype=np.uint8)
    chute_sp, (cwx, cwy) = sprites["cmx_discharge_chute_main"]
    ext_sp, (ewx, ewy) = sprites["cmx_discharge_chute_extension"]
    bar_sp, (bwx, bwy) = sprites["cmx_chute_hydraulic_barrel"]
    pis_sp, (pwx, pwy) = sprites["cmx_chute_hydraulic_piston"]

    pivot_chute = (435.0, 705.0)
    hinge_ext = (254.0, 807.0)
    base_pin = (418.0, 910.0)
    rod_pin = (318.0, 859.0)

    lug_x, lug_y = rotate_point_cv2(rod_pin, pivot_chute, chute_tilt_deg)
    ang_base = math.degrees(math.atan2(-(rod_pin[1] - base_pin[1]), rod_pin[0] - base_pin[0]))
    ang_new = math.degrees(math.atan2(-(lug_y - base_pin[1]), lug_x - base_pin[0]))
    d_ang = ang_new - ang_base

    chute_layer = np.zeros((H, W, 4), dtype=np.uint8)
    if unfold_deg == 0.0 and chute_tilt_deg == 0.0:
        alpha_composite(chute_layer, chute_sp, cwx, cwy)
        alpha_composite(chute_layer, ext_sp, ewx, ewy)
    else:
        place_rotated(chute_layer, ext_sp, (hinge_ext[0] - ewx, hinge_ext[1] - ewy), hinge_ext, unfold_deg)
        alpha_composite(chute_layer, chute_sp, cwx, cwy)

    for e in entries:
        cid = e["component_id"]
        if cid not in skip:
            sp, (wx, wy) = sprites[cid]
            alpha_composite(canvas, sp, wx, wy)
        elif cid == "cmx_chute_hydraulic_barrel":
            place_rotated(canvas, bar_sp, (base_pin[0] - bwx, base_pin[1] - bwy), base_pin, d_ang)
        elif cid == "cmx_chute_hydraulic_piston":
            place_rotated(canvas, pis_sp, (rod_pin[0] - pwx, rod_pin[1] - pwy), (lug_x, lug_y), d_ang)
        elif cid == "cmx_discharge_chute_main":
            place_rotated(canvas, chute_layer, pivot_chute, pivot_chute, chute_tilt_deg)
    return canvas


def main():
    master = np.array(Image.open(MASTER_PATH).convert("RGBA"), dtype=np.uint8)
    H, W = master.shape[:2]
    comp_manifest = json.loads((META_DIR / "cement_mixer_component_manifest.json").read_text(encoding="utf-8"))
    pkg_manifest = json.loads((MAN_DIR / "cement_mixer_package_manifest.json").read_text(encoding="utf-8"))
    entries = comp_manifest["components"]
    sprites = {}
    for e in entries:
        cid = e["component_id"]
        sprites[cid] = (np.array(Image.open(COMP_DIR / e["filename"]).convert("RGBA"), dtype=np.uint8), tuple(e["world_placement_xy"]))

    v11_manifest = json.loads((V1_1_ROOT / "metadata" / "cement_mixer_component_manifest.json").read_text(encoding="utf-8"))
    v11_entries = v11_manifest["components"]
    v11_sprites = {
        e["component_id"]: (np.array(Image.open(V1_1_ROOT / "components" / e["filename"]).convert("RGBA"), dtype=np.uint8), tuple(e["world_placement_xy"]))
        for e in v11_entries
    }

    DARK_BG = (24, 28, 36)

    # Full assembly preview
    full_arr = assemble_subset(entries, sprites, W, H)
    im09 = Image.fromarray(fit_to_bg(full_arr, DARK_BG))
    ImageDraw.Draw(im09).text((32, 24), f"PREVIEW 09 - FULL MODULAR ASSEMBLY V1.2 ({len(entries)} COMPONENTS, IoU={pkg_manifest['reassembly_iou']})", fill=(255, 220, 120))
    im09.save(str(PREV_DIR / "09_full_modular_assembly.png"))

    # Rear hopper, support & ladder preview (Defect A visible in standalone rear cluster)
    rear_ids = {
        "cmx_loading_hopper", "cmx_rear_frame_and_railings", "cmx_access_ladder", "cmx_drum_rear_support",
        "cmx_chute_pivot_assembly", "cmx_discharge_chute_main", "cmx_discharge_chute_extension",
        "cmx_chute_support_arm", "cmx_chute_hydraulic_barrel", "cmx_chute_hydraulic_piston",
    }
    rear_arr = assemble_subset(entries, sprites, W, H, rear_ids)
    crop5, _ = crop_tight(rear_arr, pad=55)
    im05 = Image.fromarray(fit_to_bg(crop5, DARK_BG))
    ImageDraw.Draw(im05).text((24, 18), "PREVIEW 05 - REAR HOPPER, REAR SUPPORT & LADDER V1.2 (DEFECT A FIXED)", fill=(255, 220, 120))
    im05.save(str(PREV_DIR / "05_rear_loading_hopper_and_ladder.png"))

    # Chute 0 deg, 90 deg, 180 deg previews
    im06 = Image.fromarray(fit_to_bg(full_arr[240:1080, 60:860], DARK_BG))
    ImageDraw.Draw(im06).text((20, 18), "PREVIEW 06 - DISCHARGE CHUTE RETRACTED (0 DEG) V1.2", fill=(255, 220, 120))
    im06.save(str(PREV_DIR / "06_discharge_chute_retracted.png"))

    inter_arr = render_chute_pose(entries, sprites, W, H, unfold_deg=90.0, chute_tilt_deg=1.5)
    im07b = Image.fromarray(fit_to_bg(inter_arr[240:1080, 60:860], DARK_BG))
    ImageDraw.Draw(im07b).text((20, 18), "PREVIEW 07b - DISCHARGE CHUTE INTERMEDIATE (90 DEG UNFOLD, 1.5 DEG TILT) V1.2", fill=(255, 220, 120))
    im07b.save(str(PREV_DIR / "07b_discharge_chute_intermediate.png"))

    ext_arr = render_chute_pose(entries, sprites, W, H, unfold_deg=180.0, chute_tilt_deg=3.0)
    im07 = Image.fromarray(fit_to_bg(ext_arr[240:1080, 60:860], DARK_BG))
    ImageDraw.Draw(im07).text((20, 18), "PREVIEW 07 - DISCHARGE CHUTE EXTENDED (180 DEG UNFOLD, 3.0 DEG TILT) V1.2", fill=(255, 220, 120))
    im07.save(str(PREV_DIR / "07_discharge_chute_extended.png"))

    # Master vs Assembled comparison
    m_crop, _ = crop_tight(master, pad=24)
    r_crop, _ = crop_tight(full_arr, pad=24)
    sc12 = 0.55
    mw, mh = int(m_crop.shape[1] * sc12), int(m_crop.shape[0] * sc12)
    rw_, rh_ = int(r_crop.shape[1] * sc12), int(r_crop.shape[0] * sc12)
    m_sm = fit_to_bg(np.array(Image.fromarray(m_crop).resize((mw, mh), Image.Resampling.LANCZOS)), DARK_BG)
    r_sm = fit_to_bg(np.array(Image.fromarray(r_crop).resize((rw_, rh_), Image.Resampling.LANCZOS)), DARK_BG)
    p12 = np.full((mh + rh_ + 110, max(mw, rw_) + 40, 3), DARK_BG, dtype=np.uint8)
    p12[45 : 45 + mh, 20 : 20 + mw] = m_sm
    p12[75 + mh : 75 + mh + rh_, 20 : 20 + rw_] = r_sm
    im12 = Image.fromarray(p12)
    ImageDraw.Draw(im12).text((24, 12), f"MASTER (TOP) vs 39-COMPONENT V1.2 REASSEMBLY (BOTTOM) - IoU={pkg_manifest['reassembly_iou']}, RGB_DIFF={pkg_manifest['mean_rgb_diff']}", fill=(255, 220, 120))
    im12.save(str(PREV_DIR / "12_master_vs_assembled_comparison.png"))

    # Before (V1.1) vs After (V1.2) zoomed checkerboard defect close-up sheet
    def make_pair_row(title: str, arr11: np.ndarray, arr12: np.ndarray, box=None, cell_w=540, cell_h=340):
        if box is not None:
            x0, y0, x1, y1 = box
            arr11 = arr11[y0:y1, x0:x1]
            arr12 = arr12[y0:y1, x0:x1]
        row = np.full((cell_h + 36, cell_w * 2 + 30, 3), (22, 26, 34), dtype=np.uint8)
        imr = Image.fromarray(row)
        dr = ImageDraw.Draw(imr)
        for col_i, (tag, arr_s) in enumerate([("BEFORE (V1.1)", arr11), ("AFTER (V1.2 POLISHED)", arr12)]):
            xp = 10 + col_i * (cell_w + 10)
            sh, sw = arr_s.shape[:2]
            fac = min((cell_w - 16) / max(1, sw), (cell_h - 32) / max(1, sh))
            nw, nh = max(1, int(sw * fac)), max(1, int(sh * fac))
            vis = np.array(Image.fromarray(over_checker(arr_s, tile=6)).resize((nw, nh), Image.Resampling.NEAREST))
            imr.paste(Image.fromarray(vis), (xp + (cell_w - nw) // 2, 28 + (cell_h - 32 - nh) // 2))
            dr.rectangle([xp, 4, xp + cell_w, cell_h + 24], outline=(90, 105, 128), width=2)
            dr.text((xp + 8, 8), f"{title} — {tag}", fill=(255, 160, 160) if col_i == 0 else (150, 255, 175))
        return np.array(imr)

    # Also build V1.1 vs V1.2 pose closeups at mouth junction
    inter_11 = render_chute_pose(v11_entries, v11_sprites, W, H, unfold_deg=90.0, chute_tilt_deg=1.5)
    ext_11 = render_chute_pose(v11_entries, v11_sprites, W, H, unfold_deg=180.0, chute_tilt_deg=3.0)
    full_11 = assemble_subset(v11_entries, v11_sprites, W, H)

    # World junction box around (254, 807): [160..340, 725..885]
    jbox = (160, 725, 340, 885)
    rows = [
        make_pair_row("DEFECT A: cmx_drum_rear_support (Saddle Zoom)", v11_sprites["cmx_drum_rear_support"][0], sprites["cmx_drum_rear_support"][0], box=(45, 55, 165, 195)),
        make_pair_row("DEFECT B: cmx_chute_hydraulic_piston (12x Native)", v11_sprites["cmx_chute_hydraulic_piston"][0], sprites["cmx_chute_hydraulic_piston"][0]),
        make_pair_row("DEFECT C (Standalone): cmx_discharge_chute_extension (Hinge Zoom)", v11_sprites["cmx_discharge_chute_extension"][0], sprites["cmx_discharge_chute_extension"][0], box=(10, 65, 95, 114)),
        make_pair_row("DEFECT C Pose 0 deg (Retracted Junction)", full_11, full_arr, box=jbox),
        make_pair_row("DEFECT C Pose 90 deg (Intermediate Junction)", inter_11, inter_arr, box=jbox),
        make_pair_row("DEFECT C Pose 180 deg (Extended Junction)", ext_11, ext_arr, box=jbox),
    ]
    sheet = np.vstack(rows)
    Image.fromarray(sheet).save(str(PREV_DIR / "15_defect_a_b_c_before_after_closeups.png"))

    # Also build piston + barrel assembly zoom!
    pbar_box = (300, 835, 450, 935)
    pbar_sheet = np.vstack([
        make_pair_row("DEFECT B Assembled Piston + Barrel (0 deg)", full_11, full_arr, box=pbar_box, cell_h=240),
        make_pair_row("DEFECT B Assembled Piston + Barrel (180 deg)", ext_11, ext_arr, box=pbar_box, cell_h=240),
    ])
    Image.fromarray(pbar_sheet).save(str(PREV_DIR / "16_piston_barrel_connection_closeup.png"))
    print("Saved all V1.2 previews to", PREV_DIR)


if __name__ == "__main__":
    main()
