import hashlib
import json
import math
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
SRC_DIR = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane")
REF_PATH = SRC_DIR / "full Mobile Crane for refernce.png"
V5_ROOT = ROOT / "output" / "prepared_sprites" / "mobile_crane_v5"
MASTER_PATH = V5_ROOT / "master" / "mobile_crane_v5_master_vehicle.png"
COMP_DIR = V5_ROOT / "components"
META_DIR = V5_ROOT / "metadata"
QA_TMP = ROOT / "scratch" / "v5_qa"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def clean_save_crop(
    rgba: np.ndarray,
    out_path: Path,
    pad: int = 5,
    keep_main_only: bool = True,
    min_cc_area: int = 25,
) -> Tuple[Dict, Tuple[int, int]]:
    arr = rgba.copy()
    al = arr[:, :, 3]
    if keep_main_only or min_cc_area > 0:
        fg = (al > 15).astype(np.uint8)
        n_cc, lbl, st, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
        if n_cc > 1:
            areas = [st[i, cv2.CC_STAT_AREA] for i in range(1, n_cc)]
            max_area = max(areas) if areas else 0
            keep_mask = np.zeros_like(fg, dtype=bool)
            for i in range(1, n_cc):
                a = st[i, cv2.CC_STAT_AREA]
                if keep_main_only:
                    if a == max_area or (a >= min_cc_area and a >= 0.08 * max_area):
                        keep_mask |= lbl == i
                else:
                    if a >= min_cc_area:
                        keep_mask |= lbl == i
            dil = cv2.dilate(keep_mask.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
            arr[~dil] = 0

    arr[arr[:, :, 3] <= 3] = 0
    arr[arr[:, :, 3] == 0, :3] = 0
    ys, xs = np.where(arr[:, :, 3] > 0)
    rx0, ry0, rx1, ry1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    core = arr[ry0:ry1, rx0:rx1].copy()
    padded = np.zeros((core.shape[0] + 2 * pad, core.shape[1] + 2 * pad, 4), dtype=np.uint8)
    padded[pad : pad + core.shape[0], pad : pad + core.shape[1]] = core
    Image.fromarray(padded, mode="RGBA").save(str(out_path))
    return inspect_png(out_path), (rx0 - pad, ry0 - pad)


def save_exact_canvas(rgba: np.ndarray, out_path: Path) -> Dict:
    arr = rgba.copy()
    arr[arr[:, :, 3] <= 3] = 0
    arr[arr[:, :, 3] == 0, :3] = 0
    Image.fromarray(arr, mode="RGBA").save(str(out_path))
    return inspect_png(out_path)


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
    border_clipped = bool(np.any(al[0, :] > 20) or np.any(al[-1, :] > 20) or np.any(al[:, 0] > 20) or np.any(al[:, -1] > 20))
    return {
        "filename": path.name,
        "width": w,
        "height": h,
        "mode": mode,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "has_alpha_0": bool(np.any(al == 0)),
        "has_alpha_255": bool(np.any(al == 255)),
        "border_clipped": border_clipped,
        "white_halo_pct": round(100.0 * float(we.sum()) / max(1, int(eb.sum())), 2),
    }


def rotate_about(arr: np.ndarray, angle_ccw: float, center_xy: Tuple[float, float]):
    h, w = arr.shape[:2]
    diag = int(math.ceil(math.hypot(w, h))) + 80
    pad = np.zeros((diag, diag, 4), dtype=np.uint8)
    ox, oy = (diag - w) // 2, (diag - h) // 2
    pad[oy : oy + h, ox : ox + w] = arr
    cx, cy = ox + center_xy[0], oy + center_xy[1]
    rot = np.array(
        Image.fromarray(pad, mode="RGBA").rotate(angle_ccw, resample=Image.Resampling.BICUBIC, center=(cx, cy)),
        dtype=np.uint8,
    )
    return rot, (cx, cy)


def make_clean_pulley(radius: float, groove_dark: int = 54, rim_hi: int = 172) -> np.ndarray:
    R = int(math.ceil(radius)) + 4
    S = 2 * R
    yy, xx = np.mgrid[0:S, 0:S]
    d = np.hypot(xx - R, yy - R)
    out = np.zeros((S, S, 4), dtype=np.uint8)
    rings = [
        (radius + 0.5, (20, 23, 27)),
        (radius - 2.0, (rim_hi, rim_hi + 6, rim_hi + 12)),
        (radius * 0.78, (98, 104, 112)),
        (radius * 0.61, (groove_dark, groove_dark + 4, groove_dark + 10)),
        (radius * 0.47, (148, 154, 162)),
        (radius * 0.35, (24, 27, 32)),
        (radius * 0.30, (124, 130, 138)),
    ]
    for r_lim, col in rings:
        mask = d <= r_lim
        out[mask, :3] = col
        out[mask, 3] = 255
    light = np.clip((R - yy) * 0.35 + (R - xx) * 0.25, -14, 14)
    in_metal = (d <= radius - 2.0) & (d >= radius * 0.36)
    for ch in range(3):
        out[in_metal, ch] = np.clip(out[in_metal, ch].astype(np.float32) + light[in_metal], 15, 225).astype(np.uint8)
    aa = np.clip((radius + 1.1 - d) / 1.4, 0.0, 1.0)
    out[:, :, 3] = (aa * 255.0).astype(np.uint8)
    out[d <= radius - 1.5, 3] = 255
    out[d > radius + 1.2] = 0
    out[out[:, :, 3] == 0, :3] = 0
    return out


def inpaint_masked(rgba: np.ndarray, repair_mask: np.ndarray, radius: int = 5) -> np.ndarray:
    out = rgba.copy()
    m_u8 = (repair_mask > 0).astype(np.uint8) * 255
    rgb_clean = cv2.inpaint(out[:, :, :3], m_u8, radius, cv2.INPAINT_TELEA)
    out[repair_mask > 0, :3] = rgb_clean[repair_mask > 0]
    out[repair_mask > 0, 3] = 255
    return out


def main() -> None:
    master = np.array(Image.open(MASTER_PATH).convert("RGBA"), dtype=np.uint8)
    H, W = master.shape[:2]
    hsv = cv2.cvtColor(master[:, :, :3], cv2.COLOR_RGB2HSV)
    yy_all, xx_all = np.mgrid[0:H, 0:W]
    sub_fg = master[:, :, 3] > 5

    manifest = json.loads((META_DIR / "v5_component_manifest.json").read_text(encoding="utf-8"))
    by_name = {e["filename"]: e for e in manifest["components"]}

    def update_entry(fname: str, info: Dict, world_xy: Tuple[float, float], pivot_local: Tuple[float, float], source: str, notes: str):
        old = by_name[fname]
        old.update(info)
        old["world_placement_xy"] = [round(float(world_xy[0]), 2), round(float(world_xy[1]), 2)]
        old["pivot_local_xy"] = [round(float(pivot_local[0]), 2), round(float(pivot_local[1]), 2)]
        old["source"] = source
        old["notes"] = notes

    # 1. FIX v5_upper_operator_cabin.png (remove stray boom corner at top-left y<736 outside roof beacon)
    ucab_arr = np.zeros_like(master)
    ucab_sub = master[698:1022, 962:1330].copy()
    ucab_arr[698:1022, 962:1330] = ucab_sub
    # Strip top-left triangle above cab roof (cab roof flat sits at y=735..738 from x=1048..1240; beacon sits x=1238..1280,y=700..738)
    ucab_arr[698:735, :1236] = 0
    ucab_arr[698:748, :1045] = 0
    # Strip dark luffing cylinder tip right of A-pillar
    for r_y in range(742, 840):
        row_hsv = cv2.cvtColor(ucab_arr[r_y : r_y + 1, :, :3], cv2.COLOR_RGB2HSV)[0]
        or_xs = np.where((row_hsv[:, 0] >= 10) & (row_hsv[:, 0] <= 26) & (row_hsv[:, 1] > 100) & (ucab_arr[r_y, :, 3] > 150))[0]
        if len(or_xs):
            ucab_arr[r_y, int(or_xs.max()) + 4 :] = 0
    # Keep beacon + main cab using min_cc_area=180
    ucab_info, ucab_xy = clean_save_crop(ucab_arr, COMP_DIR / "v5_upper_operator_cabin.png", pad=5, keep_main_only=False, min_cc_area=180)
    update_entry("v5_upper_operator_cabin.png", ucab_info, ucab_xy, (0, 0), "mobile_crane_v5_master_vehicle.png [962..1326, 700..1022]", "Upper operator cab (top-left boom sliver removed)")

    # 2. FIX v5_counterweight.png (strip top orange turret pipe slivers & orange deck edge above blocks)
    cw_arr = np.zeros_like(master)
    cw_mask = (yy_all >= 796) & (yy_all <= 986) & (xx_all >= 160) & (xx_all <= 435) & sub_fg
    cw_mask &= (yy_all >= 818) | ((xx_all >= 220) & (xx_all <= 274) & (yy_all >= 796))
    # Strip any orange turret pixels in top band (y < 835, HSV orange)
    cw_orange_top = (yy_all < 838) & (hsv[:, :, 0] >= 8) & (hsv[:, :, 0] <= 28) & (hsv[:, :, 1] > 55)
    cw_mask &= ~cw_orange_top
    cw_arr[cw_mask] = master[cw_mask]
    cw_info, cw_xy = clean_save_crop(cw_arr, COMP_DIR / "v5_counterweight.png", pad=5, keep_main_only=True)
    update_entry("v5_counterweight.png", cw_info, cw_xy, (0, 0), "mobile_crane_v5_master_vehicle.png [160..435, 796..986]", "3-tier dark-grey cast counterweight stack (zero orange trim)")

    # 3. FIX v5_rotating_superstructure.png (remove diagonal boom sliver above rear deck & loose cable tip at top)
    # Prepare handrail mask cleanly
    hr_region = master[714:868, 514:942].copy()
    hr_hsv = cv2.cvtColor(hr_region[:, :, :3], cv2.COLOR_RGB2HSV)
    hr_ry, hr_rx = np.mgrid[714:868, 514:942]
    hr_neutral = (hr_region[:, :, 3] > 100) & (hr_hsv[:, :, 1] < 55) & (hr_hsv[:, :, 2] < 145)
    sloped_x = 870.0 + (930.0 - 870.0) * (hr_ry - 725.0) / (855.0 - 725.0)
    rail_zone = (
        ((hr_ry >= 716) & (hr_ry <= 735) & (hr_rx >= 518) & (hr_rx <= 878))
        | ((hr_ry >= 770) & (hr_ry <= 783) & (hr_rx >= 518) & (hr_rx <= 896))
        | ((hr_rx >= 518) & (hr_rx <= 536) & (hr_ry >= 718) & (hr_ry <= 845))
        | ((hr_rx >= 697) & (hr_rx <= 712) & (hr_ry >= 718) & (hr_ry <= 838))
        | ((np.abs(hr_rx - sloped_x) <= 7.5) & (hr_ry >= 722) & (hr_ry <= 864))
    )
    hr_mask_local = cv2.dilate((hr_neutral & rail_zone).astype(np.uint8), np.ones((2, 2), np.uint8), iterations=1) > 0
    n_hr, l_hr, st_hr, _ = cv2.connectedComponentsWithStats(hr_mask_local.astype(np.uint8), connectivity=8)
    best_hr = 1 + int(np.argmax([st_hr[i, cv2.CC_STAT_AREA] for i in range(1, n_hr)]))
    hr_full_mask = np.zeros((H, W), dtype=bool)
    hr_full_mask[714:868, 514:942] = l_hr == best_hr

    cwt_mask = ((yy_all >= 984) & (yy_all <= 1030) & (xx_all >= 158) & (xx_all <= 496) & sub_fg) | (
        (yy_all >= 956) & (yy_all <= 1030) & (xx_all >= 435) & (xx_all <= 496) & sub_fg
    )
    sup_arr = np.zeros_like(master)
    sup_mask = (yy_all >= 652) & (yy_all <= 1034) & (xx_all >= 242) & (xx_all <= 964) & sub_fg
    sup_mask &= ~cw_mask & ~cwt_mask
    sup_mask[794:840, 526:690] = False
    sup_mask[839:851, 514:708] = False
    # Clean rear turret box: beacon at [268..304, 654..695], turret top edge horizontal at y=690 across x=[242..485], right vertical bevel down to deck at (485,690)->(530,848)
    sup_mask &= (yy_all >= 848) | ((yy_all >= 690) & (xx_all <= 525) & (xx_all <= 485.0 + 45.0 * (yy_all - 690.0) / 158.0)) | ((xx_all >= 266) & (xx_all <= 306) & (yy_all >= 652) & (yy_all <= 692))
    # Fill missing behind winch bay horizontal deck top edge slightly cleanly
    sup_arr[sup_mask] = master[sup_mask]
    sup_arr = inpaint_masked(sup_arr, hr_full_mask & (sup_arr[:, :, 3] > 20), radius=5)
    sup_info, sup_xy = clean_save_crop(sup_arr, COMP_DIR / "v5_rotating_superstructure.png", pad=5, keep_main_only=True)
    update_entry("v5_rotating_superstructure.png", sup_info, sup_xy, (250, 350), "mobile_crane_v5_master_vehicle.png [242..964, 652..1034]", "Main rotating superstructure & rear turret (boom triangle & cable stub removed)")

    # 4. FIX v5_winch_drum.png (pure grey ribbed cable drum + end flanges, ZERO orange boom background corners)
    winch_sub = master[794:840, 526:690].copy()
    wh_hsv = cv2.cvtColor(winch_sub[:, :, :3], cv2.COLOR_RGB2HSV)
    # Remove yellow/orange boom background bits peeking around top-left/top-right corners of winch drum!
    w_orange = (wh_hsv[:, :, 0] >= 8) & (wh_hsv[:, :, 0] <= 28) & (wh_hsv[:, :, 1] > 65)
    winch_sub[w_orange] = 0
    w_arr = np.zeros_like(master)
    w_arr[794:840, 526:690] = winch_sub
    w_info, w_xy = clean_save_crop(w_arr, COMP_DIR / "v5_winch_drum.png", pad=5, keep_main_only=True)
    update_entry("v5_winch_drum.png", w_info, w_xy, (82, 23), "mobile_crane_v5_master_vehicle.png [526..690, 794..840] (cable-free)", "Ribbed steel hoist winch drum (cable-free, orange background stripped)")

    # 5. FIX v5_lifting_hook.png (socket steel swivel shank cleanly up into hook block bottom y=693..702, zero yellow casing!)
    hk_arr = np.zeros_like(master)
    hk_sub = master[692:802, 2452:2516].copy()
    hk_hsv = cv2.cvtColor(hk_sub[:, :, :3], cv2.COLOR_RGB2HSV)
    # Strip yellow/orange hook block casing ONLY
    hk_orange = (hk_hsv[:, :, 0] >= 8) & (hk_hsv[:, :, 0] <= 28) & (hk_hsv[:, :, 1] > 45)
    hk_sub[hk_orange] = 0
    # Copy clean vertical swivel shaft slice from row y=704 (index 12) upward into rows 0..11 across neck cols x=[2476..2494] -> rel [24..42]
    # Wait: look at actual steel neck cols in hk_sub at row 12 (y=704)
    neck_a = hk_sub[12, :, 3] > 180
    for rr in range(0, 12):
        hk_sub[rr, neck_a] = hk_sub[12, neck_a]
    hk_sub[0:2, neck_a, :3] = (22, 24, 28)  # crisp top outline on swivel shaft end
    hk_sub[0:2, neck_a, 3] = 255
    hk_arr[692:802, 2452:2516] = hk_sub
    hk_info, hk_xy = clean_save_crop(hk_arr, COMP_DIR / "v5_lifting_hook.png", pad=5, keep_main_only=True)
    update_entry("v5_lifting_hook.png", hk_info, hk_xy, (30, 8), "mobile_crane_v5_master_vehicle.png [2452..2516, 692..802]", "Forged steel lifting hook with swivel shaft socketed into hook block")

    # 6. FIX v5_boom_top_pulley.png (64x64, r=28.5), v5_boom_bottom_pulley.png (72x72, r=32.5), AND remove baked grey sheaves from v5_boom_head.png!
    BOOM_PIVOT = (548.0, 741.9)
    BOOM_ANG = 17.2936
    boom_rot, piv_rot = rotate_about(master, -BOOM_ANG, BOOM_PIVOT)
    px, py = int(round(piv_rot[0])), int(round(piv_rot[1]))
    bx0, by0 = px - 250, py - 240
    bx1, by1 = px + 2100, py + 240
    b_strip = boom_rot[by0:by1, bx0:bx1].copy()
    bs_y, bs_x = np.mgrid[0 : b_strip.shape[0], 0 : b_strip.shape[1]]

    # 6a. Distinct top & bottom sheaves matching true radii & tones in zoom_boom_telescopic_head.png
    top_p_arr = make_clean_pulley(radius=28.5, groove_dark=68, rim_hi=178)
    bot_p_arr = make_clean_pulley(radius=32.5, groove_dark=50, rim_hi=166)
    tp_info = save_exact_canvas(top_p_arr, COMP_DIR / "v5_boom_top_pulley.png")
    bp_info = save_exact_canvas(bot_p_arr, COMP_DIR / "v5_boom_bottom_pulley.png")
    R_top = top_p_arr.shape[0] // 2
    R_bot = bot_p_arr.shape[0] // 2
    update_entry("v5_boom_top_pulley.png", tp_info, BOOM_PIVOT, (250.0 - (2201.0 - R_top), 240.0 - (195.0 - R_top)), "Boom head upper wire-rope sheave geometry (r=28.5 px)", "Upper head guide sheave pulley (64x64)")
    update_entry("v5_boom_bottom_pulley.png", bp_info, BOOM_PIVOT, (250.0 - (2197.0 - R_bot), 240.0 - (412.0 - R_bot)), "Boom head lower load sheave geometry (r=32.5 px)", "Lower head heavy-duty load sheave pulley (72x72)")

    # 6b. Clean v5_boom_head.png: KEEP ONLY orange head cheek assembly + pins, stripping neutral grey circular pulley discs so real sheaves show cleanly!
    head_sub = np.zeros_like(b_strip)
    head_mask = (bs_x >= 2166) & (bs_x <= 2270) & (bs_y >= 145) & (bs_y <= 450) & (b_strip[:, :, 3] > 20)
    h_hsv = cv2.cvtColor(b_strip[:, :, :3], cv2.COLOR_RGB2HSV)
    in_top_sheave_ring = (np.hypot(bs_x - 2201.0, bs_y - 195.0) <= 42.0) & (np.hypot(bs_x - 2201.0, bs_y - 195.0) >= 12.0) & (h_hsv[:, :, 1] < 60)
    in_bot_sheave_ring = (np.hypot(bs_x - 2197.0, bs_y - 412.0) <= 44.0) & (np.hypot(bs_x - 2197.0, bs_y - 412.0) >= 12.0) & (h_hsv[:, :, 1] < 60)
    head_mask &= ~(in_top_sheave_ring | in_bot_sheave_ring)
    head_sub[head_mask] = b_strip[head_mask]
    h_info, h_xy = clean_save_crop(head_sub, COMP_DIR / "v5_boom_head.png", pad=5, keep_main_only=True)
    update_entry("v5_boom_head.png", h_info, BOOM_PIVOT, (250.0 - h_xy[0], 240.0 - h_xy[1]), "mobile_crane_v5_master_vehicle.png derotated [2166..2270] (sheaves separated)", "Tapered twin-sheave orange boom head fork (pulleys separate)")

    # 6c. Trim thin horizontal wire stubs at top of v5_boom_section_2 and v5_boom_section_3
    # Keep brackets strictly, zero wire line extending horizontally left/right outside vertical post tips
    def clean_section_wire(fname: str, wire_y_max: int, keep_x_intervals: List[Tuple[int, int]]):
        arr = np.array(Image.open(COMP_DIR / fname).convert("RGBA"), dtype=np.uint8)
        # Inspect rows above orange top edge: horizontal wire stub sits in upper ~35 px; zero outside vertical posts if needed
        ys_w, xs_w = np.where(arr[:, :, 3] > 30)
        # In section_2 (256x233) and section_3 (214x222), bracket posts are near right collar!
        sh = arr.shape[0]
        hsv_s = cv2.cvtColor(arr[:, :, :3], cv2.COLOR_RGB2HSV)
        # Top wire is gray thin horizontal stripe around rows 12..32 with NO orange beneath within 12 px
        # Safe: mask any pixel in rows [0..wire_y_max] outside orange + vertical guide pins (vertical pins span down into collar y>40)
        for rx in range(arr.shape[1]):
            if any(a <= rx <= b for a, b in keep_x_intervals):
                continue
            # If top rows [0..wire_y_max] have thin horizontal line (height < 9 px surrounded by alpha=0 above/below before main tube)
            col_a = arr[: wire_y_max + 8, rx, 3] > 40
            if col_a.sum() <= 9:
                arr[:wire_y_max, rx] = 0
        info = save_exact_canvas(arr, COMP_DIR / fname)
        old_e = by_name[fname]
        update_entry(fname, info, tuple(old_e["world_placement_xy"]), tuple(old_e["pivot_local_xy"]), old_e["source"], old_e["notes"] + " (top wire stub trimmed)")

    # Re-add clean_section_wire right before 6d? Wait: keep clean_section_wire calls AND 6d!
    clean_section_wire("v5_boom_section_2.png", 36, [(190, 256)])
    clean_section_wire("v5_boom_section_3.png", 36, [(40, 214)])
    # 6d. Clean v5_boom_base.png: restore smudge-free orange boom heel cleanly using unobstructed chord column right next to handrail!
    # Re-slice cleanly from b_strip (rotated -17.2936 deg around BOOM_PIVOT) so repeated runs are 100% idempotent!
    bs_y2, bs_x2 = np.mgrid[0 : b_strip.shape[0], 0 : b_strip.shape[1]]
    valid_base = np.zeros(b_strip.shape[:2], dtype=bool)
    valid_base |= (bs_x2 >= 165) & (bs_x2 <= 720) & (bs_y2 >= 194) & (bs_y2 <= 345)
    valid_base |= (bs_x2 >= 720) & (bs_x2 <= 1135) & (bs_y2 >= 194) & (bs_y2 <= 368)
    valid_base |= (bs_x2 >= 1135) & (bs_x2 <= 1690) & (bs_y2 >= 194) & (bs_y2 <= 425)
    valid_base |= (bs_x2 >= 892) & (bs_x2 <= 926) & (bs_y2 >= 166) & (bs_y2 <= 205)
    valid_base |= (bs_x2 >= 1690) & (bs_x2 <= 1756) & (bs_y2 >= 145) & (bs_y2 <= 400)
    b_base_raw = np.zeros_like(b_strip)
    b_base_raw[valid_base] = b_strip[valid_base]
    b_base_raw[(bs_y2 < 194) & (bs_x2 < 1695) & ~((bs_x2 >= 895) & (bs_x2 <= 923))] = 0

    # Cut underside heel cleanly above winch drum (slope from y=292 at x=280 down to y=342 at x=520)
    max_y_heel = np.where(bs_x2 <= 280.0, 292.0, 292.0 + (342.0 - 292.0) * (bs_x2 - 280.0) / 240.0)
    b_base_raw[(bs_x2 < 520.0) & (bs_y2 > max_y_heel)] = 0
    b_base_raw[(bs_x2 < 250.0) & (np.hypot(bs_x2 - 250.0, bs_y2 - 250.0) > 64.0)] = 0

    # Save exact circular pivot eye patch r<=22 around (250, 240) & unobstructed outer edges,
    # then fill ONLY dark/brownish handrail & winch ghost pixels inside [x=210..700, y=197..340] from clean boom chord sample x=760!
    piv_eye_patch = b_base_raw.copy()
    piv_dist = np.hypot(bs_x2 - 250.0, bs_y2 - 240.0)
    # Also rotate clean handrail mask into b_strip
    hr_rgba_m = np.zeros_like(master)
    hr_rgba_m[hr_full_mask] = 255
    hr_rot_b, _ = rotate_about(hr_rgba_m, -BOOM_ANG, BOOM_PIVOT)
    hr_b_mask = cv2.dilate((hr_rot_b[by0:by1, bx0:bx1, 3] > 30).astype(np.uint8), np.ones((5, 5), np.uint8), iterations=1) > 0
    # Dark/non-orange pixels inside [x=275..700] intersecting dilated handrail mask (or neutral grey smudge below y=275 at x<480)
    bb_hsv = cv2.cvtColor(b_base_raw[:, :, :3], cv2.COLOR_RGB2HSV)
    not_bright_orange = ~((bb_hsv[:, :, 0] >= 12) & (bb_hsv[:, :, 0] <= 26) & (bb_hsv[:, :, 1] > 120) & (bb_hsv[:, :, 2] > 165))
    smudge_mask = (bs_x2 >= 210) & (bs_x2 <= 700) & (b_base_raw[:, :, 3] > 20) & (piv_dist > 22.0) & (hr_b_mask | ((bs_x2 < 460) & (bs_y2 >= 270) & not_bright_orange))
    # Replace smudge_mask pixels smoothly using clean boom profile at col x=760 (for matching y inside orange body!)
    # Check where black borders sit at left/right bottom diagonal and restore dark outline cleanly:
    for rx in range(210, 701):
        col_rep = np.where(smudge_mask[:, rx])[0]
        for ry in col_rep:
            # Find nearest clean top/bottom orange height ratio or direct row at x=740 if orange web, preserving bottom pipe/border
            if 204 <= ry <= 290:
                b_base_raw[ry, rx, :3] = b_base_raw[min(ry, 325), 740, :3]
                b_base_raw[ry, rx, 3] = 255
    # Re-apply crisp silver pivot eye at (250, 240) r<=21
    b_base_raw[piv_dist <= 21.0] = piv_eye_patch[piv_dist <= 21.0]
    # Trim clean [160:1756]
    bb_final_crop = b_base_raw[:, 160:1756].copy()
    bb_info, bb_shift = clean_save_crop(bb_final_crop, COMP_DIR / "v5_boom_base.png", pad=6, keep_main_only=True)
    new_bb_piv = (250.0 - 160.0 - bb_shift[0], 240.0 - bb_shift[1])
    update_entry("v5_boom_base.png", bb_info, BOOM_PIVOT, new_bb_piv, "mobile_crane_v5_master_vehicle.png derotated -17.29deg [160..1756]", "Main boom base section (clean smudge-free orange heel & pivot eye)")

    # 7. FIX v5_luffing_cylinder_barrel.png & v5_luffing_piston_rod.png (eliminate extrusion step seams!)
    LUFF_LUG = (1525.0, 618.0)
    LUFF_ANG = 32.8676
    luff_rot, lpiv = rotate_about(master, -LUFF_ANG, LUFF_LUG)
    lpx, lpy = int(round(lpiv[0])), int(round(lpiv[1]))
    l_strip = luff_rot[lpy - 110 : lpy + 110, lpx - 420 : lpx + 140].copy()

    # 7a. Smooth seamless cylinder barrel using clean 1-col metallic slice at x=210 blended smoothly into x=[175..302]
    cyl_vis = l_strip[78:156, 178:302].copy()
    cyl_col_src = l_strip[78:156, 210:211].copy()
    ext_len = 140
    cyl_full = np.zeros((78, ext_len + cyl_vis.shape[1], 4), dtype=np.uint8)
    cyl_full[:, :ext_len] = np.repeat(cyl_col_src, ext_len, axis=1)
    cyl_full[:, ext_len:] = cyl_vis
    # Smooth 20px cross-fade across ext_len boundary so zero vertical step line!
    for dx in range(20):
        t = dx / 20.0
        col_mix = ((1.0 - t) * cyl_col_src[:, 0, :3].astype(np.float32) + t * cyl_vis[:, dx, :3].astype(np.float32)).astype(np.uint8)
        cyl_full[:, ext_len + dx, :3] = col_mix
    # Clean rounded base cap at left (x < 24) with crisp 2px dark ink outline matching upper/lower barrel edges
    cy_m, cx_m = np.mgrid[0:78, 0 : cyl_full.shape[1]]
    dist_cap = np.hypot(cx_m - 26.0, cy_m - 42.0)
    in_barrel_band = (cy_m >= 12) & (cy_m <= 69)
    cyl_full[:10, : ext_len + 4] = 0
    cyl_full[(cx_m < 26) & (dist_cap > 29.0)] = 0
    cyl_full[(cx_m < 26) & (dist_cap >= 26.5) & (dist_cap <= 29.0), :3] = (20, 23, 27)
    cyl_full[(cx_m < 26) & (dist_cap >= 26.5) & (dist_cap <= 29.0), 3] = 255
    cyl_info, cyl_xy = clean_save_crop(cyl_full, COMP_DIR / "v5_luffing_cylinder_barrel.png", pad=5, keep_main_only=True)
    cyl_gland_piv = (cyl_full.shape[1] - 4.0 - cyl_xy[0], 33.0 - cyl_xy[1])
    update_entry("v5_luffing_cylinder_barrel.png", cyl_info, LUFF_LUG, cyl_gland_piv, "mobile_crane_v5_master_vehicle.png derotated -32.87deg cylinder", "Seamless luffing hydraulic cylinder barrel & gland collar")

    # 7b. Smooth seamless Chrome Piston Rod (zero vertical seam at x=120, zero orange corner tip at far right!)
    rod_vis = l_strip[92:130, 304:410].copy()
    rod_col_src = l_strip[92:130, 345:346].copy()
    rod_ext = 120
    rod_full = np.zeros((38, rod_ext + rod_vis.shape[1], 4), dtype=np.uint8)
    rod_full[:, :rod_ext] = np.repeat(rod_col_src, rod_ext, axis=1)
    rod_full[:, rod_ext:] = rod_vis
    for dx in range(18):
        t = dx / 18.0
        rod_full[:, rod_ext + dx, :3] = ((1.0 - t) * rod_col_src[:, 0, :3].astype(np.float32) + t * rod_vis[:, dx, :3].astype(np.float32)).astype(np.uint8)
    r_hsv = cv2.cvtColor(rod_full[:, :, :3], cv2.COLOR_RGB2HSV)
    rod_full[(r_hsv[:, :, 0] >= 8) & (r_hsv[:, :, 0] <= 28) & (r_hsv[:, :, 1] > 55)] = 0
    rod_info, rod_xy = clean_save_crop(rod_full, COMP_DIR / "v5_luffing_piston_rod.png", pad=5, keep_main_only=True)
    rod_piv = (234.0 - rod_xy[0], 18.0 - rod_xy[1])
    update_entry("v5_luffing_piston_rod.png", rod_info, LUFF_LUG, rod_piv, "mobile_crane_v5_master_vehicle.png derotated chrome rod", "Seamless chrome hydraulic piston rod")

    # 8. FIX v5_outrigger_housing.png (clear baked cylinder leg from inside vertical pocket recess!)
    oh_arr = np.zeros_like(master)
    oh_arr[1080:1262, 290:376] = master[1080:1262, 290:376]
    # Clear vertical jack cylinder interior [308..356, 1122..1262] to dark recessed steel pocket wall (38, 42, 48)
    oh_arr[1126:1254, 311:354, :3] = (38, 42, 48)
    oh_arr[1126:1254, 311:354, 3] = 255
    oh_info, oh_xy = clean_save_crop(oh_arr, COMP_DIR / "v5_outrigger_housing.png", pad=5, keep_main_only=True)
    update_entry("v5_outrigger_housing.png", oh_info, oh_xy, (0, 0), "mobile_crane_v5_master_vehicle.png [290..376, 1080..1262]", "Hollowed outrigger carrier pocket housing (leg removed)")

    # 9. FIX v5_carrier_chassis.png (GENUINE frame: strip baked fuel tank, ladder, outrigger jacks/feet, storage door, cab/hood)
    axle_centers = [(608.6, 1305.5), (872.9, 1305.5), (1349.7, 1305.5), (1614.0, 1305.5), (2045.7, 1306.5)]
    cab_mask = np.zeros((H, W), dtype=bool)
    cab_mask[895:1126, 2138:2495] = sub_fg[895:1126, 2138:2495]
    cowl_line = 2138.0 + (2230.0 - 2138.0) * (yy_all - 1126.0) / (1295.0 - 1126.0)
    cab_mask |= (yy_all >= 1126) & (yy_all < 1382) & (xx_all >= cowl_line) & (xx_all < 2495) & sub_fg
    hood_mask = (yy_all >= 904) & (yy_all <= 1068) & (xx_all >= 1648) & (xx_all <= 2140) & sub_fg
    exh_mask = (yy_all >= 882) & (yy_all <= 977) & (xx_all >= 1675) & (xx_all <= 1858) & sub_fg

    ch_arr = np.zeros_like(master)
    ch_mask = (yy_all >= 1064) & (yy_all <= 1372) & (xx_all >= 188) & (xx_all <= 2490) & sub_fg
    ch_mask &= ~cab_mask & ~hood_mask & ~exh_mask
    # Exclude outrigger rods/feet below chassis deck beam: rear [260..395, 1260..1372], front [1790..1915, 1292..1355]
    ch_mask[1260:1375, 260:398] = False
    ch_mask[1292:1375, 1785:1915] = False
    ch_arr[ch_mask] = master[ch_mask]

    # Clean dark recessed wheel-well arches behind 5 tyres
    for cx, cy in axle_centers:
        cxi, cyi = int(round(cx)), int(round(cy))
        arch = (np.hypot(xx_all - cxi, yy_all - cyi) <= 128.0) & (yy_all >= 1175) & (yy_all <= 1300)
        ch_arr[arch, :3] = (36, 40, 46)
        ch_arr[arch, 3] = 255
    # Replace bolted ladder, fuel tank, rear storage door, and rear/front outrigger pockets with clean chassis bay backing!
    ch_arr[1110:1322, 376:452, :3] = (52, 57, 64)   # smooth dark frame bay behind ladder
    ch_arr[1110:1322, 376:452, 3] = 255
    ch_arr[1214:1344, 1034:1188, :3] = (40, 44, 50)  # recessed frame bay behind fuel tank
    ch_arr[1214:1344, 1034:1188, 3] = 255
    ch_arr[1126:1254, 311:354, :3] = (38, 42, 48)    # hollow rear outrigger bay
    ch_arr[1126:1254, 311:354, 3] = 255
    ch_arr[1156:1292, 1806:1870, :3] = (38, 42, 48)  # hollow front outrigger bay
    ch_arr[1156:1292, 1806:1870, 3] = 255
    ch_info, ch_xy = clean_save_crop(ch_arr, COMP_DIR / "v5_carrier_chassis.png", pad=5, keep_main_only=False, min_cc_area=120)
    update_entry("v5_carrier_chassis.png", ch_info, ch_xy, (0, 0), "mobile_crane_v5_master_vehicle.png [188..2490, 1064..1372]", "Clean carrier chassis frame with hollow wheel arches, tank/ladder bays & outrigger pockets")

    # Save updated manifest
    (META_DIR / "v5_component_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("Fixed all 10 component defects and updated v5_component_manifest.json cleanly.")


if __name__ == "__main__":
    main()
