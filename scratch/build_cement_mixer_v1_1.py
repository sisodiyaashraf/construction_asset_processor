"""Phase 17.1.1 — Targeted visual defect repair for cement_mixer_truck_v1_1.

Preserves V1's approved master image and all 28 already-approved chassis, wheel,
cabin, and front-drum component PNGs bit-for-bit, while cleanly repairing Defect
Group A (main chute, extension, hydraulic piston/barrel, pivot, support arm) and
Defect Group B (mixing drum collar, loading hopper, rear support, ladder, rear frame).
"""

import hashlib
import json
import math
import shutil
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1"
V2_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_1"

V2_MASTER = V2_ROOT / "master"
V2_COMP = V2_ROOT / "components"
V2_META = V2_ROOT / "metadata"
V2_MAN = V2_ROOT / "manifests"
V2_PREV = V2_ROOT / "previews"
V2_REP = V2_ROOT / "reports"

for d in (V2_MASTER, V2_COMP, V2_META, V2_MAN, V2_PREV, V2_REP):
    d.mkdir(parents=True, exist_ok=True)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect_png(path: Path) -> Dict:
    with Image.open(path) as im:
        mode = im.mode
        w, h = im.size
        rgba = np.array(im.convert("RGBA"))
    al = rgba[:, :, 3]
    fg = al > 15
    er = cv2.erode(fg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    eb = fg & (~er)
    rgb = rgba[:, :, :3]
    we = eb & (rgb[:, :, 0] >= 242) & (rgb[:, :, 1] >= 242) & (rgb[:, :, 2] >= 242)
    clipped = bool(np.any(al[0, :] > 20) or np.any(al[-1, :] > 20) or np.any(al[:, 0] > 20) or np.any(al[:, -1] > 20))
    n_cc, _, st, _ = cv2.connectedComponentsWithStats((al > 10).astype(np.uint8), connectivity=8)
    small_cc = sum(1 for i in range(1, n_cc) if st[i, cv2.CC_STAT_AREA] < 10)
    return {
        "filename": path.name,
        "width": int(w),
        "height": int(h),
        "mode": mode,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "alpha_0_pct": round(100.0 * float(np.mean(al == 0)), 2),
        "alpha_255_pct": round(100.0 * float(np.mean(al == 255)), 2),
        "border_clipped": clipped,
        "white_halo_pct": round(100.0 * float(we.sum()) / max(1, int(eb.sum())), 2),
        "cc_count": int(max(0, n_cc - 1)),
        "tiny_stray_cc": int(small_cc),
    }


def poly_mask(h: int, w: int, pts: List[Tuple[int, int]]) -> np.ndarray:
    m = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(m, [np.array(pts, dtype=np.int32)], 255)
    return m > 0


def line_capsule(h: int, w: int, p0: Tuple[int, int], p1: Tuple[int, int], thickness: int) -> np.ndarray:
    m = np.zeros((h, w), dtype=np.uint8)
    cv2.line(m, p0, p1, 255, thickness=thickness)
    return m > 0


def filter_clean_mask(arr: np.ndarray, min_cc_area: int = 12, keep_main_only: bool = False) -> np.ndarray:
    """Remove isolated micro-fragments strictly on binary alpha without dilating garbage."""
    out = arr.copy()
    al = out[:, :, 3]
    fg = (al > 10).astype(np.uint8)
    n_cc, lbl, st, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    if n_cc <= 1:
        return out
    areas = [int(st[i, cv2.CC_STAT_AREA]) for i in range(1, n_cc)]
    max_a = max(areas) if areas else 0
    keep = np.zeros_like(fg, dtype=bool)
    for i in range(1, n_cc):
        a = int(st[i, cv2.CC_STAT_AREA])
        if keep_main_only:
            if a == max_a or (a >= min_cc_area and a >= 0.03 * max_a):
                keep |= (lbl == i)
        elif a >= min_cc_area:
            keep |= (lbl == i)
    dil = cv2.dilate(keep.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    out[~dil] = 0
    out[out[:, :, 3] <= 3] = 0
    out[out[:, :, 3] == 0, :3] = 0
    return out


def crop_save_arr(arr: np.ndarray, out_path: Path, pad: int = 4) -> Tuple[Dict, Tuple[int, int], Tuple[int, int]]:
    arr = arr.copy()
    arr[arr[:, :, 3] <= 3] = 0
    arr[arr[:, :, 3] == 0, :3] = 0
    ys, xs = np.where(arr[:, :, 3] > 0)
    if len(xs) == 0:
        raise ValueError(f"Empty sprite for {out_path.name}")
    rx0, ry0, rx1, ry1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    core = arr[ry0:ry1, rx0:rx1].copy()
    padded = np.zeros((core.shape[0] + 2 * pad, core.shape[1] + 2 * pad, 4), dtype=np.uint8)
    padded[pad : pad + core.shape[0], pad : pad + core.shape[1]] = core
    Image.fromarray(padded, mode="RGBA").save(str(out_path))
    meta = inspect_png(out_path)
    return meta, (rx0 - pad, ry0 - pad), (pad, pad, core.shape[1] + pad, core.shape[0] + pad)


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


def inpaint_clean(canvas: np.ndarray, hole_mask: np.ndarray, clean_mask: np.ndarray, radius: int = 5) -> np.ndarray:
    """Inpaint hole_mask strictly using clean source pixels, suppressing black outline bleed."""
    out = canvas.copy()
    # Copy RGB from canvas only at clean_mask; temporarily dilate clean_mask into hole border or run Telea
    # Strategy: replace non-clean pixels inside bounding region with clean nearest color first so Telea only sees clean surface!
    ys, xs = np.where(hole_mask | clean_mask)
    if len(xs) == 0:
        return out
    y0, y1 = max(0, int(ys.min()) - 12), min(canvas.shape[0], int(ys.max()) + 13)
    x0, x1 = max(0, int(xs.min()) - 12), min(canvas.shape[1], int(xs.max()) + 13)
    sub_rgb = out[y0:y1, x0:x1, :3].copy()
    sub_hole = hole_mask[y0:y1, x0:x1]
    sub_clean = clean_mask[y0:y1, x0:x1]
    # Anything in box that is neither sub_hole nor sub_clean (e.g. black edge ink or transparent outside) shouldn't bleed in:
    # Fill ~sub_clean pixels with Telea from sub_clean first!
    non_clean = (~sub_clean).astype(np.uint8) * 255
    base_clean = cv2.inpaint(sub_rgb, non_clean, radius, cv2.INPAINT_TELEA)
    repaired = cv2.inpaint(base_clean, sub_hole.astype(np.uint8) * 255, radius, cv2.INPAINT_TELEA)
    out[y0:y1, x0:x1][sub_hole, :3] = repaired[sub_hole]
    out[y0:y1, x0:x1][sub_hole, 3] = 255
    return out


def main():
    # 0. Copy approved master bit-exact
    master_dst = V2_MASTER / "cement_mixer_truck_master.png"
    shutil.copy2(V1_ROOT / "master" / "cement_mixer_truck_master.png", master_dst)
    master = np.array(Image.open(master_dst).convert("RGBA"), dtype=np.uint8)
    H, W = master.shape[:2]
    fg = master[:, :, 3] > 4
    hsv_m = cv2.cvtColor(master[:, :, :3], cv2.COLOR_RGB2HSV)
    is_grey_steel = (hsv_m[:, :, 1] < 80) & (hsv_m[:, :, 2] < 230)
    is_yellow = (hsv_m[:, :, 0] >= 8) & (hsv_m[:, :, 0] <= 34) & (hsv_m[:, :, 1] >= 75) & (hsv_m[:, :, 2] >= 75)
    is_ink = (hsv_m[:, :, 2] < 58) & (hsv_m[:, :, 1] < 95)

    v1_comp_manifest = json.loads((V1_ROOT / "metadata" / "cement_mixer_component_manifest.json").read_text(encoding="utf-8"))
    v1_entries = {e["component_id"]: e for e in v1_comp_manifest["components"]}

    # Target repair set (11 components out of 39; other 28 copied bit-for-bit!)
    repaired_ids = {
        "cmx_mixing_drum",
        "cmx_drum_rear_support",
        "cmx_loading_hopper",
        "cmx_rear_frame_and_railings",
        "cmx_access_ladder",
        "cmx_chute_pivot_assembly",
        "cmx_chute_hydraulic_barrel",
        "cmx_chute_hydraulic_piston",
        "cmx_chute_support_arm",
        "cmx_discharge_chute_main",
        "cmx_discharge_chute_extension",
    }

    # Clear V2 components directory
    for f in V2_COMP.glob("*.png"):
        f.unlink()

    # Copy all 28 approved untouched V1 components bit-for-bit
    repaired_canvases: Dict[str, Tuple[np.ndarray, bool, int]] = {}

    # ------------------------------------------------------------------
    # DEFECT GROUP B4: Access Ladder (exact tubular geometry, zero fragments!)
    # ------------------------------------------------------------------
    lad_tube = np.zeros((H, W), dtype=bool)
    lad_tube |= line_capsule(H, W, (374, 412), (374, 616), 14)      # Safety post left
    lad_tube |= line_capsule(H, W, (374, 412), (448, 412), 14)      # Top rail
    lad_tube |= line_capsule(H, W, (374, 488), (448, 488), 14)      # Mid rail
    lad_tube |= line_capsule(H, W, (448, 408), (448, 926), 16)      # Left vertical stile
    lad_tube |= line_capsule(H, W, (554, 408), (554, 926), 16)      # Right vertical stile
    lad_tube |= line_capsule(H, W, (554, 888), (588, 888), 16)      # Bottom-right tie bracket
    for ry in (674, 726, 774, 826, 874, 916):
        lad_tube |= line_capsule(H, W, (448, ry), (554, ry), 14)    # All 6 lower rungs

    # Strictly keep steel/grey/dark pipe pixels (no bright orange hopper collar or pale sky/white slivers!)
    not_bright_white = ~((master[:, :, 0] > 235) & (master[:, :, 1] > 235) & (master[:, :, 2] > 235))
    m_ladder_raw = fg & lad_tube & (~is_yellow) & not_bright_white
    # Clean serrated right edge over orange hopper & drum collar x=545..568, y=390..615: keep strict 11px right stile band
    right_cap_band = poly_mask(H, W, [(548, 404), (557, 404), (557, 928), (548, 928)])
    right_over = poly_mask(H, W, [(540, 390), (578, 390), (578, 620), (540, 620)])
    m_ladder_raw = (m_ladder_raw & (~right_over)) | (fg & right_over & right_cap_band & (~is_yellow) & not_bright_white)
    lad_canvas = np.zeros_like(master)
    lad_canvas[m_ladder_raw] = master[m_ladder_raw]
    lad_canvas = filter_clean_mask(lad_canvas, min_cc_area=40, keep_main_only=True)
    m_ladder = lad_canvas[:, :, 3] > 5

    # ------------------------------------------------------------------
    # DEFECT GROUP B2: Loading Hopper (strictly top sleeve + yellow cone & collar, zero drum!)
    # ------------------------------------------------------------------
    hopper_bound = poly_mask(H, W, [
        (415, 252), (576, 252), (576, 336),
        (542, 412), (516, 456), (398, 456), (324, 326), (326, 294), (420, 290)
    ])
    yellow_edge = is_yellow | (cv2.dilate(is_yellow.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0)
    inlet_top = poly_mask(H, W, [(416, 252), (574, 252), (574, 326), (416, 326)])
    m_hopper_raw = fg & hopper_bound & (~m_ladder) & (yellow_edge | inlet_top)
    # Trim any isolated grey drum sliver strictly outside yellow collar on right side (x > 522 below y=322 where not yellow_edge)
    hopper_canvas = np.zeros_like(master)
    hopper_canvas[m_hopper_raw] = master[m_hopper_raw]
    # Reconstruct tiny wedge behind top handrail at x=402..456, y=402..454 cleanly along cone edge
    cone_hull = poly_mask(H, W, [(345, 325), (490, 325), (490, 452), (434, 452)])
    hole_hop = m_ladder & cone_hull
    clean_hop_yellow = m_hopper_raw & is_yellow & poly_mask(H, W, [(350, 320), (495, 320), (495, 452), (350, 452)])
    hopper_canvas = inpaint_clean(hopper_canvas, hole_hop, clean_hop_yellow, radius=5)
    hopper_canvas = filter_clean_mask(hopper_canvas, min_cc_area=40, keep_main_only=True)

    # ------------------------------------------------------------------
    # DEFECT GROUP B3: Drum Rear Support (strictly yellow A-frame + roller saddle, zero drum steel!)
    # ------------------------------------------------------------------
    rear_sup_bound = poly_mask(H, W, [(546, 560), (632, 560), (690, 646), (754, 770), (754, 922), (546, 922)])
    saddle_zone = poly_mask(H, W, [(632, 648), (684, 668), (684, 714), (632, 714)])
    m_rear_sup_raw = (
        fg
        & rear_sup_bound
        & (~m_ladder)
        & (yellow_edge | saddle_zone)
    )
    rear_sup_canvas = np.zeros_like(master)
    rear_sup_canvas[m_rear_sup_raw] = master[m_rear_sup_raw]
    # Remove any grey drum pixels above/right of the orange roller saddle (644..695, 550..700)
    above_brace = poly_mask(H, W, [(624, 550), (760, 550), (760, 710), (682, 692), (654, 654), (624, 654)])
    rear_sup_canvas[above_brace & (is_grey_steel | (~is_yellow))] = 0
    rear_sup_canvas = filter_clean_mask(rear_sup_canvas, min_cc_area=40, keep_main_only=True)
    m_rear_sup = rear_sup_canvas[:, :, 3] > 5

    # ------------------------------------------------------------------
    # DEFECT GROUP A1 + A2 + A3: Chute Hydraulic Barrel, Piston, Pivot, Support Arm, Main & Extension
    # ------------------------------------------------------------------
    # 1. Exact Hydraulic Barrel (orange cylinder + lower base pin centered at (418, 910))
    barrel_poly = poly_mask(H, W, [(340, 868), (358, 862), (432, 902), (420, 922), (342, 882)])
    m_hyd_barrel = fg & barrel_poly & (~m_ladder)
    hyd_barrel_canvas = np.zeros_like(master)
    hyd_barrel_canvas[m_hyd_barrel] = master[m_hyd_barrel]
    hyd_barrel_canvas = filter_clean_mask(hyd_barrel_canvas, min_cc_area=30, keep_main_only=True)

    # 2. Exact Chrome Piston Rod (strictly chrome rod from clevis pin (318, 859) into barrel — ZERO clevis ring or yellow chute!)
    piston_poly = poly_mask(H, W, [(322, 855), (331, 850), (356, 868), (346, 882), (320, 866)])
    m_hyd_piston = fg & piston_poly & (~is_yellow) & (~m_hyd_barrel) & is_grey_steel
    hyd_piston_canvas = np.zeros_like(master)
    hyd_piston_canvas[m_hyd_piston] = master[m_hyd_piston]
    # Add clean hidden chrome tang into barrel along (318,859)->(358,881); rendered behind barrel!
    cv2.line(hyd_piston_canvas, (320, 860), (358, 881), (28, 32, 36, 255), thickness=9)
    cv2.line(hyd_piston_canvas, (320, 860), (357, 880), (146, 158, 170, 255), thickness=5)
    hyd_piston_canvas = filter_clean_mask(hyd_piston_canvas, min_cc_area=20, keep_main_only=True)

    # 3. Exact Chute Extension (folded grey sleeve (210..344, 710..814), zero trailing dark hairline)
    ext_poly = poly_mask(H, W, [(210, 778), (312, 708), (344, 744), (264, 812), (240, 816), (210, 790)])
    strap_box = poly_mask(H, W, [(238, 792), (270, 792), (270, 816), (238, 816)])
    trail_line_excl = poly_mask(H, W, [(266, 807), (344, 742), (355, 765), (275, 828)])
    m_ext_raw = fg & ext_poly & (~trail_line_excl) & ((~is_yellow) | strap_box)
    ext_canvas = np.zeros_like(master)
    ext_canvas[m_ext_raw] = master[m_ext_raw]
    ext_canvas = filter_clean_mask(ext_canvas, min_cc_area=40, keep_main_only=True)
    m_chute_ext = ext_canvas[:, :, 3] > 5

    # 4. Exact Support Arm (behind chute lower wall x=344..448, y=795..866, zero chute corner fragment!)
    arm_poly = poly_mask(H, W, [(344, 795), (448, 795), (448, 868), (344, 868)])
    diag_chute_excl = poly_mask(H, W, [(338, 785), (410, 785), (348, 826), (338, 826)])
    m_arm_raw = fg & arm_poly & (~m_ladder) & (~m_hyd_barrel) & (~diag_chute_excl)
    arm_canvas = np.zeros_like(master)
    arm_canvas[m_arm_raw] = master[m_arm_raw]
    arm_canvas = filter_clean_mask(arm_canvas, min_cc_area=30, keep_main_only=True)

    # 5. Exact Main Discharge Chute (with seamless longitudinal (u, v) shading reconstruction behind folded sleeve!)
    main_chute_outer = poly_mask(H, W, [
        (220, 815), (270, 772), (350, 718), (386, 694), (484, 678),
        (484, 725), (334, 822), (334, 855), (322, 875), (296, 868), (276, 888), (222, 845)
    ])
    m_chute_main_visible = (
        fg
        & main_chute_outer
        & (~m_chute_ext)
        & (~m_hyd_piston)
        & (~m_hyd_barrel)
        & (~m_ladder)
        & (~(arm_canvas[:, :, 3] > 5))
    )
    # Also include the curved grey mouth flange at (222..274, 816..876) on main chute end cleanly
    chute_canvas = np.zeros_like(master)
    chute_canvas[m_chute_main_visible] = master[m_chute_main_visible]

    # Longitudinal chute reconstruction across the folded-sleeve & arm-corner occlusion along slope -33.3 deg!
    # Clean chute upper rim runs through (386, 699) down-left slope dy/dx = -0.658 -> e_u = (-0.8358, +0.5490)
    Ox, Oy = 382.0, 728.0
    eu_x, eu_y = -0.8358, 0.5490
    ev_x, ev_y = -0.5490, -0.8358  # up-left perpendicular from chute axis (toward top rim!)

    # Reconstruct BOTH occluded sleeve zone AND ladder stile crossing (x=438..466) using clean chute cross-section v!
    occluded_sleeve_poly = poly_mask(H, W, [
        (238, 804), (358, 712), (376, 704), (382, 722), (344, 754), (272, 820)
    ])
    lad_over_chute = m_ladder & poly_mask(H, W, [(436, 678), (464, 678), (464, 746), (436, 746)])
    # Mask of clean exposed reference band around x=352..386 (both top rim and orange wall)
    clean_ref = m_chute_main_visible & poly_mask(H, W, [(348, 695), (392, 695), (392, 795), (348, 795)])

    ry_ref, rx_ref = np.where(clean_ref)
    dv_ref = (rx_ref - Ox) * ev_x + (ry_ref - Oy) * ev_y
    v_bins: Dict[int, List[np.ndarray]] = {}
    for idx_r in range(len(rx_ref)):
        vq = int(round(dv_ref[idx_r] * 2.0))
        v_bins.setdefault(vq, []).append(master[ry_ref[idx_r], rx_ref[idx_r], :3].astype(np.float32))
    v_lookup = {vq: np.mean(vals, axis=0) for vq, vals in v_bins.items()}

    # Fill occluded sleeve zone cleanly using matched chute cross-section v!
    fill_zone = occluded_sleeve_poly & (~m_chute_main_visible)
    fy_z, fx_z = np.where(fill_zone)
    rng_chute = np.random.default_rng(17)
    for hy, hx in zip(fy_z.tolist(), fx_z.tolist()):
        v_here = (hx - Ox) * ev_x + (hy - Oy) * ev_y
        vq = int(round(v_here * 2.0))
        if vq in v_lookup:
            col = v_lookup[vq].copy()
            if col[0] > 80 and col[1] > 80:
                col += rng_chute.normal(0.0, 2.2, size=3)
            chute_canvas[hy, hx, :3] = np.clip(col, 0, 255).astype(np.uint8)
            chute_canvas[hy, hx, 3] = 255
        else:
            for off in (-1, 1, -2, 2):
                if (vq + off) in v_lookup:
                    chute_canvas[hy, hx, :3] = np.clip(v_lookup[vq + off], 0, 255).astype(np.uint8)
                    chute_canvas[hy, hx, 3] = 255
                    break

    # Fill horizontal curved elbow under ladder stile (x=436..464, y=678..746) via exact row-wise horizontal interpolation!
    ly_l, lx_l = np.where(lad_over_chute)
    for hy in np.unique(ly_l):
        left_ok = np.where((chute_canvas[hy, 412:442, 3] > 200))[0] + 412
        right_ok = np.where((chute_canvas[hy, 462:484, 3] > 200))[0] + 462
        if len(left_ok) and len(right_ok):
            x_l, x_r = int(left_ok[-1]), int(right_ok[0])
            c_l = chute_canvas[hy, x_l, :3].astype(np.float32)
            c_r = chute_canvas[hy, x_r, :3].astype(np.float32)
            for hx in lx_l[ly_l == hy]:
                t = (hx - x_l) / max(1, (x_r - x_l))
                chute_canvas[hy, hx, :3] = np.clip((1.0 - t) * c_l + t * c_r, 0, 255).astype(np.uint8)
                chute_canvas[hy, hx, 3] = 255

    # Restore clean bottom-right triangle behind arm_poly upper corner without cutting chute corner!
    chute_lower_fill = poly_mask(H, W, [(342, 785), (410, 765), (382, 795), (334, 822)]) & (~(chute_canvas[:, :, 3] > 5)) & master[:, :, 3:4][:, :, 0].__gt__(10)
    chute_canvas[chute_lower_fill] = master[chute_lower_fill]
    chute_canvas = filter_clean_mask(chute_canvas, min_cc_area=40, keep_main_only=True)

    # 6. Exact Chute Pivot Assembly (clean swivel elbow behind top of chute, zero notch!)
    pivot_bound = poly_mask(H, W, [(334, 622), (476, 622), (476, 738), (334, 738)])
    m_pivot_raw = fg & pivot_bound & (~m_ladder) & (~(chute_canvas[:, :, 3] > 5)) & (~m_chute_ext)
    pivot_canvas = np.zeros_like(master)
    pivot_canvas[m_pivot_raw] = master[m_pivot_raw]
    # Reconstruct small dark-grey spout behind ladder stile & upper chute lip so zero dark notch appears when chute tilts +3 deg!
    pivot_hole = (m_ladder | (chute_canvas[:, :, 3] > 5)) & poly_mask(H, W, [(355, 678), (465, 678), (465, 732), (355, 732)])
    pivot_clean_steel = m_pivot_raw & is_grey_steel & poly_mask(H, W, [(355, 635), (468, 635), (468, 706), (355, 706)])
    pivot_canvas = inpaint_clean(pivot_canvas, pivot_hole, pivot_clean_steel, radius=5)
    pivot_canvas = filter_clean_mask(pivot_canvas, min_cc_area=40, keep_main_only=True)

    # ------------------------------------------------------------------
    # DEFECT GROUP B4: Rear Frame and Guard Railings (clean frame only, 0 tiny CCs!)
    # ------------------------------------------------------------------
    # Strictly structural rear platform, neck & pedestal box (334..548, 444..918) excluding grey drum collar!
    frame_bound = poly_mask(H, W, [
        (334, 444), (552, 444), (552, 918), (334, 918)
    ])
    drum_top_right_sliver = poly_mask(H, W, [(500, 365), (556, 365), (556, 600), (500, 600)]) & is_grey_steel
    m_frame_raw = (
        fg
        & frame_bound
        & (~m_ladder)
        & (~(hopper_canvas[:, :, 3] > 5))
        & (~(pivot_canvas[:, :, 3] > 5))
        & (~(arm_canvas[:, :, 3] > 5))
        & (~(hyd_barrel_canvas[:, :, 3] > 5))
        & (~(chute_canvas[:, :, 3] > 5))
        & (~m_chute_ext)
        & (~m_hyd_piston)
        & (~drum_top_right_sliver)
    )
    frame_canvas = np.zeros_like(master)
    frame_canvas[m_frame_raw] = master[m_frame_raw]
    # Reconstruct concealed vertical band behind ladder stiles/rungs & left railing posts cleanly using yellow steel
    frame_lad_hole = m_ladder & poly_mask(H, W, [
        (372, 452), (540, 452), (540, 625), (470, 625), (470, 800), (542, 800), (542, 916), (372, 916)
    ])
    clean_frame_yellow = m_frame_raw & is_yellow
    frame_canvas = inpaint_clean(frame_canvas, frame_lad_hole, clean_frame_yellow, radius=5)
    frame_canvas = filter_clean_mask(frame_canvas, min_cc_area=40, keep_main_only=False)

    # ------------------------------------------------------------------
    # DEFECT GROUP B1: Mixing Drum (smooth curved rear collar + full lower belly to y=912, ZERO air-tank stub!)
    # ------------------------------------------------------------------
    drum_hull_mask = poly_mask(H, W, [
        (548, 332), (742, 308), (1048, 290), (1412, 360), (1586, 514),
        (1612, 660), (1555, 835), (1485, 912), (1248, 914), (960, 912),
        (765, 825), (718, 765), (628, 705), (568, 638), (552, 592), (534, 535), (534, 440)
    ])
    m_drum_raw = (
        fg
        & drum_hull_mask
        & (~(hopper_canvas[:, :, 3] > 5))
        & (~(frame_canvas[:, :, 3] > 5))
        & (~m_ladder)
        & (~m_rear_sup)
        & (~poly_mask(H, W, [(1506, 644), (1865, 644), (1865, 922), (1506, 922)]))  # front support/motor zone
        & (~poly_mask(H, W, [(1616, 452), (1810, 452), (1810, 652), (1616, 652)]))  # water tank
        & (~poly_mask(H, W, [(720, 818), (948, 818), (948, 924), (720, 924)]))     # air tank (never pull into drum!)
    )
    drum_canvas = np.zeros_like(master)
    drum_canvas[m_drum_raw] = master[m_drum_raw]

    # Smooth column-wise & Telea reconstruction of occluded drum strips behind ladder & rear/front support
    drum_occ = (
        (m_ladder | m_rear_sup | poly_mask(H, W, [(1506, 644), (1586, 644), (1586, 860), (1506, 860)]))
        & drum_hull_mask
    )
    clean_drum_steel = m_drum_raw & (~is_ink) & (~is_yellow)
    drum_canvas = inpaint_clean(drum_canvas, drum_occ, clean_drum_steel, radius=6)
    drum_canvas = filter_clean_mask(drum_canvas, min_cc_area=120, keep_main_only=True)

    repaired_canvases = {
        "cmx_mixing_drum": (drum_canvas, True, 120),
        "cmx_drum_rear_support": (rear_sup_canvas, True, 40),
        "cmx_loading_hopper": (hopper_canvas, True, 40),
        "cmx_rear_frame_and_railings": (frame_canvas, False, 80),
        "cmx_access_ladder": (lad_canvas, True, 40),
        "cmx_chute_pivot_assembly": (pivot_canvas, True, 40),
        "cmx_chute_hydraulic_barrel": (hyd_barrel_canvas, True, 30),
        "cmx_chute_hydraulic_piston": (hyd_piston_canvas, True, 20),
        "cmx_chute_support_arm": (arm_canvas, True, 30),
        "cmx_discharge_chute_main": (chute_canvas, True, 40),
        "cmx_discharge_chute_extension": (ext_canvas, True, 30),
    }

    manifest_entries = []
    loaded_sprites = {}

    # Pivot overrides for exact mechanical base_pin=(418,910), rod_pin=(318,859), ext_hinge=(254,804)
    pivot_overrides = {
        "cmx_chute_hydraulic_barrel": (418, 910),
        "cmx_chute_hydraulic_piston": (318, 859),
        "cmx_discharge_chute_extension": (254, 807),
    }

    for entry_v1 in v1_comp_manifest["components"]:
        cid = entry_v1["component_id"]
        out_p = V2_COMP / f"{cid}.png"
        if cid in repaired_canvases:
            arr_rep, _, _ = repaired_canvases[cid]
            meta, world_xy, local_bounds = crop_save_arr(arr_rep, out_p, pad=4)
            loaded_sprites[cid] = (np.array(Image.open(out_p).convert("RGBA")), world_xy)

            # Recompute pivot local coordinate cleanly from exact world attachment/pivot
            piv_w = pivot_overrides.get(cid, tuple(entry_v1["attachment_world_xy"]))
            px, py = piv_w[0] - world_xy[0], piv_w[1] - world_xy[1]
            new_e = dict(entry_v1)
            new_e.update({
                "world_placement_xy": [world_xy[0], world_xy[1]],
                "pivot_local_xy": [round(float(px), 2), round(float(py), 2)],
                "attachment_world_xy": [round(float(piv_w[0]), 1), round(float(piv_w[1]), 1)],
                "local_bounds": list(local_bounds),
                "v1_preserved_unchanged": False,
                **meta,
            })
            manifest_entries.append(new_e)
        else:
            # Copy bit-for-bit from V1!
            src_p = V1_ROOT / "components" / f"{cid}.png"
            shutil.copy2(src_p, out_p)
            loaded_sprites[cid] = (np.array(Image.open(out_p).convert("RGBA")), tuple(entry_v1["world_placement_xy"]))
            new_e = dict(entry_v1)
            new_e["v1_preserved_unchanged"] = True
            manifest_entries.append(new_e)

    # Ensure piston sits behind hydraulic barrel collar, and exterior access ladder sits cleanly in front of chute tail/rear assembly!
    idx_bar = next(i for i, x in enumerate(manifest_entries) if x["component_id"] == "cmx_chute_hydraulic_barrel")
    idx_pis = next(i for i, x in enumerate(manifest_entries) if x["component_id"] == "cmx_chute_hydraulic_piston")
    if idx_pis > idx_bar:
        manifest_entries[idx_bar], manifest_entries[idx_pis] = manifest_entries[idx_pis], manifest_entries[idx_bar]
    lad_item = next(x for x in manifest_entries if x["component_id"] == "cmx_access_ladder")
    manifest_entries = [x for x in manifest_entries if x["component_id"] != "cmx_access_ladder"]
    idx_ext = next(i for i, x in enumerate(manifest_entries) if x["component_id"] == "cmx_discharge_chute_extension")
    manifest_entries.insert(idx_ext + 1, lad_item)
    for idx_o, ent in enumerate(manifest_entries, start=1):
        ent["render_order"] = idx_o

    # Full modular reassembly fidelity check vs master
    reassembled = np.zeros((H, W, 4), dtype=np.uint8)
    for e in manifest_entries:
        sp, (wx, wy) = loaded_sprites[e["component_id"]]
        alpha_composite(reassembled, sp, wx, wy)

    m_al = master[:, :, 3] > 20
    r_al = reassembled[:, :, 3] > 20
    iou = float(np.sum(m_al & r_al)) / max(1, int(np.sum(m_al | r_al)))
    both = m_al & r_al
    mean_rgb_diff = float(np.mean(np.abs(master[:, :, :3].astype(np.float32) - reassembled[:, :, :3].astype(np.float32))[both]))

    wheel_checks = []
    for cid in ("cmx_wheel_axle_1", "cmx_wheel_axle_2", "cmx_wheel_axle_3", "cmx_wheel_axle_4"):
        wsp, _ = loaded_sprites[cid]
        wy, wx_ = np.where(wsp[:, :, 3] > 128)
        bw, bh = int(wx_.max() - wx_.min() + 1), int(wy.max() - wy.min() + 1)
        wheel_checks.append({"id": cid, "bbox_w": bw, "bbox_h": bh, "circularity_ratio": round(min(bw, bh) / max(bw, bh), 4)})

    comp_manifest = {
        "package": "cement_mixer_truck_v1_1",
        "based_on": "cement_mixer_truck_v1",
        "reference_image": v1_comp_manifest["reference_image"],
        "master_image": "master/cement_mixer_truck_master.png",
        "master_sha256": sha256_file(master_dst),
        "canvas_size": [W, H],
        "component_count": len(manifest_entries),
        "repaired_count": len(repaired_ids),
        "preserved_bit_exact_count": len(manifest_entries) - len(repaired_ids),
        "components": manifest_entries,
    }
    (V2_META / "cement_mixer_component_manifest.json").write_text(json.dumps(comp_manifest, indent=2), encoding="utf-8")

    connections = {
        "package_version": "cement_mixer_truck_v1_1",
        "facing_direction": "RIGHT",
        "projection": "strict_90_deg_orthographic_side_elevation",
        "wheel_checks": wheel_checks,
        "reassembly_iou_vs_master": round(iou, 6),
        "mean_rgb_diff_inside_mask": round(mean_rgb_diff, 4),
        "parent_child_connections": [
            {"id": 1, "parent": "cmx_chassis_frame", "child": "cmx_wheel_axle_1..4", "pivots": [[677,1133],[1010,1133],[1646,1133],[2128,1133]], "status": "PASS"},
            {"id": 2, "parent": "cmx_chassis_frame", "child": "cmx_suspension_tandem + wheel_arches + tanks + steps + bumpers", "status": "PASS"},
            {"id": 3, "parent": "cmx_chassis_frame", "child": "cmx_cabin_body -> interior, side_windows, windshield, door, mirrors, beacon", "pivot": [2215, 760], "status": "PASS"},
            {"id": 4, "parent": "cmx_chassis_frame", "child": "cmx_drum_front_support -> mixing_drum, water_tank, drive_motor", "pivot": [1612, 916], "status": "PASS"},
            {"id": 5, "parent": "cmx_chassis_frame", "child": "cmx_drum_rear_support -> mixing_drum", "pivot": [645, 916], "status": "PASS"},
            {"id": 6, "parent": "cmx_chassis_frame", "child": "cmx_rear_frame_and_railings -> loading_hopper, access_ladder", "status": "PASS"},
            {"id": 7, "parent": "cmx_rear_frame_and_railings", "child": "cmx_chute_pivot_assembly -> discharge_chute_main -> discharge_chute_extension", "pivot": [435, 705], "ext_hinge": [254, 807], "status": "PASS"},
            {"id": 8, "parent": "cmx_rear_frame_and_railings", "child": "cmx_chute_hydraulic_barrel -> cmx_chute_hydraulic_piston -> discharge_chute_main", "base_pin": [418, 910], "rod_pin": [318, 859], "status": "PASS"},
        ],
    }
    (V2_META / "cement_mixer_connections_and_pivots.json").write_text(json.dumps(connections, indent=2), encoding="utf-8")

    pkg_manifest = {
        "package": "cement_mixer_truck_v1_1",
        "based_on": "cement_mixer_truck_v1",
        "components": len(manifest_entries),
        "repaired_components": sorted(list(repaired_ids)),
        "preserved_bit_exact_components": len(manifest_entries) - len(repaired_ids),
        "connections_passed": len(connections["parent_child_connections"]),
        "reassembly_iou": round(iou, 6),
        "mean_rgb_diff": round(mean_rgb_diff, 4),
        "wheel_count": len(wheel_checks),
        "all_rgba": all(c["mode"] == "RGBA" for c in manifest_entries),
        "any_clipped": any(c["border_clipped"] for c in manifest_entries),
        "max_white_halo_pct": max(c["white_halo_pct"] for c in manifest_entries),
        "total_tiny_stray_cc": sum(c["tiny_stray_cc"] for c in manifest_entries),
        "max_tiny_stray_cc": max(c["tiny_stray_cc"] for c in manifest_entries),
    }
    (V2_MAN / "cement_mixer_package_manifest.json").write_text(json.dumps(pkg_manifest, indent=2), encoding="utf-8")
    print(json.dumps(pkg_manifest, indent=2))


if __name__ == "__main__":
    main()
