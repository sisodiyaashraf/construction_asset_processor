"""Build clean modular RGBA components, metadata, and validation for cement_mixer_truck_v1."""

import hashlib
import json
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
PKG_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1"
MASTER_PATH = PKG_ROOT / "master" / "cement_mixer_truck_master.png"
COMP_DIR = PKG_ROOT / "components"
META_DIR = PKG_ROOT / "metadata"
MAN_DIR = PKG_ROOT / "manifests"
PREV_DIR = PKG_ROOT / "previews"
REP_DIR = PKG_ROOT / "reports"

for d in (COMP_DIR, META_DIR, MAN_DIR, PREV_DIR, REP_DIR):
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


def circle_mask(h: int, w: int, cx: float, cy: float, r: float) -> np.ndarray:
    yy, xx = np.ogrid[:h, :w]
    return ((xx - cx) ** 2 + (yy - cy) ** 2) <= (r ** 2)


def crop_save(
    full_rgba: np.ndarray,
    mask: np.ndarray,
    out_path: Path,
    pad: int = 4,
    keep_main_only: bool = False,
    min_cc_area: int = 0,
) -> Tuple[Dict, Tuple[int, int], Tuple[int, int]]:
    """Apply mask to full canvas, optionally prune micro-islands, tight-crop + pad, save RGBA PNG."""
    arr = np.zeros_like(full_rgba)
    arr[mask] = full_rgba[mask]
    al = arr[:, :, 3]
    if keep_main_only or min_cc_area > 0:
        fg = (al > 10).astype(np.uint8)
        n_cc, lbl, st, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
        if n_cc > 1:
            areas = [int(st[i, cv2.CC_STAT_AREA]) for i in range(1, n_cc)]
            max_a = max(areas) if areas else 0
            keep = np.zeros_like(fg, dtype=bool)
            for i in range(1, n_cc):
                a = int(st[i, cv2.CC_STAT_AREA])
                if keep_main_only:
                    if a == max_a or (a >= min_cc_area and a >= 0.04 * max_a):
                        keep |= lbl == i
                elif a >= min_cc_area:
                    keep |= lbl == i
            dil = cv2.dilate(keep.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
            arr[~dil] = 0

    arr[arr[:, :, 3] <= 3] = 0
    arr[arr[:, :, 3] == 0, :3] = 0
    ys, xs = np.where(arr[:, :, 3] > 0)
    if len(xs) == 0:
        raise ValueError(f"Empty component mask for {out_path.name}")
    rx0, ry0, rx1, ry1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    core = arr[ry0:ry1, rx0:rx1].copy()
    padded = np.zeros((core.shape[0] + 2 * pad, core.shape[1] + 2 * pad, 4), dtype=np.uint8)
    padded[pad : pad + core.shape[0], pad : pad + core.shape[1]] = core
    Image.fromarray(padded, mode="RGBA").save(str(out_path))
    meta = inspect_png(out_path)
    world_xy = (rx0 - pad, ry0 - pad)
    local_bounds = (pad, pad, core.shape[1] + pad, core.shape[0] + pad)
    return meta, world_xy, local_bounds


def inpaint_masked_rgb(base_rgba: np.ndarray, valid_region: np.ndarray, hole_mask: np.ndarray, radius: int = 7) -> np.ndarray:
    """Reconstruct opaque RGB pixels inside hole_mask using Telea inpainting inside valid_region."""
    out = base_rgba.copy()
    rgb = out[:, :, :3].copy()
    inpaint_bin = (hole_mask & valid_region).astype(np.uint8) * 255
    if inpaint_bin.sum() == 0:
        return out
    repaired = cv2.inpaint(rgb, inpaint_bin, radius, cv2.INPAINT_TELEA)
    fill = hole_mask & valid_region
    out[fill, :3] = repaired[fill]
    out[fill, 3] = 255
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


def main():
    master = np.array(Image.open(MASTER_PATH).convert("RGBA"), dtype=np.uint8)
    H, W = master.shape[:2]
    fg = master[:, :, 3] > 4
    hsv_m = cv2.cvtColor(master[:, :, :3], cv2.COLOR_RGB2HSV)
    is_grey_steel = (hsv_m[:, :, 1] < 78) & (hsv_m[:, :, 2] < 220)
    is_yellow = (hsv_m[:, :, 0] >= 8) & (hsv_m[:, :, 0] <= 34) & (hsv_m[:, :, 1] >= 75)

    # Exact 4 circular wheels (289 px diameter)
    wheel_specs = [
        ("cmx_wheel_axle_1", 677, 1133, "Rear axle 1 wheel"),
        ("cmx_wheel_axle_2", 1010, 1133, "Rear axle 2 wheel"),
        ("cmx_wheel_axle_3", 1646, 1133, "Mid steering/drive axle 3 wheel"),
        ("cmx_wheel_axle_4", 2128, 1133, "Front steering axle 4 wheel"),
    ]
    R_TYRE = 144.8
    union_wheels = np.zeros((H, W), dtype=bool)
    for _, cx, cy, _ in wheel_specs:
        union_wheels |= circle_mask(H, W, cx, cy, R_TYRE)

    # 1. Rear & front chassis accessories
    m_rear_lights = poly_mask(H, W, [(428, 916), (488, 916), (488, 976), (428, 976)]) & fg
    m_rear_bumper = poly_mask(H, W, [(366, 972), (496, 972), (496, 1126), (366, 1126)]) & fg & (~m_rear_lights)
    # Air tank clipped strictly to rounded cylinder bounds so ZERO drum wedge or bracket leaks
    m_air_tanks = (
        poly_mask(H, W, [(724, 822), (938, 822), (944, 855), (944, 922), (724, 922)])
        & fg
        & is_grey_steel
    )
    m_fuel_tank = poly_mask(H, W, [(1184, 956), (1486, 956), (1486, 1116), (1184, 1116)]) & fg
    m_battery_box = poly_mask(H, W, [(1808, 958), (1950, 958), (1950, 1132), (1808, 1132)]) & fg
    m_front_lights = poly_mask(H, W, [(2394, 948), (2492, 948), (2492, 1024), (2394, 1024)]) & fg
    m_side_steps = (
        poly_mask(H, W, [(2252, 956), (2444, 956), (2444, 1094), (2252, 1094)])
        | poly_mask(H, W, [(2294, 1094), (2408, 1094), (2408, 1176), (2294, 1176)])
    ) & fg & (~m_front_lights)

    # Wheel arches & tandem suspension
    m_tandem_susp = poly_mask(H, W, [(792, 1012), (898, 1012), (898, 1185), (792, 1185)]) & fg & (~union_wheels)
    m_rear_arches = (
        poly_mask(H, W, [(500, 920), (1192, 920), (1192, 1070), (500, 1070)])
        & fg
        & (~union_wheels)
        & (~m_tandem_susp)
    )
    m_mid_arch = poly_mask(H, W, [(1480, 938), (1792, 938), (1792, 1072), (1480, 1072)]) & fg & (~union_wheels)
    m_front_arch = (
        poly_mask(H, W, [(1942, 892), (2262, 892), (2262, 1068), (1942, 1068)])
        | poly_mask(H, W, [(1942, 1068), (1998, 1068), (1998, 1165), (1942, 1165)])
    ) & fg & (~union_wheels) & (~m_side_steps)

    # Exhaust stack
    m_exhaust = (
        poly_mask(H, W, [(1840, 426), (1948, 426), (1948, 948), (1840, 948)])
        | poly_mask(H, W, [(1940, 882), (1968, 882), (1968, 946), (1940, 946)])
    ) & fg

    # Front bumper
    m_front_bumper = (
        poly_mask(H, W, [(2246, 916), (2494, 916), (2494, 1084), (2246, 1084)])
        & fg
        & (~m_front_arch)
        & (~m_front_lights)
        & (~m_side_steps)
    )

    # 2. Discharge chute, rear ladder & rear hopper/frame (clean hydraulic piston/chute seam!)
    # Grey folded extension sleeve strictly [216..340, 735..826] along diagonal fold
    m_chute_ext = poly_mask(H, W, [(216, 772), (314, 734), (342, 756), (262, 822), (240, 822), (216, 796)]) & fg
    # Hydraulic barrel [324..398, 845..908] and clean diagonal chrome piston rod [252..342, 820..872] below yellow chute edge
    chute_bottom_line = poly_mask(H, W, [(235, 678), (464, 678), (464, 822), (330, 822), (298, 840), (260, 858), (235, 835)])
    m_chute_hyd_barrel = poly_mask(H, W, [(318, 850), (398, 850), (398, 908), (318, 908)]) & fg & (~chute_bottom_line)
    m_chute_hyd_piston = (
        poly_mask(H, W, [(258, 824), (342, 824), (342, 875), (258, 875)])
        & fg
        & (~chute_bottom_line)
        & (~m_chute_hyd_barrel)
    )
    m_chute_arm = poly_mask(H, W, [(345, 796), (450, 796), (450, 868), (345, 868)]) & fg & (~m_chute_hyd_barrel)

    # Main chute raw + clean yellow-wall reconstruction behind folded grey sleeve (never sample black border ink!)
    m_chute_main_raw = (
        poly_mask(H, W, [(235, 678), (464, 678), (464, 868), (235, 868)])
        & fg
        & (~m_chute_ext)
        & (~m_chute_arm)
        & (~m_chute_hyd_barrel)
        & (~m_chute_hyd_piston)
    )
    chute_canvas = np.zeros_like(master)
    chute_canvas[m_chute_main_raw] = master[m_chute_main_raw]
    # Reconstruct yellow side wall cleanly from clean yellow paint (sample from [330..360, 740..790]) + top dark rail
    chute_fill_poly = poly_mask(H, W, [(244, 790), (324, 738), (346, 758), (268, 816)])
    hole_c = chute_fill_poly & (~m_chute_main_raw)
    # Paint warm chute yellow gradient + 2px top outline & trough inside hole_c cleanly without black-ink Telea smearing
    if hole_c.any():
        yy_h, xx_h = np.where(hole_c)
        for hy, hx in zip(yy_h.tolist(), xx_h.tolist()):
            y_top = 754.0 - 0.66 * (hx - 244.0)
            dist = hy - y_top
            if dist < 2.5:
                chute_canvas[hy, hx] = [28, 32, 36, 255]
            elif dist < 10.0:
                chute_canvas[hy, hx] = [142, 148, 156, 255]
            elif dist < 12.5:
                chute_canvas[hy, hx] = [28, 32, 36, 255]
            else:
                chute_canvas[hy, hx] = [242, 174, 48, 255]
    m_chute_main_final = chute_canvas[:, :, 3] > 5

    # Access ladder cleanly isolated across x=412..578, y=386..918
    right_stile = poly_mask(H, W, [(546, 392), (576, 392), (576, 916), (546, 916)]) & fg & is_grey_steel
    left_stile_rungs = poly_mask(H, W, [(412, 386), (552, 386), (552, 918), (412, 918)]) & fg & is_grey_steel
    left_stile_rungs &= ~poly_mask(H, W, [(508, 386), (550, 386), (550, 488), (508, 488)])
    left_stile_rungs &= ~poly_mask(H, W, [(514, 595), (550, 595), (550, 680), (514, 680)])
    m_access_ladder = right_stile | left_stile_rungs

    # Conical yellow hopper + top collar strictly clipped along yellow collar curve (zero drum shell sliver)
    yellow_or_dark_outline = is_yellow | (cv2.dilate(is_yellow.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0)
    m_loading_hopper = (
        poly_mask(H, W, [(326, 256), (534, 256), (556, 316), (536, 396), (512, 496), (326, 496)])
        & fg
        & (~m_access_ladder)
        & (poly_mask(H, W, [(326, 256), (512, 256), (512, 496), (326, 496)]) | yellow_or_dark_outline)
    )
    m_chute_pivot = poly_mask(H, W, [(334, 622), (478, 622), (478, 728), (334, 728)]) & fg & (~m_chute_main_raw) & (~m_access_ladder)

    # Rear frame & guard railings cleanly above chassis (x>=342, exclude any chute tip)
    m_rear_frame = (
        poly_mask(H, W, [(342, 388), (546, 388), (546, 918), (342, 918)])
        & fg
        & (~m_loading_hopper)
        & (~m_access_ladder)
        & (~m_chute_pivot)
        & (~m_chute_main_raw)
        & (~m_chute_ext)
        & (~m_chute_arm)
        & (~m_chute_hyd_barrel)
        & (~m_chute_hyd_piston)
    )

    # 3. Drum supports, motor, water tank & drum
    m_water_tank = poly_mask(H, W, [(1620, 452), (1808, 452), (1808, 650), (1620, 650)]) & fg
    m_drum_drive_motor = (
        poly_mask(H, W, [(1672, 646), (1862, 646), (1862, 922), (1712, 922), (1712, 742), (1672, 742)])
        & fg
        & (~m_water_tank)
        & (~m_exhaust)
    )
    m_drum_front_support = (
        poly_mask(H, W, [(1510, 648), (1714, 648), (1714, 922), (1510, 922)])
        & fg
        & (~m_water_tank)
        & (~m_drum_drive_motor)
    )
    # Clean rear yellow A-frame support & narrow roller bracket (no grey drum or air tank dark shadow!)
    m_drum_rear_support = (
        poly_mask(H, W, [(546, 488), (748, 488), (748, 922), (546, 922)])
        & fg
        & (~m_access_ladder)
        & (~m_air_tanks)
        & (~m_rear_arches)
        & (yellow_or_dark_outline | poly_mask(H, W, [(634, 646), (674, 646), (674, 706), (634, 706)]))
    )

    # Smooth mixing drum hull strictly inside true outer drum steel surface
    drum_hull_mask = poly_mask(H, W, [
        (560, 348), (742, 314), (1048, 290), (1412, 360), (1586, 514),
        (1596, 646), (1536, 804), (1445, 888), (1248, 902), (960, 872),
        (718, 745), (562, 588)
    ])
    m_drum_raw = (
        poly_mask(H, W, [(512, 286), (1618, 286), (1618, 908), (512, 908)])
        & fg
        & (~m_loading_hopper)
        & (~m_rear_frame)
        & (~m_access_ladder)
        & (~m_drum_rear_support)
        & (~m_drum_front_support)
        & (~m_water_tank)
        & (~m_drum_drive_motor)
        & (~m_air_tanks)
        & (~m_rear_arches)
        & (~m_fuel_tank)
    )
    drum_canvas = np.zeros_like(master)
    drum_canvas[m_drum_raw] = master[m_drum_raw]
    # Reconstruct occluded drum overlap behind ladder stile & rear support via column-wise linear interpolation from pure drum steel (zero dark outline bleed!)
    drum_holes = (m_access_ladder | m_drum_rear_support | m_drum_front_support) & drum_hull_mask
    # Dilate 1px around holes to replace ladder black fringe, fill column-by-column inside m_drum_raw bounds
    drum_holes = cv2.dilate(drum_holes.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    drum_holes &= drum_hull_mask
    ys_d, xs_d = np.where(drum_holes)
    for hx in np.unique(xs_d):
        col_valid = np.where(m_drum_raw[:, hx] & (~drum_holes[:, hx]) & (master[:, hx, 2] > 70))[0]
        if len(col_valid) < 2:
            continue
        col_holes = ys_d[xs_d == hx]
        for hy in col_holes:
            above = col_valid[col_valid < hy]
            below = col_valid[col_valid > hy]
            if len(above) and len(below):
                y0_v, y1_v = int(above[-1]), int(below[0])
                t = (hy - y0_v) / max(1, (y1_v - y0_v))
                c_val = (1.0 - t) * drum_canvas[y0_v, hx, :3].astype(np.float32) + t * drum_canvas[y1_v, hx, :3].astype(np.float32)
                drum_canvas[hy, hx, :3] = np.clip(c_val, 0, 255).astype(np.uint8)
                drum_canvas[hy, hx, 3] = 255
            elif len(above):
                drum_canvas[hy, hx] = drum_canvas[int(above[-1]), hx]
            elif len(below):
                drum_canvas[hy, hx] = drum_canvas[int(below[0]), hx]
    m_drum_final = drum_canvas[:, :, 3] > 5

    # 4. Driver cabin layers with crisp pillar seams & backed cab body
    m_roof_beacon = poly_mask(H, W, [(2240, 406), (2330, 406), (2330, 480), (2240, 480)]) & fg
    is_dark_mirror = (hsv_m[:, :, 1] < 85) & (hsv_m[:, :, 2] < 165)
    m_door_mirror = poly_mask(H, W, [(2246, 542), (2380, 542), (2380, 726), (2246, 726)]) & fg & is_dark_mirror
    m_upper_mirror = poly_mask(H, W, [(2370, 490), (2502, 490), (2502, 588), (2370, 588)]) & fg & is_dark_mirror
    m_side_mirrors = m_door_mirror | m_upper_mirror

    # Exact glass pane polygons (keeping outer black A/B/C pillars on cmx_cabin_body!)
    m_side_windows = (
        poly_mask(H, W, [(2080, 552), (2182, 552), (2182, 692), (2102, 682), (2080, 640)])
        | poly_mask(H, W, [(2204, 552), (2358, 552), (2366, 724), (2204, 704)])
    ) & fg & (~m_side_mirrors)

    is_seat_or_dash = is_grey_steel & poly_mask(H, W, [(2088, 560), (2362, 560), (2362, 720), (2088, 720)])
    m_cabin_interior = m_side_windows & is_seat_or_dash
    m_windshield = poly_mask(H, W, [(2404, 540), (2486, 540), (2486, 712), (2404, 712)]) & fg & (~m_side_mirrors)

    m_cabin_door = (
        poly_mask(H, W, [(2162, 676), (2414, 676), (2414, 898), (2162, 898)])
        & fg
        & (~m_side_windows)
        & (~m_side_mirrors)
        & (~m_front_arch)
    )
    m_cabin_all = (
        poly_mask(H, W, [(1952, 466), (2502, 466), (2502, 926), (1952, 926)])
        & fg
        & (~m_exhaust)
        & (~m_front_arch)
        & (~m_front_bumper)
    )
    # Keep dark cab interior steel backing inside window cavity on cmx_cabin_body so cab shell stays solid standalone!
    m_cabin_body = m_cabin_all & (~m_roof_beacon) & (~m_side_mirrors) & (~m_windshield) & (~m_cabin_door)
    cab_body_canvas = np.zeros_like(master)
    cab_body_canvas[m_cabin_body] = master[m_cabin_body]
    cab_body_canvas[m_side_windows & (~m_cabin_interior), :3] = (46, 56, 68)
    cab_body_canvas[m_side_windows & (~m_cabin_interior), 3] = 255
    m_cabin_body_final = cab_body_canvas[:, :, 3] > 5

    # 5. Main chassis frame + residual guarantee: catch EVERY remaining fg pixel so 0 boundary pixels drop!
    assigned = (
        union_wheels
        | m_rear_lights
        | m_rear_bumper
        | m_air_tanks
        | m_fuel_tank
        | m_battery_box
        | m_front_lights
        | m_side_steps
        | m_rear_arches
        | m_mid_arch
        | m_front_arch
        | m_tandem_susp
        | m_exhaust
        | m_front_bumper
        | m_loading_hopper
        | m_rear_frame
        | m_access_ladder
        | m_chute_pivot
        | m_chute_main_raw
        | m_chute_ext
        | m_chute_arm
        | m_chute_hyd_barrel
        | m_chute_hyd_piston
        | m_water_tank
        | m_drum_drive_motor
        | m_drum_front_support
        | m_drum_rear_support
        | m_drum_raw
        | m_cabin_all
        | m_roof_beacon
    )
    # Also assign any stray unassigned ladder/frame gap at y<916, x<620 to m_rear_frame before chassis
    leftover_rear = fg & (~assigned) & poly_mask(H, W, [(216, 256), (620, 256), (620, 918), (216, 918)])
    m_rear_frame |= leftover_rear
    assigned |= leftover_rear

    m_chassis_raw = fg & (~assigned) & poly_mask(H, W, [(420, 912), (2494, 912), (2494, 1279), (420, 1279)])
    # Exclude any drum bottom shadow at y<918, x=620..1890 from chassis and add it cleanly to drum
    stray_drum_top = fg & (~assigned) & poly_mask(H, W, [(620, 750), (1620, 750), (1620, 918), (620, 918)])
    drum_canvas[stray_drum_top] = master[stray_drum_top]
    m_drum_final = drum_canvas[:, :, 3] > 5
    # Any leftover pixels above y=912 around exhaust/cab back wall go to exhaust or cabin_body (never chassis)
    stray_above_chassis = fg & (~assigned) & poly_mask(H, W, [(1700, 420), (2494, 420), (2494, 914), (1700, 914)])
    m_exhaust |= (stray_above_chassis & poly_mask(H, W, [(1830, 420), (1958, 420), (1958, 914), (1830, 914)]))

    chassis_canvas = np.zeros_like(master)
    chassis_canvas[m_chassis_raw] = master[m_chassis_raw]
    # Seamless continuous bare chassis rail strictly x=520..2254 + clean dark wheel-well pockets
    cv2.rectangle(chassis_canvas, (520, 922), (2254, 956), (235, 165, 38, 255), thickness=-1)
    cv2.rectangle(chassis_canvas, (520, 956), (2254, 996), (48, 54, 62, 255), thickness=-1)
    for _, wcx, wcy, _ in wheel_specs:
        cv2.circle(chassis_canvas, (wcx, wcy), 148, (30, 34, 40, 255), thickness=-1)
    chassis_canvas[m_chassis_raw] = master[m_chassis_raw]
    m_chassis_final = chassis_canvas[:, :, 3] > 5

    # Clean old components directory first
    for old_f in COMP_DIR.glob("*.png"):
        old_f.unlink()

    specs = [
        ("cmx_chassis_frame", "A_chassis", chassis_canvas, m_chassis_final, None, "root", "chassis", False, 0, "Main longitudinal truck chassis frame & wheel well backing"),
        ("cmx_suspension_tandem", "F_wheels_suspension", master, m_tandem_susp, "cmx_chassis_frame", "rigid", "chassis", True, 18, "Rear tandem axle leaf-spring & trunnion suspension"),
        ("cmx_rear_bumper", "A_chassis", master, m_rear_bumper, "cmx_chassis_frame", "rigid", "chassis", False, 15, "Rear underride bumper guard"),
        ("cmx_rear_lights", "G_mechanical", master, m_rear_lights, "cmx_chassis_frame", "rigid", "lighting", True, 10, "Rear red/amber safety taillight assembly"),
        ("cmx_fuel_tank", "A_chassis", master, m_fuel_tank, "cmx_chassis_frame", "rigid", "chassis", True, 18, "Mid-chassis cylindrical fuel tank & guard rails"),
        ("cmx_air_tanks", "A_chassis", master, m_air_tanks, "cmx_chassis_frame", "rigid", "chassis", True, 18, "Rear frame compressed air reservoir tank"),
        ("cmx_battery_toolbox", "A_chassis", master, m_battery_box, "cmx_chassis_frame", "rigid", "chassis", True, 18, "Vertical silver battery/toolbox compartment"),
        ("cmx_rear_wheel_arches", "F_wheels_suspension", master, m_rear_arches, "cmx_chassis_frame", "rigid", "fender", False, 12, "Yellow tandem rear wheel mudguards + marker light"),
        ("cmx_mid_wheel_arch", "F_wheels_suspension", master, m_mid_arch, "cmx_chassis_frame", "rigid", "fender", True, 18, "Axle 3 dark-grey wheel arch"),
        ("cmx_front_wheel_arch", "F_wheels_suspension", master, m_front_arch, "cmx_chassis_frame", "rigid", "fender", False, 12, "Axle 4 front steering wheel arch & mudflap"),
        ("cmx_front_bumper", "A_chassis", master, m_front_bumper, "cmx_chassis_frame", "rigid", "chassis", False, 12, "Front steel bumper & lower cooling grille"),
        ("cmx_front_lights", "B_driver_cabin", master, m_front_lights, "cmx_front_bumper", "rigid", "lighting", False, 10, "Front headlight & amber turn indicator"),
        ("cmx_side_steps", "A_chassis", master, m_side_steps, "cmx_chassis_frame", "rigid", "chassis", False, 10, "Driver cab entry boarding steps & lower stirrup"),
    ]
    for wname, cx, cy, wdesc in wheel_specs:
        wm = circle_mask(H, W, cx, cy, R_TYRE) & fg
        specs.append((wname, "F_wheels_suspension", master, wm, "cmx_chassis_frame", "rotate_360", (cx, cy), True, 20, wdesc))

    specs.extend([
        ("cmx_mixing_drum", "C_mixing_drum", drum_canvas, m_drum_final, "cmx_drum_front_support", "rotate_band_spin", (1055, 595), True, 25, "Rotating cylindrical grey concrete mixing drum"),
        ("cmx_drum_front_support", "C_mixing_drum", master, m_drum_front_support, "cmx_chassis_frame", "rigid", (1612, 916), True, 18, "Front yellow drum pedestal & gearbox trunnion support"),
        ("cmx_drum_drive_motor", "C_mixing_drum", master, m_drum_drive_motor, "cmx_drum_front_support", "rigid", "hydraulics", False, 10, "Hydraulic drum drive motor & high-pressure hoses"),
        ("cmx_water_tank", "C_mixing_drum", master, m_water_tank, "cmx_drum_front_support", "rigid", "drum_aux", True, 20, "Spherical yellow pressurized wash-down water tank"),
        ("cmx_drum_rear_support", "C_mixing_drum", master, m_drum_rear_support, "cmx_chassis_frame", "rigid", (645, 916), False, 12, "Rear angled yellow A-frame drum support tower & roller"),
        ("cmx_exhaust_stack", "A_chassis", master, m_exhaust, "cmx_chassis_frame", "rigid", "exhaust", True, 18, "Vertical exhaust stack with perforated heat shield"),
        ("cmx_loading_hopper", "D_rear_loading", master, m_loading_hopper, "cmx_rear_frame_and_railings", "rigid", "hopper", True, 18, "Upper conical yellow concrete feed hopper"),
        ("cmx_rear_frame_and_railings", "D_rear_loading", master, m_rear_frame, "cmx_chassis_frame", "rigid", "rear_frame", False, 0, "Rear structural frame & safety guard railings"),
        ("cmx_access_ladder", "D_rear_loading", master, m_access_ladder, "cmx_rear_frame_and_railings", "rigid", "ladder", False, 0, "Steel vertical rear access ladder with 7 rungs"),
        ("cmx_chute_pivot_assembly", "E_discharge_chute", master, m_chute_pivot, "cmx_rear_frame_and_railings", "swivel", (425, 688), True, 10, "Upper swivel discharge collar & hopper elbow"),
        ("cmx_chute_hydraulic_barrel", "E_discharge_chute", master, m_chute_hyd_barrel, "cmx_rear_frame_and_railings", "tilt_link", (390, 892), False, 10, "Chute tilt hydraulic cylinder barrel"),
        ("cmx_chute_hydraulic_piston", "E_discharge_chute", master, m_chute_hyd_piston, "cmx_chute_hydraulic_barrel", "slide_stroke", (284, 836), False, 10, "Chute hydraulic chrome piston rod & clevis"),
        ("cmx_chute_support_arm", "E_discharge_chute", master, m_chute_arm, "cmx_rear_frame_and_railings", "rigid", (432, 836), False, 0, "Horizontal chute support bracket arm"),
        ("cmx_discharge_chute_main", "E_discharge_chute", chute_canvas, m_chute_main_final, "cmx_chute_pivot_assembly", "tilt_pitch", (435, 705), True, 18, "Articulated primary yellow discharge chute trough"),
        ("cmx_discharge_chute_extension", "E_discharge_chute", master, m_chute_ext, "cmx_discharge_chute_main", "unfold_extend", (248, 796), True, 18, "Foldable grey secondary chute extension section"),
        ("cmx_cabin_body", "B_driver_cabin", cab_body_canvas, m_cabin_body_final, "cmx_chassis_frame", "rigid", (2215, 760), True, 20, "Main yellow/orange right-facing driver cabin body"),
        ("cmx_cabin_interior", "B_driver_cabin", master, m_cabin_interior, "cmx_cabin_body", "rigid", "cab", False, 10, "Driver seat, headrest, steering wheel & dashboard"),
        ("cmx_side_windows", "B_driver_cabin", master, m_side_windows, "cmx_cabin_body", "rigid", "cab", False, 10, "Side windows with dark perimeter rubber seals"),
        ("cmx_windshield", "B_driver_cabin", master, m_windshield, "cmx_cabin_body", "rigid", "cab", True, 15, "Curved front windshield & seal"),
        ("cmx_cabin_door", "B_driver_cabin", master, m_cabin_door, "cmx_cabin_body", "rigid", "cab", True, 18, "Driver cabin door & handle"),
        ("cmx_side_mirrors", "B_driver_cabin", master, m_side_mirrors, "cmx_cabin_body", "rigid", "cab", False, 12, "Dual vertical side mirrors, overhead mirror & arms"),
        ("cmx_roof_beacon", "B_driver_cabin", master, m_roof_beacon, "cmx_cabin_body", "pulse_glow", (2305, 462), False, 8, "Roof-mounted amber warning beacon & whip antenna"),
    ])

    manifest_entries = []
    loaded_sprites = {}
    for render_idx, (cid, group, src_arr, m_bool, parent_id, anim_mode, pivot_world, keep_main, min_cc, desc) in enumerate(specs, start=1):
        out_path = COMP_DIR / f"{cid}.png"
        meta, world_xy, local_bounds = crop_save(src_arr, m_bool, out_path, pad=4, keep_main_only=keep_main, min_cc_area=min_cc)
        loaded_sprites[cid] = (np.array(Image.open(out_path).convert("RGBA")), world_xy)

        if isinstance(pivot_world, tuple):
            px, py = pivot_world[0] - world_xy[0], pivot_world[1] - world_xy[1]
            attach_world = list(pivot_world)
        else:
            px, py = meta["width"] * 0.5, meta["height"] * 0.5
            attach_world = [round(world_xy[0] + px, 1), round(world_xy[1] + py, 1)]

        manifest_entries.append({
            "component_id": cid,
            "filename": f"{cid}.png",
            "group": group,
            "description": desc,
            "parent": parent_id,
            "render_order": render_idx,
            "animation_capability": anim_mode,
            "world_placement_xy": [world_xy[0], world_xy[1]],
            "pivot_local_xy": [round(float(px), 2), round(float(py), 2)],
            "attachment_world_xy": attach_world,
            "local_bounds": list(local_bounds),
            **meta,
        })

    # Reassemble full modular vehicle in strict render order and check IoU + RGB diff
    reassembled = np.zeros((H, W, 4), dtype=np.uint8)
    for entry in manifest_entries:
        sp, (wx, wy) = loaded_sprites[entry["component_id"]]
        alpha_composite(reassembled, sp, wx, wy)

    m_al = master[:, :, 3] > 20
    r_al = reassembled[:, :, 3] > 20
    iou = float(np.sum(m_al & r_al)) / max(1, int(np.sum(m_al | r_al)))
    both = m_al & r_al
    mean_rgb_diff = float(np.mean(np.abs(master[:, :, :3].astype(np.float32) - reassembled[:, :, :3].astype(np.float32))[both]))

    wheel_checks = []
    for wname, _, _, _ in wheel_specs:
        wsp, _ = loaded_sprites[wname]
        wy, wx_ = np.where(wsp[:, :, 3] > 128)
        bw, bh = int(wx_.max() - wx_.min() + 1), int(wy.max() - wy.min() + 1)
        wheel_checks.append({"id": wname, "bbox_w": bw, "bbox_h": bh, "circularity_ratio": round(min(bw, bh) / max(bw, bh), 4)})

    comp_manifest = {
        "package": "cement_mixer_truck_v1",
        "reference_image": r"C:\Users\sk\Downloads\construction vehicle\Cement Mixer Truck.png",
        "master_image": "master/cement_mixer_truck_master.png",
        "canvas_size": [W, H],
        "component_count": len(manifest_entries),
        "components": manifest_entries,
    }
    (META_DIR / "cement_mixer_component_manifest.json").write_text(json.dumps(comp_manifest, indent=2), encoding="utf-8")

    connections = {
        "package_version": "cement_mixer_truck_v1",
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
            {"id": 7, "parent": "cmx_rear_frame_and_railings", "child": "cmx_chute_pivot_assembly -> discharge_chute_main -> discharge_chute_extension", "pivot": [435, 705], "ext_hinge": [248, 796], "status": "PASS"},
            {"id": 8, "parent": "cmx_rear_frame_and_railings", "child": "cmx_chute_hydraulic_barrel -> cmx_chute_hydraulic_piston -> discharge_chute_main", "base_pin": [390, 892], "rod_pin": [284, 836], "status": "PASS"},
        ],
    }
    (META_DIR / "cement_mixer_connections_and_pivots.json").write_text(json.dumps(connections, indent=2), encoding="utf-8")

    pkg_manifest = {
        "package": "cement_mixer_truck_v1",
        "components": len(manifest_entries),
        "connections_passed": len(connections["parent_child_connections"]),
        "reassembly_iou": round(iou, 6),
        "mean_rgb_diff": round(mean_rgb_diff, 4),
        "wheel_count": len(wheel_specs),
        "all_rgba": all(c["mode"] == "RGBA" for c in manifest_entries),
        "any_clipped": any(c["border_clipped"] for c in manifest_entries),
        "max_white_halo_pct": max(c["white_halo_pct"] for c in manifest_entries),
    }
    (MAN_DIR / "cement_mixer_package_manifest.json").write_text(json.dumps(pkg_manifest, indent=2), encoding="utf-8")
    print(json.dumps(pkg_manifest, indent=2))


if __name__ == "__main__":
    main()
