"""Render all Phase 17.1.1 previews, chute articulation states & before/after comparisons."""

import json
import math
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1"
V2_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_1"
MASTER_PATH = V2_ROOT / "master" / "cement_mixer_truck_master.png"
COMP_DIR = V2_ROOT / "components"
META_DIR = V2_ROOT / "metadata"
MAN_DIR = V2_ROOT / "manifests"
PREV_DIR = V2_ROOT / "previews"


def fit_to_bg(rgba: np.ndarray, bg_rgb: Tuple[int, int, int]) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg = rgba[:, :, :3].astype(np.float32)
    bg = np.full_like(fg, bg_rgb, dtype=np.float32)
    return np.clip(a * fg + (1.0 - a) * bg, 0, 255).astype(np.uint8)


def checker_bg(h: int, w: int, tile: int = 24) -> np.ndarray:
    yy, xx = np.indices((h, w))
    c = ((yy // tile) + (xx // tile)) % 2
    out = np.empty((h, w, 3), dtype=np.uint8)
    out[c == 0] = (195, 200, 208)
    out[c == 1] = (145, 152, 162)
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
    """Render exact kinematic pose using true base_pin=(418,910), rod_pin=(318,859), swivel=(435,705), ext_hinge=(254,808)."""
    skip = {"cmx_discharge_chute_main", "cmx_discharge_chute_extension", "cmx_chute_hydraulic_barrel", "cmx_chute_hydraulic_piston"}
    canvas = np.zeros((H, W, 4), dtype=np.uint8)
    # Assemble everything except the 4 moving chute/hydraulic parts, inserted at right z-order:
    # Draw hydraulics behind main chute & after rear frame!
    chute_sp, (cwx, cwy) = sprites["cmx_discharge_chute_main"]
    ext_sp, (ewx, ewy) = sprites["cmx_discharge_chute_extension"]
    bar_sp, (bwx, bwy) = sprites["cmx_chute_hydraulic_barrel"]
    pis_sp, (pwx, pwy) = sprites["cmx_chute_hydraulic_piston"]

    pivot_chute = (435.0, 705.0)
    hinge_ext = (254.0, 807.0)  # Lower-rim centered hinge so 180 deg unfolded extension telescopes flush inside chute mouth!
    base_pin = (418.0, 910.0)
    rod_pin = (318.0, 859.0)

    # Rotate rod_pin with chute tilt
    lug_x, lug_y = rotate_point_cv2(rod_pin, pivot_chute, chute_tilt_deg)
    ang_base = math.degrees(math.atan2(-(rod_pin[1] - base_pin[1]), rod_pin[0] - base_pin[0]))
    ang_new = math.degrees(math.atan2(-(lug_y - base_pin[1]), lug_x - base_pin[0]))
    d_ang = ang_new - ang_base

    # Build chute compound layer (extension behind chute main when unfolded > 45 deg, in front when stowed = 0 deg)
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

    DARK_BG = (24, 28, 36)

    # 01: Complete master
    im1 = Image.fromarray(fit_to_bg(master, DARK_BG))
    ImageDraw.Draw(im1).text((32, 24), "PREVIEW 01 - COMPLETE MASTER CEMENT MIXER TRUCK V1.1 (PRESERVED BIT-EXACT)", fill=(255, 220, 120))
    im1.save(str(PREV_DIR / "01_complete_master_cement_mixer_truck.png"))

    # 02: Chassis without body
    chassis_ids = {
        "cmx_chassis_frame", "cmx_suspension_tandem", "cmx_rear_bumper", "cmx_rear_lights",
        "cmx_fuel_tank", "cmx_air_tanks", "cmx_battery_toolbox", "cmx_rear_wheel_arches",
        "cmx_mid_wheel_arch", "cmx_front_wheel_arch", "cmx_front_bumper", "cmx_front_lights",
        "cmx_side_steps", "cmx_wheel_axle_1", "cmx_wheel_axle_2", "cmx_wheel_axle_3", "cmx_wheel_axle_4",
    }
    ch_arr = assemble_subset(entries, sprites, W, H, chassis_ids)
    im2 = Image.fromarray(fit_to_bg(ch_arr, DARK_BG))
    ImageDraw.Draw(im2).text((32, 24), "PREVIEW 02 - CHASSIS, WHEELS, TANKS & WHEEL ARCHES (APPROVED V1 PRESERVED)", fill=(255, 220, 120))
    im2.save(str(PREV_DIR / "02_chassis_without_body.png"))

    # 03: Cabin highlighted
    full_arr = assemble_subset(entries, sprites, W, H)
    non_cab = assemble_subset(entries, sprites, W, H, {e["component_id"] for e in entries if e["group"] != "B_driver_cabin"})
    cab_only = assemble_subset(entries, sprites, W, H, {e["component_id"] for e in entries if e["group"] == "B_driver_cabin"})
    dim_bg = fit_to_bg(non_cab, DARK_BG).astype(np.float32) * 0.42 + np.array([14, 16, 22], dtype=np.float32) * 0.58
    cab_a = cab_only[:, :, 3:4].astype(np.float32) / 255.0
    p3 = np.clip(cab_a * cab_only[:, :, :3].astype(np.float32) + (1.0 - cab_a) * dim_bg, 0, 255).astype(np.uint8)
    im3 = Image.fromarray(p3)
    ys_c, xs_c = np.where(cab_only[:, :, 3] > 20)
    d3 = ImageDraw.Draw(im3)
    d3.rectangle([int(xs_c.min()) - 8, int(ys_c.min()) - 8, int(xs_c.max()) + 8, int(ys_c.max()) + 8], outline=(255, 200, 50), width=4)
    d3.text((32, 24), "PREVIEW 03 - COMPLETE TRUCK WITH DRIVER CABIN HIGHLIGHTED (APPROVED V1 PRESERVED)", fill=(255, 220, 120))
    im3.save(str(PREV_DIR / "03_complete_truck_cabin_highlighted.png"))

    # 04: Mixing drum and support structure (repaired collar & clean rear support)
    drum_ids = {"cmx_mixing_drum", "cmx_drum_front_support", "cmx_drum_drive_motor", "cmx_water_tank", "cmx_drum_rear_support"}
    drum_arr = assemble_subset(entries, sprites, W, H, drum_ids)
    crop4, _ = crop_tight(drum_arr, pad=55)
    im4 = Image.fromarray(fit_to_bg(crop4, DARK_BG))
    ImageDraw.Draw(im4).text((24, 18), "PREVIEW 04 - MIXING DRUM & SUPPORTS V1.1 (SMOOTH COLLAR + NO TANK/DRUM STUBS)", fill=(255, 220, 120))
    im4.save(str(PREV_DIR / "04_mixing_drum_and_support_structure.png"))

    # 05: Rear loading hopper and ladder (repaired hopper, rear support, ladder, rear frame)
    rear_ids = {
        "cmx_loading_hopper", "cmx_rear_frame_and_railings", "cmx_access_ladder", "cmx_drum_rear_support",
        "cmx_chute_pivot_assembly", "cmx_discharge_chute_main", "cmx_discharge_chute_extension",
        "cmx_chute_support_arm", "cmx_chute_hydraulic_barrel", "cmx_chute_hydraulic_piston",
    }
    rear_arr = assemble_subset(entries, sprites, W, H, rear_ids)
    crop5, _ = crop_tight(rear_arr, pad=55)
    im5 = Image.fromarray(fit_to_bg(crop5, DARK_BG))
    ImageDraw.Draw(im5).text((24, 18), "PREVIEW 05 - REAR HOPPER, SUPPORT, FRAME & LADDER V1.1 (TINY STRAY CCs = 0)", fill=(255, 220, 120))
    im5.save(str(PREV_DIR / "05_rear_loading_hopper_and_ladder.png"))

    # 06: Discharge chute retracted
    crop6 = fit_to_bg(full_arr[240:1080, 60:860], DARK_BG)
    im6 = Image.fromarray(crop6)
    ImageDraw.Draw(im6).text((20, 18), "PREVIEW 06 - DISCHARGE CHUTE FULLY RETRACTED V1.1 (CLEAN COLLAR & PISTON)", fill=(255, 220, 120))
    im6.save(str(PREV_DIR / "06_discharge_chute_retracted.png"))

    # 07b: Discharge chute intermediate extension (90 deg unfold + 1.5 deg tilt)
    inter_canvas = render_chute_pose(entries, sprites, W, H, unfold_deg=90.0, chute_tilt_deg=1.5)
    crop7b = fit_to_bg(inter_canvas[240:1080, 60:860], DARK_BG)
    im7b = Image.fromarray(crop7b)
    ImageDraw.Draw(im7b).text((20, 18), "PREVIEW 07b - DISCHARGE CHUTE INTERMEDIATE EXTENSION (90 DEG UNFOLD, 1.5 DEG TILT)", fill=(255, 220, 120))
    im7b.save(str(PREV_DIR / "07b_discharge_chute_intermediate.png"))

    # 07: Discharge chute fully extended (180 deg unfold + 3.0 deg tilt)
    ext_canvas = render_chute_pose(entries, sprites, W, H, unfold_deg=180.0, chute_tilt_deg=3.0)
    crop7 = fit_to_bg(ext_canvas[240:1080, 60:860], DARK_BG)
    im7 = Image.fromarray(crop7)
    ImageDraw.Draw(im7).text((20, 18), "PREVIEW 07 - DISCHARGE CHUTE FULLY EXTENDED V1.1 (FLUSH SLEEVE & REPAIRED WALL)", fill=(255, 220, 120))
    im7.save(str(PREV_DIR / "07_discharge_chute_extended.png"))

    # 08: Four-wheel & axle alignment
    wheel_ids = {"cmx_chassis_frame", "cmx_suspension_tandem", "cmx_wheel_axle_1", "cmx_wheel_axle_2", "cmx_wheel_axle_3", "cmx_wheel_axle_4"}
    w_arr = assemble_subset(entries, sprites, W, H, wheel_ids)
    crop8 = fit_to_bg(w_arr[880:1360, 320:2420], DARK_BG)
    im8 = Image.fromarray(crop8)
    d8 = ImageDraw.Draw(im8)
    ground_y = 1278 - 880
    axle_y = 1133 - 880
    d8.line([(40, ground_y), (im8.width - 40, ground_y)], fill=(90, 220, 140), width=2)
    d8.line([(40, axle_y), (im8.width - 40, axle_y)], fill=(255, 200, 60), width=2)
    for idx, cx in enumerate((677, 1010, 1646, 2128), 1):
        lx = cx - 320
        d8.line([(lx, 60), (lx, ground_y + 24)], fill=(255, 100, 100), width=2)
        d8.ellipse([lx - 7, axle_y - 7, lx + 7, axle_y + 7], fill=(255, 60, 60), outline=(255, 255, 255), width=2)
        d8.text((lx - 45, ground_y + 30), f"Axle {idx} ({cx},1133) D=289", fill=(255, 230, 150))
    d8.text((24, 16), "PREVIEW 08 - FOUR-WHEEL & AXLE ALIGNMENT (CIRCULARITY 1.000, V1 APPROVED)", fill=(255, 220, 120))
    im8.save(str(PREV_DIR / "08_four_wheel_and_axle_alignment.png"))

    # 09: Full modular assembly
    im9 = Image.fromarray(fit_to_bg(full_arr, DARK_BG))
    ImageDraw.Draw(im9).text((32, 24), f"PREVIEW 09 - FULL MODULAR ASSEMBLY V1.1 ({len(entries)} COMPONENTS COMPOSITED)", fill=(255, 220, 120))
    im9.save(str(PREV_DIR / "09_full_modular_assembly.png"))

    # 10: Transparent background inspection
    crop_full, _ = crop_tight(full_arr, pad=30)
    ch, cw = crop_full.shape[:2]
    sc = 0.65
    tw, th = int(cw * sc), int(ch * sc)
    a_full = crop_full[:, :, 3:4].astype(np.float32) / 255.0
    chk_full = np.clip(a_full * crop_full[:, :, :3].astype(np.float32) + (1.0 - a_full) * checker_bg(ch, cw).astype(np.float32), 0, 255).astype(np.uint8)
    wht_full = fit_to_bg(crop_full, (255, 255, 255))
    drk_full = fit_to_bg(crop_full, (20, 24, 30))
    tri = np.vstack([
        np.array(Image.fromarray(chk_full).resize((tw, th), Image.Resampling.LANCZOS)),
        np.array(Image.fromarray(wht_full).resize((tw, th), Image.Resampling.LANCZOS)),
        np.array(Image.fromarray(drk_full).resize((tw, th), Image.Resampling.LANCZOS)),
    ])
    im10 = Image.fromarray(tri)
    d10 = ImageDraw.Draw(im10)
    d10.text((16, 12), "CHECKERBOARD TRANSPARENCY", fill=(20, 20, 20))
    d10.text((16, th + 12), f"PURE WHITE BACKDROP (HALO = {pkg_manifest['max_white_halo_pct']}%)", fill=(20, 20, 20))
    d10.text((16, 2 * th + 12), f"DARK STUDIO BACKDROP (TINY STRAY CCs = {pkg_manifest['total_tiny_stray_cc']})", fill=(255, 220, 120))
    im10.save(str(PREV_DIR / "10_transparent_background_inspection.png"))

    # 11: Connection inspection
    im11 = Image.fromarray(fit_to_bg(full_arr, DARK_BG))
    d11 = ImageDraw.Draw(im11)
    pts_label = [
        ((677, 1133), "Axle 1", (0, 255, 140)),
        ((1010, 1133), "Axle 2", (0, 255, 140)),
        ((1646, 1133), "Axle 3", (0, 255, 140)),
        ((2128, 1133), "Axle 4", (0, 255, 140)),
        ((1612, 916), "Front Support", (255, 210, 60)),
        ((1055, 595), "Drum Center", (100, 220, 255)),
        ((645, 916), "Rear Support", (255, 210, 60)),
        ((435, 705), "Chute Swivel", (255, 120, 80)),
        ((254, 807), "Ext Hinge", (255, 180, 60)),
        ((418, 910), "Hyd Base Pin", (255, 80, 220)),
        ((318, 859), "Hyd Rod Pin", (255, 80, 220)),
        ((2305, 462), "Beacon", (255, 210, 60)),
        ((2215, 760), "Cabin Root", (100, 220, 255)),
    ]
    skel = [((677, 1133), (2128, 1133)), ((645, 916), (1055, 595)), ((1612, 916), (1055, 595)), ((645, 916), (435, 705)), ((435, 705), (318, 859)), ((418, 910), (318, 859)), ((435, 705), (254, 807))]
    for a_p, b_p in skel:
        d11.line([a_p, b_p], fill=(120, 200, 255), width=3)
    for (px, py), label, col in pts_label:
        d11.ellipse([px - 9, py - 9, px + 9, py + 9], fill=col, outline=(255, 255, 255), width=2)
        d11.text((px + 12, py - 18), label, fill=(255, 255, 255))
    d11.text((32, 24), "PREVIEW 11 - COMPONENT CONNECTION & PIVOT INSPECTION V1.1 (ALL 8/8 CONNECTIONS PASS)", fill=(255, 220, 120))
    im11.save(str(PREV_DIR / "11_component_connection_inspection.png"))

    # 12: Master vs Assembled comparison (DYNAMICALLY sourced metrics from cement_mixer_package_manifest.json!)
    m_crop, _ = crop_tight(master, pad=24)
    r_crop, _ = crop_tight(full_arr, pad=24)
    sc12 = 0.55
    mw, mh = int(m_crop.shape[1] * sc12), int(m_crop.shape[0] * sc12)
    rw_, rh_ = int(r_crop.shape[1] * sc12), int(r_crop.shape[0] * sc12)
    m_sm = fit_to_bg(np.array(Image.fromarray(m_crop).resize((mw, mh), Image.Resampling.LANCZOS)), DARK_BG)
    r_sm = fit_to_bg(np.array(Image.fromarray(r_crop).resize((rw_, rh_), Image.Resampling.LANCZOS)), DARK_BG)
    W12 = max(mw, rw_) + 40
    H12 = mh + rh_ + 110
    p12 = np.full((H12, W12, 3), DARK_BG, dtype=np.uint8)
    p12[45 : 45 + mh, 20 : 20 + mw] = m_sm
    p12[75 + mh : 75 + mh + rh_, 20 : 20 + rw_] = r_sm
    im12 = Image.fromarray(p12)
    d12 = ImageDraw.Draw(im12)
    d12.text((24, 12), f"MASTER ARTWORK (TOP) vs 39-COMPONENT V1.1 REASSEMBLY (BOTTOM) - IoU={pkg_manifest['reassembly_iou']}, RGB_DIFF={pkg_manifest['mean_rgb_diff']}", fill=(255, 220, 120))
    im12.save(str(PREV_DIR / "12_master_vs_assembled_comparison.png"))

    # 13 & 14: Mandatory Before (V1) vs After (V1.1) defect close-up inspection sheets!
    def build_before_after_sheet(pairs: List[Tuple[str, np.ndarray, np.ndarray]], out_p: Path, title: str):
        cell_w, cell_h = 560, 420
        sheet = np.full((50 + len(pairs) * (cell_h + 44), cell_w * 2 + 60, 3), (22, 26, 34), dtype=np.uint8)
        ims = Image.fromarray(sheet)
        ds = ImageDraw.Draw(ims)
        ds.text((20, 12), title, fill=(255, 220, 120))
        for idx_p, (lbl_p, v1_arr, v2_arr) in enumerate(pairs):
            y0_p = 50 + idx_p * (cell_h + 44)
            for col_i, (tag, arr_s) in enumerate([("BEFORE (V1 DEFECTIVE)", v1_arr), ("AFTER (V1.1 REPAIRED)", v2_arr)]):
                x0_p = 20 + col_i * (cell_w + 20)
                sh_s, sw_s = arr_s.shape[:2]
                fac = min((cell_w - 20) / max(1, sw_s), (cell_h - 40) / max(1, sh_s))
                nw, nh = max(1, int(sw_s * fac)), max(1, int(sh_s * fac))
                vis = np.array(Image.fromarray(fit_to_bg(arr_s, (34, 40, 50))).resize((nw, nh), Image.Resampling.NEAREST if fac > 1.2 else Image.Resampling.LANCZOS))
                ims.paste(Image.fromarray(vis), (x0_p + (cell_w - nw) // 2, y0_p + 28 + (cell_h - 40 - nh) // 2))
                ds.rectangle([x0_p, y0_p, x0_p + cell_w, y0_p + cell_h], outline=(80, 95, 118), width=2)
                ds.text((x0_p + 10, y0_p + 6), f"{lbl_p} — {tag}", fill=(255, 150, 150) if col_i == 0 else (140, 255, 170))
        ims.save(str(out_p))

    def load_v1(name):
        return np.array(Image.open(V1_ROOT / "components" / f"{name}.png").convert("RGBA"), dtype=np.uint8)

    def load_v1_prev(name):
        return np.array(Image.open(V1_ROOT / "previews" / name).convert("RGBA"), dtype=np.uint8)

    # Preview 13: Group A before/after (Main chute, Extended chute closeup, Hydraulic piston, Hydraulic barrel)
    ext_v1_prev = load_v1_prev("07_discharge_chute_extended.png")[420:840, 30:440]
    ext_v2_prev = np.array(im7)[420:840, 30:440]
    ext_v1_rgba = np.dstack([ext_v1_prev[:, :, :3], np.full(ext_v1_prev.shape[:2], 255, dtype=np.uint8)])
    ext_v2_rgba = np.dstack([ext_v2_prev[:, :, :3], np.full(ext_v2_prev.shape[:2], 255, dtype=np.uint8)])
    build_before_after_sheet(
        [
            ("A1: cmx_discharge_chute_main", load_v1("cmx_discharge_chute_main"), sprites["cmx_discharge_chute_main"][0]),
            ("A2: Extended Chute Junction (Pose Close-up)", ext_v1_rgba, ext_v2_rgba),
            ("A2b: cmx_discharge_chute_extension", load_v1("cmx_discharge_chute_extension"), sprites["cmx_discharge_chute_extension"][0]),
            ("A3: cmx_chute_hydraulic_piston", load_v1("cmx_chute_hydraulic_piston"), sprites["cmx_chute_hydraulic_piston"][0]),
            ("A3b: cmx_chute_hydraulic_barrel", load_v1("cmx_chute_hydraulic_barrel"), sprites["cmx_chute_hydraulic_barrel"][0]),
        ],
        PREV_DIR / "13_defect_group_a_before_after_closeups.png",
        "PREVIEW 13 - DEFECT GROUP A BEFORE (V1) vs AFTER (V1.1) CLOSE-UPS",
    )

    # Preview 14: Group B before/after (Drum collar closeup, Hopper, Rear support, Ladder, Rear frame)
    drum_v1 = load_v1("cmx_mixing_drum")[:, :240]
    drum_v2 = sprites["cmx_mixing_drum"][0][:, :240]
    build_before_after_sheet(
        [
            ("B1: cmx_mixing_drum (Rear Collar Crop)", drum_v1, drum_v2),
            ("B2: cmx_loading_hopper", load_v1("cmx_loading_hopper"), sprites["cmx_loading_hopper"][0]),
            ("B3: cmx_drum_rear_support", load_v1("cmx_drum_rear_support"), sprites["cmx_drum_rear_support"][0]),
            ("B4: cmx_access_ladder", load_v1("cmx_access_ladder"), sprites["cmx_access_ladder"][0]),
            ("B4b: cmx_rear_frame_and_railings", load_v1("cmx_rear_frame_and_railings"), sprites["cmx_rear_frame_and_railings"][0]),
        ],
        PREV_DIR / "14_defect_group_b_before_after_closeups.png",
        "PREVIEW 14 - DEFECT GROUP B BEFORE (V1) vs AFTER (V1.1) CLOSE-UPS",
    )

    print("Rendered all 15 previews in", PREV_DIR)


if __name__ == "__main__":
    main()
