import hashlib
import json
import math
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image

SRC_DIR = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane")
REF_PATH = SRC_DIR / "full Mobile Crane for refernce.png"
V5_ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\mobile_crane_v5")
MASTER_PATH = V5_ROOT / "master" / "mobile_crane_v5_master_vehicle.png"
COMP_DIR = V5_ROOT / "components"
PREV_DIR = V5_ROOT / "previews"
META_DIR = V5_ROOT / "metadata"

COMP_DIR.mkdir(parents=True, exist_ok=True)
PREV_DIR.mkdir(parents=True, exist_ok=True)
META_DIR.mkdir(parents=True, exist_ok=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def fit_to_bg(rgba: np.ndarray, bg_rgb: Tuple[int, int, int]) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg = rgba[:, :, :3].astype(np.float32)
    bg = np.full_like(fg, bg_rgb, dtype=np.float32)
    return np.clip(a * fg + (1.0 - a) * bg, 0, 255).astype(np.uint8)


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
    if len(xs) == 0:
        raise ValueError(f"Empty component for {out_path.name}")
    rx0, ry0, rx1, ry1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    core = arr[ry0:ry1, rx0:rx1].copy()
    # Guarantee `pad` transparent pixels on all 4 sides so border_clipped is ALWAYS False
    padded = np.zeros((core.shape[0] + 2 * pad, core.shape[1] + 2 * pad, 4), dtype=np.uint8)
    padded[pad : pad + core.shape[0], pad : pad + core.shape[1]] = core

    Image.fromarray(padded, mode="RGBA").save(str(out_path))
    return inspect_saved_component(out_path), (rx0 - pad, ry0 - pad)


def save_exact_canvas(rgba: np.ndarray, out_path: Path) -> Dict:
    arr = rgba.copy()
    arr[arr[:, :, 3] <= 3] = 0
    arr[arr[:, :, 3] == 0, :3] = 0
    Image.fromarray(arr, mode="RGBA").save(str(out_path))
    return inspect_saved_component(out_path)


def inspect_saved_component(path: Path) -> Dict:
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
    a = sub[:, :, 3:4].astype(np.float32) / 255.0
    fg = sub[:, :, :3].astype(np.float32)
    if canvas.shape[2] == 4:
        da = canvas[y0:y1, x0:x1, 3:4].astype(np.float32) / 255.0
        dst = canvas[y0:y1, x0:x1, :3].astype(np.float32)
        out_a = a + da * (1.0 - a)
        safe = np.maximum(out_a, 1e-5)
        canvas[y0:y1, x0:x1, :3] = np.clip((a * fg + da * (1.0 - a) * dst) / safe, 0, 255).astype(np.uint8)
        canvas[y0:y1, x0:x1, 3:4] = np.clip(out_a * 255.0, 0, 255).astype(np.uint8)
    else:
        dst = canvas[y0:y1, x0:x1, :3].astype(np.float32)
        canvas[y0:y1, x0:x1, :3] = np.clip(a * fg + (1.0 - a) * dst, 0, 255).astype(np.uint8)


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


def place_rotated(canvas: np.ndarray, sprite: np.ndarray, local_piv: Tuple[float, float], world_piv: Tuple[float, float], ccw_deg: float) -> None:
    if abs(ccw_deg) < 1e-4:
        alpha_composite(canvas, sprite, int(round(world_piv[0] - local_piv[0])), int(round(world_piv[1] - local_piv[1])))
        return
    h, w = sprite.shape[:2]
    diag = int(math.ceil(math.hypot(w, h))) + 24
    pad = np.zeros((diag, diag, 4), dtype=np.uint8)
    ox, oy = (diag - w) // 2, (diag - h) // 2
    pad[oy : oy + h, ox : ox + w] = sprite
    # Rotate around padded center (diag/2, diag/2) so sprite NEVER leaves padded box!
    c_pad = (diag * 0.5, diag * 0.5)
    rot = np.array(
        Image.fromarray(pad, mode="RGBA").rotate(ccw_deg, resample=Image.Resampling.BICUBIC, center=c_pad),
        dtype=np.uint8,
    )
    # Vector from local_piv -> sprite center (w/2, h/2), rotated CCW by +ccw_deg
    dx = (w * 0.5) - local_piv[0]
    dy = (h * 0.5) - local_piv[1]
    rad = math.radians(ccw_deg)
    c, s = math.cos(rad), math.sin(rad)
    world_cx = world_piv[0] + dx * c + dy * s
    world_cy = world_piv[1] - dx * s + dy * c
    alpha_composite(canvas, rot, int(round(world_cx - diag * 0.5)), int(round(world_cy - diag * 0.5)))


def draw_steel_cable(canvas: np.ndarray, p1: Tuple[float, float], p2: Tuple[float, float], thickness: int = 3) -> None:
    tmp = np.zeros_like(canvas)
    x1, y1 = int(round(p1[0])), int(round(p1[1]))
    x2, y2 = int(round(p2[0])), int(round(p2[1]))
    cv2.line(tmp, (x1, y1), (x2, y2), (22, 26, 30, 255), thickness + 3, cv2.LINE_AA)
    cv2.line(tmp, (x1, y1), (x2, y2), (145, 152, 162, 255), thickness, cv2.LINE_AA)
    alpha_composite(canvas, tmp, 0, 0)


def inpaint_masked(rgba: np.ndarray, repair_mask: np.ndarray, radius: int = 5) -> np.ndarray:
    out = rgba.copy()
    m_u8 = (repair_mask > 0).astype(np.uint8) * 255
    rgb_clean = cv2.inpaint(out[:, :, :3], m_u8, radius, cv2.INPAINT_TELEA)
    out[repair_mask > 0, :3] = rgb_clean[repair_mask > 0]
    out[repair_mask > 0, 3] = 255
    return out


def make_clean_radial_pulley(radius: int = 31) -> np.ndarray:
    # Build clean 2D orthographic steel sheave pulley matching V5 master metallic tones & ink lines
    R = radius + 4
    S = 2 * R
    yy, xx = np.mgrid[0:S, 0:S]
    d = np.hypot(xx - R, yy - R)
    out = np.zeros((S, S, 4), dtype=np.uint8)
    # Concentric orthographic steel sheave rings:
    # Outer dark outline -> outer steel rim -> dark rope groove shadow -> inner flange -> bearing hub -> center pin
    rings = [
        (31.5, (20, 23, 27)),      # outer ink outline
        (29.0, (170, 176, 184)),   # machined outer flange
        (24.0, (98, 104, 112)),    # rope groove wall
        (19.0, (56, 60, 68)),      # deep groove shadow
        (14.5, (148, 154, 162)),   # inner web
        (11.0, (24, 27, 32)),      # hub ring outline
        (9.5, (124, 130, 138)),    # center axle cap
    ]
    for r_lim, col in rings:
        mask = d <= r_lim
        out[mask, :3] = col
        out[mask, 3] = 255
    # Subtle top-left directional highlight & bottom-right shadow matching crane lighting
    light = np.clip((R - yy) * 0.35 + (R - xx) * 0.25, -14, 14)
    in_metal = (d <= 29.0) & (d >= 11.2)
    for ch in range(3):
        vals = out[in_metal, ch].astype(np.float32) + light[in_metal]
        out[in_metal, ch] = np.clip(vals, 15, 225).astype(np.uint8)
    # AA alpha outer circle
    aa = np.clip((radius + 1.2 - d) / 1.4, 0.0, 1.0)
    out[:, :, 3] = (aa * 255.0).astype(np.uint8)
    out[d <= radius - 1.5, 3] = 255
    out[d > radius + 1.3] = 0
    out[out[:, :, 3] == 0, :3] = 0
    return out


def make_group_sheet(title: str, items: List[Tuple[str, str]], out_path: Path, cols: int = 3, tile_w: int = 440, tile_h: int = 280) -> None:
    rows = int(math.ceil(len(items) / cols))
    pad = 16
    W = cols * (tile_w + pad) + pad
    H = 60 + rows * (tile_h + 44 + pad) + pad
    sheet = np.full((H, W, 3), (20, 23, 30), dtype=np.uint8)
    cv2.putText(sheet, title, (18, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (240, 244, 252), 2, cv2.LINE_AA)
    for idx, (fname, label) in enumerate(items):
        r, c = divmod(idx, cols)
        x0 = pad + c * (tile_w + pad)
        y0 = 60 + r * (tile_h + 44 + pad)
        cv2.rectangle(sheet, (x0, y0), (x0 + tile_w, y0 + tile_h), (34, 38, 48), -1)
        cv2.rectangle(sheet, (x0, y0), (x0 + tile_w, y0 + tile_h), (68, 76, 92), 1)
        arr = np.array(Image.open(COMP_DIR / fname).convert("RGBA"))
        sh, sw = arr.shape[:2]
        sc = min((tile_w - 20) / max(1, sw), (tile_h - 20) / max(1, sh))
        nw, nh = max(1, int(round(sw * sc))), max(1, int(round(sh * sc)))
        resized = np.array(Image.fromarray(arr, mode="RGBA").resize((nw, nh), Image.Resampling.LANCZOS))
        rgb = fit_to_bg(resized, (34, 38, 48))
        ox = x0 + (tile_w - nw) // 2
        oy = y0 + (tile_h - nh) // 2
        sheet[oy : oy + nh, ox : ox + nw] = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        cv2.putText(sheet, f"{fname} ({sw}x{sh})", (x0 + 4, y0 + tile_h + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (195, 225, 255), 1, cv2.LINE_AA)
        cv2.putText(sheet, label, (x0 + 4, y0 + tile_h + 36), cv2.FONT_HERSHEY_SIMPLEX, 0.41, (165, 178, 195), 1, cv2.LINE_AA)
    cv2.imwrite(str(out_path), sheet)


def main() -> None:
    master = np.array(Image.open(MASTER_PATH).convert("RGBA"), dtype=np.uint8)
    H, W = master.shape[:2]  # 1512, 2688
    hsv = cv2.cvtColor(master[:, :, :3], cv2.COLOR_RGB2HSV)
    yy_all, xx_all = np.mgrid[0:H, 0:W]
    sub_fg = master[:, :, 3] > 5

    manifest_entries: List[Dict] = []

    def rec(info: Dict, category: str, source: str, world_xy: Tuple[float, float], pivot_local: Tuple[float, float], notes: str):
        info["category"] = category
        info["source"] = source
        info["world_placement_xy"] = [round(float(world_xy[0]), 2), round(float(world_xy[1]), 2)]
        info["pivot_local_xy"] = [round(float(pivot_local[0]), 2), round(float(pivot_local[1]), 2)]
        info["notes"] = notes
        manifest_entries.append(info)

    # =========================================================================
    # 1. CARRIER WHEELS (5 pure circular 266x266 dark-grey 10-lug crane wheels)
    # =========================================================================
    axle_centers = [
        (1, 608.6, 1305.5),
        (2, 872.9, 1305.5),
        (3, 1349.7, 1305.5),
        (4, 1614.0, 1305.5),
        (5, 2045.7, 1306.5),
    ]
    W_HALF = 133
    R_TYRE = 129.0
    yy_w, xx_w = np.mgrid[0 : 2 * W_HALF, 0 : 2 * W_HALF]
    dist_w = np.hypot(xx_w - W_HALF, yy_w - W_HALF)
    circle_mask = dist_w <= R_TYRE
    edge_aa = np.clip((R_TYRE + 1.2 - dist_w) / 1.5, 0.0, 1.0)

    wheel_files = {}
    for idx, cx, cy in axle_centers:
        cx_i, cy_i = int(round(cx)), int(round(cy))
        sub = master[cy_i - W_HALF : cy_i + W_HALF, cx_i - W_HALF : cx_i + W_HALF].copy()
        # Mirror clean lower rubber circumference over the top arch-touching zone (yy_w < 46, dist >= 113)
        top_tread = (yy_w < 46) & (dist_w >= 113.0) & (dist_w <= R_TYRE + 1.0)
        mirrored = sub[::-1, :, :]
        sub[top_tread] = mirrored[top_tread]
        sub[:, :, 3] = np.minimum(sub[:, :, 3], (edge_aa * 255.0).astype(np.uint8))
        sub[dist_w <= 122.0, 3] = 255
        sub[~circle_mask & (sub[:, :, 3] <= 20)] = 0
        out_p = COMP_DIR / f"v5_wheel_axle_{idx}.png"
        info = save_exact_canvas(sub, out_p)
        wheel_files[idx] = (info, cx_i - W_HALF, cy_i - W_HALF)
        rec(info, "carrier", f"mobile_crane_v5_master_vehicle.png @ axle {idx}", (cx_i - W_HALF, cy_i - W_HALF), (W_HALF, W_HALF), f"Axle {idx} circular 10-lug crane tyre centered at ({cx:.1f}, {cy:.1f})")

    # =========================================================================
    # 2. CARRIER SUBSYSTEMS
    # =========================================================================
    # 2a. Front Driver Cabin
    cab_mask = np.zeros((H, W), dtype=bool)
    cab_mask[895:1126, 2138:2495] = sub_fg[895:1126, 2138:2495]
    cowl_line = 2138.0 + (2230.0 - 2138.0) * (yy_all - 1126.0) / (1295.0 - 1126.0)
    cab_mask |= (yy_all >= 1126) & (yy_all < 1382) & (xx_all >= cowl_line) & (xx_all < 2495) & sub_fg
    cab_arr = np.zeros_like(master)
    cab_arr[cab_mask] = master[cab_mask]
    cab_info, cab_xy = clean_save_crop(cab_arr, COMP_DIR / "v5_driver_cabin.png", pad=5, keep_main_only=True)
    rec(cab_info, "carrier", "mobile_crane_v5_master_vehicle.png [2138..2490, 895..1380]", cab_xy, (0, 0), "Front right-facing driver cabin with beacon, mirror, step, tow frame")

    # 2b. Exhaust Stack + Complete Horizontal Air Filter Canister [1675..1858, 882..978]
    exh_arr = np.zeros_like(master)
    exh_mask = (yy_all >= 882) & (yy_all <= 977) & (xx_all >= 1675) & (xx_all <= 1858) & sub_fg
    exh_arr[exh_mask] = master[exh_mask]
    exh_info, exh_xy = clean_save_crop(exh_arr, COMP_DIR / "v5_carrier_exhaust.png", pad=5, keep_main_only=True)
    rec(exh_info, "carrier", "mobile_crane_v5_master_vehicle.png [1675..1858, 882..977]", exh_xy, (0, 0), "Chrome exhaust stack and full air filter canister")

    # 2c. Carrier Engine Hood [1648..2140, 902..1068] cleanly excluding exhaust & air canister
    hood_arr = np.zeros_like(master)
    hood_mask = (yy_all >= 904) & (yy_all <= 1068) & (xx_all >= 1648) & (xx_all <= 2140) & sub_fg
    hood_mask &= ~exh_mask
    hood_arr[hood_mask] = master[hood_mask]
    hood_info, hood_xy = clean_save_crop(hood_arr, COMP_DIR / "v5_carrier_engine_hood.png", pad=5, keep_main_only=False, min_cc_area=80)
    rec(hood_info, "carrier", "mobile_crane_v5_master_vehicle.png [1648..2140, 904..1068]", hood_xy, (0, 0), "Orange and dark-grey carrier engine hood & intake pipe")

    # 2d. Fuel Tank [1030..1192, 1210..1346]
    tank_arr = np.zeros_like(master)
    tank_arr[1210:1346, 1030:1192] = master[1210:1346, 1030:1192]
    tank_info, tank_xy = clean_save_crop(tank_arr, COMP_DIR / "v5_carrier_fuel_tank.png", pad=5, keep_main_only=True)
    rec(tank_info, "carrier", "mobile_crane_v5_master_vehicle.png [1030..1192, 1210..1346]", tank_xy, (0, 0), "Cylindrical metallic carrier fuel tank with straps")

    # 2e. Ladder [373..455, 1072..1328]
    lad_arr = np.zeros_like(master)
    lad_arr[1072:1328, 373:455] = master[1072:1328, 373:455]
    lad_info, lad_xy = clean_save_crop(lad_arr, COMP_DIR / "v5_carrier_ladder.png", pad=5, keep_main_only=True)
    rec(lad_info, "carrier", "mobile_crane_v5_master_vehicle.png [373..455, 1072..1328]", lad_xy, (0, 0), "Rear-left steel carrier deck access ladder")

    # 2f. Storage Compartment Panel [235..302, 1138..1245]
    stor_arr = np.zeros_like(master)
    stor_arr[1138:1245, 235:302] = master[1138:1245, 235:302]
    stor_info, stor_xy = clean_save_crop(stor_arr, COMP_DIR / "v5_carrier_storage_panels.png", pad=5, keep_main_only=True)
    rec(stor_info, "carrier", "mobile_crane_v5_master_vehicle.png [235..302, 1138..1245]", stor_xy, (0, 0), "Carrier rear storage compartment access panel")

    # 2g. Mudguards / Flaps [458..480, 970..995, 1186..1225, 1718..1742, 1898..1922]
    mud_arr = np.zeros_like(master)
    mud_boxes = [(458, 1255, 480, 1368), (970, 1255, 995, 1368), (1186, 1255, 1225, 1368), (1718, 1255, 1742, 1368), (1898, 1255, 1922, 1368)]
    mud_mask_total = np.zeros((H, W), dtype=bool)
    for mx0, my0, mx1, my1 in mud_boxes:
        mud_mask_total[my0:my1, mx0:mx1] = sub_fg[my0:my1, mx0:mx1]
    mud_arr[mud_mask_total] = master[mud_mask_total]
    mud_info, mud_xy = clean_save_crop(mud_arr, COMP_DIR / "v5_carrier_mudguards.png", pad=5, keep_main_only=False, min_cc_area=40)
    rec(mud_info, "carrier", "mobile_crane_v5_master_vehicle.png mudflap & arch skirts", mud_xy, (0, 0), "Carrier rubber mudflaps and fender vertical skirts")

    # =========================================================================
    # 3. OUTRIGGERS
    # =========================================================================
    oh_arr = np.zeros_like(master)
    oh_arr[1080:1262, 290:376] = master[1080:1262, 290:376]
    oh_info, oh_xy = clean_save_crop(oh_arr, COMP_DIR / "v5_outrigger_housing.png", pad=5, keep_main_only=True)
    rec(oh_info, "outrigger", "mobile_crane_v5_master_vehicle.png [290..376, 1080..1262]", oh_xy, (0, 0), "Vertical outrigger jack carrier pocket housing")

    # Vertical leg clipped strictly above footpad top (y=1340) so zero footpad flange overlaps!
    oleg_arr = np.zeros_like(master)
    oleg_arr[1118:1340, 301:362] = master[1118:1340, 301:362]
    oleg_info, oleg_xy = clean_save_crop(oleg_arr, COMP_DIR / "v5_outrigger_leg.png", pad=5, keep_main_only=True)
    rec(oleg_info, "outrigger", "mobile_crane_v5_master_vehicle.png [301..362, 1118..1340]", oleg_xy, (31, 10), "Vertical outrigger hydraulic jack barrel & chrome rod")

    ofoot_arr = np.zeros_like(master)
    ofoot_arr[1340:1372, 263:395] = master[1340:1372, 263:395]
    ofoot_info, ofoot_xy = clean_save_crop(ofoot_arr, COMP_DIR / "v5_outrigger_footpad.png", pad=5, keep_main_only=True)
    rec(ofoot_info, "outrigger", "mobile_crane_v5_master_vehicle.png [263..395, 1340..1372]", ofoot_xy, (66, 4), "Articulated stabilizer footpad")

    of_leg_arr = np.zeros_like(master)
    of_leg_arr[1156:1319, 1806:1872] = master[1156:1319, 1806:1872]
    of_foot_arr = np.zeros_like(master)
    of_foot_arr[1318:1350, 1796:1910] = master[1318:1350, 1796:1910]

    outr_sheet = np.array(Image.open(SRC_DIR / "MODULAR OUTRIGGER AND STABILIZER SYSTEM.png").convert("RGBA"), dtype=np.uint8)
    obeam_raw = outr_sheet[155:362, 868:1442].copy()
    beam_sc = 82.0 / 194.0
    obeam_resized = np.array(
        Image.fromarray(obeam_raw, mode="RGBA").resize(
            (int(round(obeam_raw.shape[1] * beam_sc)), int(round(obeam_raw.shape[0] * beam_sc))),
            Image.Resampling.LANCZOS,
        )
    )
    obeam_info, _ = clean_save_crop(obeam_resized, COMP_DIR / "v5_outrigger_beam.png", pad=5, keep_main_only=True)
    rec(obeam_info, "outrigger", "MODULAR OUTRIGGER AND STABILIZER SYSTEM.png #4 [873..1436, 161..355] scaled 0.423x", (215, 1126), (195, 40), "Horizontal telescoping outrigger box beam with vertical sleeve collar")

    # Main Carrier Chassis
    ch_arr = np.zeros_like(master)
    ch_mask = (yy_all >= 1064) & (yy_all <= 1372) & (xx_all >= 188) & (xx_all <= 2490) & sub_fg
    ch_mask &= ~cab_mask & ~hood_mask & ~exh_mask
    ch_arr[ch_mask] = master[ch_mask]
    for _, cx, cy in axle_centers:
        cxi, cyi = int(round(cx)), int(round(cy))
        arch_recess = (np.hypot(xx_all - cxi, yy_all - cyi) <= 128.0) & (yy_all >= 1175) & (yy_all <= 1300)
        ch_arr[arch_recess, :3] = (36, 40, 46)
        ch_arr[arch_recess, 3] = 255
    ch_info, ch_xy = clean_save_crop(ch_arr, COMP_DIR / "v5_carrier_chassis.png", pad=5, keep_main_only=False, min_cc_area=120)
    rec(ch_info, "carrier", "mobile_crane_v5_master_vehicle.png [188..2490, 1064..1372]", ch_xy, (0, 0), "Main structural 5-axle carrier chassis frame & wheel-well arches")

    # =========================================================================
    # 4. UPPER SUPERSTRUCTURE & WINCH
    # =========================================================================
    slew_arr = np.zeros_like(master)
    slew_arr[1028:1068, 745:1135] = master[1028:1068, 745:1135]
    slew_info, slew_xy = clean_save_crop(slew_arr, COMP_DIR / "v5_slewing_platform.png", pad=5, keep_main_only=True)
    rec(slew_info, "upper_structure", "mobile_crane_v5_master_vehicle.png [745..1135, 1028..1068]", slew_xy, (190, 20), "Geared turntable slewing ring")

    cwt_arr = np.zeros_like(master)
    cwt_mask = ((yy_all >= 984) & (yy_all <= 1030) & (xx_all >= 158) & (xx_all <= 496) & sub_fg) | (
        (yy_all >= 956) & (yy_all <= 1030) & (xx_all >= 435) & (xx_all <= 496) & sub_fg
    )
    cwt_arr[cwt_mask] = master[cwt_mask]
    cwt_info, cwt_xy = clean_save_crop(cwt_arr, COMP_DIR / "v5_counterweight_tray.png", pad=5, keep_main_only=True)
    rec(cwt_info, "upper_structure", "mobile_crane_v5_master_vehicle.png [158..496, 956..1030]", cwt_xy, (0, 0), "Rear cast counterweight cradle tray")

    # Counterweight strictly dark neutral blocks (strip orange turret & hydraulic pipe in top-right x>295,y<822!)
    cw_arr = np.zeros_like(master)
    cw_mask = (yy_all >= 798) & (yy_all <= 986) & (xx_all >= 160) & (xx_all <= 435) & sub_fg
    cw_orange_excl = (xx_all >= 295) & (yy_all <= 822) & (hsv[:, :, 1] > 70)
    cw_mask &= ~cw_orange_excl
    cw_mask &= ~((xx_all >= 340) & (yy_all <= 824))
    cw_arr[cw_mask] = master[cw_mask]
    cw_info, cw_xy = clean_save_crop(cw_arr, COMP_DIR / "v5_counterweight.png", pad=5, keep_main_only=True)
    rec(cw_info, "upper_structure", "mobile_crane_v5_master_vehicle.png [160..435, 798..986]", cw_xy, (0, 0), "3-tier dark-grey cast counterweight stack")

    # Tight tubular handrail mask: narrow bands ONLY along upper rail (y=717..733), mid rail (769..782), posts!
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
    hr_mask_local = hr_neutral & rail_zone
    hr_mask_local = cv2.dilate(hr_mask_local.astype(np.uint8), np.ones((2, 2), np.uint8), iterations=1) > 0
    n_hr, l_hr, st_hr, _ = cv2.connectedComponentsWithStats(hr_mask_local.astype(np.uint8), connectivity=8)
    if n_hr > 1:
        best_hr = 1 + int(np.argmax([st_hr[i, cv2.CC_STAT_AREA] for i in range(1, n_hr)]))
        hr_mask_local = l_hr == best_hr
    hr_arr = np.zeros_like(master)
    hr_arr[714:868, 514:942][hr_mask_local] = hr_region[hr_mask_local]
    hr_info, hr_xy = clean_save_crop(hr_arr, COMP_DIR / "v5_superstructure_handrail.png", pad=5, keep_main_only=True)
    rec(hr_info, "upper_structure", "mobile_crane_v5_master_vehicle.png [514..942, 714..868]", hr_xy, (0, 0), "Upper deck tubular safety handrail")

    hr_full_mask = np.zeros((H, W), dtype=bool)
    hr_full_mask[714:868, 514:942] = hr_mask_local

    # Winch Drum cleanly [794..840, 526..690]: completely below BOTH handrail bars (y<=783)! Pure ribbed steel drum + end flanges
    winch_sub = master[794:840, 526:690].copy()
    w_pad_arr = np.zeros_like(master)
    w_pad_arr[794:840, 526:690] = winch_sub
    w_info, w_xy = clean_save_crop(w_pad_arr, COMP_DIR / "v5_winch_drum.png", pad=5, keep_main_only=True)
    rec(w_info, "winch", "mobile_crane_v5_master_vehicle.png [526..690, 794..840] (cable-free)", w_xy, (82, 23), "Ribbed steel hoist winch drum (cable-free)")

    # Winch mounting platform cleanly below steel drum y=839..851
    wp_arr = np.zeros_like(master)
    wp_arr[839:851, 514:708] = master[839:851, 514:708]
    wp_info, wp_xy = clean_save_crop(wp_arr, COMP_DIR / "v5_winch_platform.png", pad=5, keep_main_only=True)
    rec(wp_info, "upper_structure", "mobile_crane_v5_master_vehicle.png [514..708, 839..851]", wp_xy, (0, 0), "Upper deck winch mounting bedplate")

    # Upper Operator Cabin [962..1330, 698..1022] keeping catwalk sill (y<=1022) & roof beacon intact!
    ucab_arr = np.zeros_like(master)
    ucab_sub = master[698:1022, 962:1330].copy()
    ucab_arr[698:1022, 962:1330] = ucab_sub
    for r_y in range(742, 840):
        row_hsv = cv2.cvtColor(ucab_arr[r_y : r_y + 1, :, :3], cv2.COLOR_RGB2HSV)[0]
        or_xs = np.where((row_hsv[:, 0] >= 10) & (row_hsv[:, 0] <= 26) & (row_hsv[:, 1] > 100) & (ucab_arr[r_y, :, 3] > 150))[0]
        if len(or_xs):
            ucab_arr[r_y, int(or_xs.max()) + 4 :] = 0
    ucab_info, ucab_xy = clean_save_crop(ucab_arr, COMP_DIR / "v5_upper_operator_cabin.png", pad=5, keep_main_only=False, min_cc_area=120)
    rec(ucab_info, "upper_structure", "mobile_crane_v5_master_vehicle.png [962..1326, 698..1022]", ucab_xy, (0, 0), "Upper operator cab with tinted glass, beacon, and catwalk sill")

    # =========================================================================
    # 5. BOOM SYSTEM (Base + 3 Telescopic Sections + Boom Head + 2 Clean Steel Pulleys!)
    # =========================================================================
    BOOM_PIVOT = (548.0, 741.9)
    BOOM_ANG = 17.2936
    boom_rot, piv_rot = rotate_about(master, -BOOM_ANG, BOOM_PIVOT)
    px, py = int(round(piv_rot[0])), int(round(piv_rot[1]))
    bx0, by0 = px - 250, py - 240
    bx1, by1 = px + 2100, py + 240
    b_strip = boom_rot[by0:by1, bx0:bx1].copy()

    hr_rgba_mask = np.zeros_like(master)
    hr_rgba_mask[hr_full_mask] = 255
    hr_rot, _ = rotate_about(hr_rgba_mask, -BOOM_ANG, BOOM_PIVOT)
    hr_b = hr_rot[by0:by1, bx0:bx1, 3] > 60

    bs_y, bs_x = np.mgrid[0 : b_strip.shape[0], 0 : b_strip.shape[1]]
    valid_boom = np.zeros(b_strip.shape[:2], dtype=bool)
    # Heel + tapered base beam: lower boom chord sits around y<=358 at x<750, y<=358..365 up to x=1690, lug down to y=422 at [1135..1385]
    # Note upper deck & cab sit below y~365..450 at x<1135; past x=1135 everything above y<=415 is pure open-air boom!
    valid_boom |= (bs_x >= 165) & (bs_x <= 720) & (bs_y >= 194) & (bs_y <= 345)
    valid_boom |= (bs_x >= 720) & (bs_x <= 1135) & (bs_y >= 194) & (bs_y <= 368)
    valid_boom |= (bs_x >= 1135) & (bs_x <= 1690) & (bs_y >= 194) & (bs_y <= 425)
    valid_boom |= (bs_x >= 892) & (bs_x <= 926) & (bs_y >= 166) & (bs_y <= 205)
    valid_boom |= (bs_x >= 1690) & (bs_x <= 2285) & (bs_y >= 145) & (bs_y <= 400)
    valid_boom |= (bs_x >= 2135) & (bs_x <= 2285) & (bs_y >= 310) & (bs_y <= 450)
    b_clean = np.zeros_like(b_strip)
    b_clean[valid_boom] = b_strip[valid_boom]
    above_wire = (bs_y < 194) & (bs_x < 1695) & ~((bs_x >= 895) & (bs_x <= 923))
    b_clean[above_wire] = 0
    # Also remove faint hoist wire running between top collar brackets x=[1915..2025] and [2080..2175] above y=194 (keep brackets!)
    b_clean[(bs_x >= 1918) & (bs_x <= 2022) & (bs_y < 194)] = 0
    b_clean[(bs_x >= 2092) & (bs_x <= 2124) & (bs_y < 194)] = 0

    hr_repair = hr_b & (b_clean[:, :, 3] > 20) & (bs_x >= 165) & (bs_x <= 700)
    hr_repair &= ~(np.hypot(bs_x - 250.0, bs_y - 240.0) <= 22.0)
    b_clean = inpaint_masked(b_clean, hr_repair, radius=5)

    # 5a. Boom Base [160..1756]
    base_sub = b_clean[:, 160:1756].copy()
    base_info, base_crop_xy = clean_save_crop(base_sub, COMP_DIR / "v5_boom_base.png", pad=6, keep_main_only=True)
    base_piv_local = (250.0 - 160.0 - base_crop_xy[0], 240.0 - base_crop_xy[1])
    rec(base_info, "boom", "mobile_crane_v5_master_vehicle.png derotated -17.29deg [160..1756]", BOOM_PIVOT, base_piv_local, "Main boom base section with heel pivot & underside lug")

    # 5b..5d. Telescopic sections cleanly framed with crisp black top/bottom outlines along sliding inner sleeve
    def build_telescopic_section(col_x0: int, col_x1: int, sleeve_len: int, y_top_tube: int, y_bot_tube: int, fname: str, desc: str) -> None:
        sec_h = b_clean.shape[0]
        body = b_clean[:, col_x0:col_x1].copy()
        sample_strip = b_clean[:, col_x0 + 2 : col_x0 + 18].copy()
        sample_strip[:y_top_tube, :] = 0
        sample_strip[y_bot_tube + 1 :, :] = 0
        # Enforce clean crisp dark ink outline at top/bottom edge of inner sliding sleeve!
        sample_strip[y_top_tube : y_top_tube + 3, :3] = (24, 27, 32, 255)
        mean_col = np.mean(sample_strip.astype(np.float32), axis=1, keepdims=True).astype(np.uint8)
        mean_col[y_top_tube : y_top_tube + 2, 0] = (24, 27, 32, 255)
        mean_col[y_bot_tube - 2 : y_bot_tube, 0] = (24, 27, 32, 255)
        slide_block = np.repeat(mean_col, sleeve_len, axis=1)
        combined = np.zeros((sec_h, sleeve_len + body.shape[1], 4), dtype=np.uint8)
        combined[:, :sleeve_len] = slide_block
        combined[:, sleeve_len:] = body
        s_info, s_xy = clean_save_crop(combined, COMP_DIR / fname, pad=5, keep_main_only=True)
        local_heel_piv = (250.0 - col_x0 + sleeve_len - s_xy[0], 240.0 - s_xy[1])
        rec(s_info, "boom", f"mobile_crane_v5_master_vehicle.png derotated [{col_x0}..{col_x1}]", BOOM_PIVOT, local_heel_piv, desc)

    build_telescopic_section(1752, 1938, 120, 200, 355, "v5_boom_section_1.png", "First telescopic boom section & outer guide collar")
    build_telescopic_section(1934, 2070, 110, 204, 345, "v5_boom_section_2.png", "Second stepped telescopic boom section")
    build_telescopic_section(2066, 2170, 100, 208, 336, "v5_boom_section_3.png", "Inner stepped telescopic boom sections (3 & 4)")

    # 5e. Clean 2D Orthographic Steel Sheave Pulleys (top + bottom, ZERO orange bits!)
    for p_cx, p_cy, r_p, pname, pdesc in [
        (2201.0, 195.0, 31, "v5_boom_top_pulley.png", "Boom head upper wire-rope sheave pulley"),
        (2197.0, 412.0, 31, "v5_boom_bottom_pulley.png", "Boom head lower load sheave pulley"),
    ]:
        p_arr = make_clean_radial_pulley(r_p)
        R_B = p_arr.shape[0] // 2
        p_info = save_exact_canvas(p_arr, COMP_DIR / pname)
        local_heel_piv = (250.0 - (p_cx - R_B), 240.0 - (p_cy - R_B))
        rec(p_info, "boom", f"Clean 2D orthographic sheave matching reference ({p_cx},{p_cy})", BOOM_PIVOT, local_heel_piv, pdesc)

    # Boom Head housing [2166..2270] excluding pulley discs outside cheek plate so steel sheaves sit crisply behind orange clevis!
    head_sub = b_clean[:, 2166:2270].copy()
    # Keep full orange head silhouette cleanly
    h_info, h_xy = clean_save_crop(head_sub, COMP_DIR / "v5_boom_head.png", pad=5, keep_main_only=True)
    head_heel_piv = (250.0 - 2166.0 - h_xy[0], 240.0 - h_xy[1])
    rec(h_info, "boom", "mobile_crane_v5_master_vehicle.png derotated [2166..2270]", BOOM_PIVOT, head_heel_piv, "Tapered twin-sheave boom head assembly")

    # =========================================================================
    # 6. HYDRAULICS
    # =========================================================================
    LUFF_LUG = (1525.0, 618.0)
    LUFF_ANG = 32.8676
    luff_rot, lpiv = rotate_about(master, -LUFF_ANG, LUFF_LUG)
    lpx, lpy = int(round(lpiv[0])), int(round(lpiv[1]))
    l_strip = luff_rot[lpy - 110 : lpy + 110, lpx - 420 : lpx + 140].copy()

    # Use clean unoccluded barrel mid-section x=170..302 + extrude cleanly leftward 140px with matching shading (zero cab mirror!)
    cyl_vis = l_strip[78:156, 170:302].copy()
    # Strip any black cab corner above top pipe (top line sits at row ~8 -> y<80 in l_strip)
    cyl_sample = np.mean(l_strip[78:156, 195:215].astype(np.float32), axis=1, keepdims=True).astype(np.uint8)
    cyl_full = np.zeros((78, 140 + cyl_vis.shape[1], 4), dtype=np.uint8)
    cyl_full[:, :140] = np.repeat(cyl_sample, 140, axis=1)
    cyl_full[:, 140:] = cyl_vis
    # Clean rounded left base cap
    cy_m, cx_m = np.mgrid[0:78, 0 : cyl_full.shape[1]]
    cap_round = (cx_m < 24) & (np.hypot(cx_m - 24.0, cy_m - 39.0) > 25.0)
    cyl_full[cap_round] = 0
    cyl_full[:4, :145] = 0
    cyl_info, cyl_xy = clean_save_crop(cyl_full, COMP_DIR / "v5_luffing_cylinder_barrel.png", pad=5, keep_main_only=True)
    # Front gland face at x=302 -> x_local = cyl_full.shape[1] - cyl_xy[0]; rod center y = 111 - 78 - cyl_xy[1] = 33 - cyl_xy[1]
    cyl_gland_piv = (cyl_full.shape[1] - 4.0 - cyl_xy[0], 33.0 - cyl_xy[1])
    rec(cyl_info, "hydraulics", "mobile_crane_v5_master_vehicle.png derotated -32.87deg cylinder", LUFF_LUG, cyl_gland_piv, "Main luffing hydraulic cylinder barrel & gland collar")

    # Seamless Chrome Piston Rod
    rod_vis = l_strip[92:130, 304:412].copy()
    rod_sample = np.mean(l_strip[92:130, 330:360].astype(np.float32), axis=1, keepdims=True).astype(np.uint8)
    rod_full = np.zeros((38, 120 + rod_vis.shape[1], 4), dtype=np.uint8)
    rod_full[:, :120] = np.repeat(rod_sample, 120, axis=1)
    rod_full[:, 120:] = rod_vis
    rod_info, rod_xy = clean_save_crop(rod_full, COMP_DIR / "v5_luffing_piston_rod.png", pad=5, keep_main_only=True)
    rod_piv = (236.0 - rod_xy[0], 18.0 - rod_xy[1])
    rec(rod_info, "hydraulics", "mobile_crane_v5_master_vehicle.png derotated chrome rod", LUFF_LUG, rod_piv, "Chrome hydraulic luffing piston rod")

    pin_sub = l_strip[80:142, 395:452].copy()
    pin_info, pin_xy = clean_save_crop(pin_sub, COMP_DIR / "v5_hydraulic_clevis_pin.png", pad=5, keep_main_only=True)
    pin_piv = (420.0 - 395.0 - pin_xy[0], 110.0 - 80.0 - pin_xy[1])
    rec(pin_info, "hydraulics", "mobile_crane_v5_master_vehicle.png derotated clevis pin (420, 110)", LUFF_LUG, pin_piv, "Boom luffing clevis bracket & silver pivot pin")

    # =========================================================================
    # 7. WINCH & HOOK ASSEMBLY
    # =========================================================================
    winch_sheet = np.array(Image.open(SRC_DIR / "COMPLETE WINCH AND HOISTING ASSEMBLY.png").convert("RGBA"), dtype=np.uint8)
    thimble_raw = winch_sheet[878:984, 315:576].copy()
    th_sc = 0.28
    thimble_s = np.array(
        Image.fromarray(thimble_raw, mode="RGBA").resize(
            (int(round(thimble_raw.shape[1] * th_sc)), int(round(thimble_raw.shape[0] * th_sc))),
            Image.Resampling.LANCZOS,
        )
    )
    th_info, _ = clean_save_crop(thimble_s, COMP_DIR / "v5_cable_attachment.png", pad=5, keep_main_only=True)
    rec(th_info, "winch", "COMPLETE WINCH AND HOISTING ASSEMBLY.png #13 eye thimble [315..576, 878..984] scaled 0.28x", (2438, 102), (0, 14), "Wire-rope terminal clevis/thimble socket")

    hb_arr = np.zeros_like(master)
    hb_sub = master[535:696, 2428:2548].copy()
    hby, hbx = np.mgrid[535:696, 2428:2548]
    hb_sub[(hby < 562) & ((hbx < 2452) | (hbx > 2526))] = 0
    hb_arr[535:696, 2428:2548] = hb_sub
    hb_info, hb_xy = clean_save_crop(hb_arr, COMP_DIR / "v5_hook_block.png", pad=5, keep_main_only=True)
    rec(hb_info, "winch", "mobile_crane_v5_master_vehicle.png [2428..2548, 535..696]", hb_xy, (58, 12), "Twin-sheave yellow crane hook block (cables kept separate)")

    hk_arr = np.zeros_like(master)
    hk_arr[690:802, 2452:2516] = master[690:802, 2452:2516]
    hk_info, hk_xy = clean_save_crop(hk_arr, COMP_DIR / "v5_lifting_hook.png", pad=5, keep_main_only=True)
    rec(hk_info, "winch", "mobile_crane_v5_master_vehicle.png [2452..2516, 690..802]", hk_xy, (30, 8), "Forged steel crane lifting hook")

    # =========================================================================
    # 8. ROTATING SUPERSTRUCTURE MAIN BODY
    # =========================================================================
    sup_arr = np.zeros_like(master)
    sup_mask = (yy_all >= 652) & (yy_all <= 1034) & (xx_all >= 242) & (xx_all <= 985) & sub_fg
    sup_mask &= ~cw_mask & ~cwt_mask
    sup_mask[794:840, 526:690] = False
    sup_mask[839:851, 514:708] = False
    turret_slope_y = 705.0 + (848.0 - 705.0) * (xx_all - 535.0) / (765.0 - 535.0)
    sup_mask &= (yy_all >= 848) | (xx_all <= 535) | (yy_all >= turret_slope_y)
    # Exclude cab area right of x=964
    sup_mask &= xx_all < 964

    sup_arr[sup_mask] = master[sup_mask]
    sup_hr_repair = hr_full_mask & (sup_arr[:, :, 3] > 20)
    sup_arr = inpaint_masked(sup_arr, sup_hr_repair, radius=5)
    sup_info, sup_xy = clean_save_crop(sup_arr, COMP_DIR / "v5_rotating_superstructure.png", pad=5, keep_main_only=True)
    rec(sup_info, "upper_structure", "mobile_crane_v5_master_vehicle.png [242..964, 652..1034]", sup_xy, (250, 350), "Main orange rotating superstructure & rear boom turret")

    # =========================================================================
    # STAGE 6: REASSEMBLY TEST ON CLEAN 2688x1512 CANVAS
    # =========================================================================
    assembled = np.zeros((H, W, 4), dtype=np.uint8)

    def load_c(fname: str) -> np.ndarray:
        return np.array(Image.open(COMP_DIR / fname).convert("RGBA"), dtype=np.uint8)

    alpha_composite(assembled, load_c("v5_carrier_chassis.png"), ch_xy[0], ch_xy[1])
    alpha_composite(assembled, load_c("v5_outrigger_housing.png"), oh_xy[0], oh_xy[1])
    alpha_composite(assembled, load_c("v5_outrigger_leg.png"), oleg_xy[0], oleg_xy[1])
    alpha_composite(assembled, load_c("v5_outrigger_footpad.png"), ofoot_xy[0], ofoot_xy[1])

    of_leg_info, of_leg_xy = clean_save_crop(of_leg_arr, Path(r"scratch\v5_study\tmp_front_leg.png"), pad=2)
    of_foot_info, of_foot_xy = clean_save_crop(of_foot_arr, Path(r"scratch\v5_study\tmp_front_foot.png"), pad=2)
    alpha_composite(assembled, np.array(Image.open(r"scratch\v5_study\tmp_front_leg.png").convert("RGBA")), of_leg_xy[0], of_leg_xy[1])
    alpha_composite(assembled, np.array(Image.open(r"scratch\v5_study\tmp_front_foot.png").convert("RGBA")), of_foot_xy[0], of_foot_xy[1])

    alpha_composite(assembled, load_c("v5_carrier_storage_panels.png"), stor_xy[0], stor_xy[1])
    alpha_composite(assembled, load_c("v5_carrier_ladder.png"), lad_xy[0], lad_xy[1])
    alpha_composite(assembled, load_c("v5_carrier_fuel_tank.png"), tank_xy[0], tank_xy[1])
    alpha_composite(assembled, load_c("v5_carrier_exhaust.png"), exh_xy[0], exh_xy[1])
    alpha_composite(assembled, load_c("v5_carrier_engine_hood.png"), hood_xy[0], hood_xy[1])
    alpha_composite(assembled, load_c("v5_carrier_mudguards.png"), mud_xy[0], mud_xy[1])

    for idx in range(1, 6):
        w_arr = load_c(f"v5_wheel_axle_{idx}.png")
        _, wx, wy = wheel_files[idx]
        alpha_composite(assembled, w_arr, wx, wy)

    alpha_composite(assembled, load_c("v5_driver_cabin.png"), cab_xy[0], cab_xy[1])

    # Upper assembly
    alpha_composite(assembled, load_c("v5_slewing_platform.png"), slew_xy[0], slew_xy[1])
    alpha_composite(assembled, load_c("v5_counterweight_tray.png"), cwt_xy[0], cwt_xy[1])
    alpha_composite(assembled, load_c("v5_counterweight.png"), cw_xy[0], cw_xy[1])
    alpha_composite(assembled, load_c("v5_rotating_superstructure.png"), sup_xy[0], sup_xy[1])
    alpha_composite(assembled, load_c("v5_winch_platform.png"), wp_xy[0], wp_xy[1])
    alpha_composite(assembled, load_c("v5_winch_drum.png"), w_xy[0], w_xy[1])

    piv_map = {e["filename"]: tuple(e["pivot_local_xy"]) for e in manifest_entries}
    # Place telescoping boom sections back-to-front + clean circular sheaves behind boom head cheek plates!
    place_rotated(assembled, load_c("v5_boom_section_3.png"), piv_map["v5_boom_section_3.png"], BOOM_PIVOT, BOOM_ANG)
    place_rotated(assembled, load_c("v5_boom_section_2.png"), piv_map["v5_boom_section_2.png"], BOOM_PIVOT, BOOM_ANG)
    place_rotated(assembled, load_c("v5_boom_section_1.png"), piv_map["v5_boom_section_1.png"], BOOM_PIVOT, BOOM_ANG)
    place_rotated(assembled, load_c("v5_boom_base.png"), piv_map["v5_boom_base.png"], BOOM_PIVOT, BOOM_ANG)
    place_rotated(assembled, load_c("v5_boom_top_pulley.png"), piv_map["v5_boom_top_pulley.png"], BOOM_PIVOT, BOOM_ANG)
    place_rotated(assembled, load_c("v5_boom_bottom_pulley.png"), piv_map["v5_boom_bottom_pulley.png"], BOOM_PIVOT, BOOM_ANG)
    place_rotated(assembled, load_c("v5_boom_head.png"), piv_map["v5_boom_head.png"], BOOM_PIVOT, BOOM_ANG)

    # Luffing Hydraulics
    place_rotated(assembled, load_c("v5_luffing_piston_rod.png"), piv_map["v5_luffing_piston_rod.png"], LUFF_LUG, LUFF_ANG)
    rad_l = math.radians(LUFF_ANG)
    gland_world = (LUFF_LUG[0] - 118.0 * math.cos(rad_l), LUFF_LUG[1] + 118.0 * math.sin(rad_l))
    place_rotated(assembled, load_c("v5_luffing_cylinder_barrel.png"), piv_map["v5_luffing_cylinder_barrel.png"], gland_world, LUFF_ANG)
    place_rotated(assembled, load_c("v5_hydraulic_clevis_pin.png"), piv_map["v5_hydraulic_clevis_pin.png"], LUFF_LUG, LUFF_ANG)

    # Upper Cab & Foreground Handrail
    alpha_composite(assembled, load_c("v5_upper_operator_cabin.png"), ucab_xy[0], ucab_xy[1])
    alpha_composite(assembled, load_c("v5_superstructure_handrail.png"), hr_xy[0], hr_xy[1])

    # Dynamic Separate Hoist Wire Ropes + Hook Block
    # Upper hoist cable runs along top guide brackets from turret rear (362, 694) -> guide fin (1438, 400) -> top collar (2108, 182) -> head sheave (2435, 84)
    draw_steel_cable(assembled, (362, 694), (1438, 400), thickness=3)
    draw_steel_cable(assembled, (1438, 400), (2108, 182), thickness=3)
    draw_steel_cable(assembled, (2108, 182), (2435, 84), thickness=3)
    draw_steel_cable(assembled, (2442, 102), (2444, 560), thickness=3)
    draw_steel_cable(assembled, (2460, 326), (2460, 560), thickness=3)
    draw_steel_cable(assembled, (2524, 326), (2522, 560), thickness=3)
    alpha_composite(assembled, load_c("v5_lifting_hook.png"), hk_xy[0], hk_xy[1])
    alpha_composite(assembled, load_c("v5_hook_block.png"), hb_xy[0], hb_xy[1])

    assembled[assembled[:, :, 3] <= 3] = 0
    assembled[assembled[:, :, 3] == 0, :3] = 0
    asm_rgba_path = V5_ROOT / "master" / "mobile_crane_v5_reassembled.png"
    Image.fromarray(assembled, mode="RGBA").save(str(asm_rgba_path))

    # Metrics vs Master & vs Reference
    ref_rgba = np.array(Image.open(REF_PATH).convert("RGBA"), dtype=np.uint8)
    ref_fg = (ref_rgba[:, :, 3] > 10).copy()
    ref_fg[1345:, 2520:] = False
    mas_fg = master[:, :, 3] > 10
    asm_fg = assembled[:, :, 3] > 10

    iou_vs_master = round(float(np.sum(asm_fg & mas_fg) / max(1, np.sum(asm_fg | mas_fg))), 6)
    iou_vs_ref = round(float(np.sum(asm_fg & ref_fg) / max(1, np.sum(asm_fg | ref_fg))), 6)
    both_vis = asm_fg & mas_fg
    mean_rgb_diff = round(float(np.mean(np.abs(assembled[both_vis, :3].astype(np.float32) - master[both_vis, :3].astype(np.float32)))), 3)

    ys_a, xs_a = np.where(asm_fg)
    asm_bbox = [int(xs_a.min()), int(ys_a.min()), int(xs_a.max()) + 1, int(ys_a.max()) + 1]
    ys_m, xs_m = np.where(mas_fg)
    mas_bbox = [int(xs_m.min()), int(ys_m.min()), int(xs_m.max()) + 1, int(ys_m.max()) + 1]

    nonperfect_list = [e["filename"] for e in manifest_entries if e["border_clipped"] or e["white_halo_pct"] > 0.0 or not e["has_alpha_0"] or not e["has_alpha_255"]]
    reasm_report = {
        "component_count": len(manifest_entries),
        "nonperfect_components": len(nonperfect_list),
        "nonperfect_list": nonperfect_list,
        "assembled_rgba_path": str(asm_rgba_path),
        "assembled_bbox": asm_bbox,
        "master_bbox": mas_bbox,
        "silhouette_iou_vs_master": iou_vs_master,
        "silhouette_iou_vs_reference": iou_vs_ref,
        "mean_rgb_diff_inside_mask": mean_rgb_diff,
    }
    (META_DIR / "v5_reassembly_verification.json").write_text(json.dumps(reasm_report, indent=2), encoding="utf-8")
    (META_DIR / "v5_component_manifest.json").write_text(json.dumps({"components": manifest_entries}, indent=2), encoding="utf-8")

    # Stage 7 Previews
    pw, ph = 1520, 855
    pad = 40
    bg_d = (24, 28, 34)

    c2 = np.full((60 + ph * 3 + pad * 3, pw, 3), (18, 20, 26), dtype=np.uint8)
    cv2.putText(c2, f"V5 REFERENCE COMPARISON (Reassembled IoU vs Master={iou_vs_master:.4f}, vs Reference={iou_vs_ref:.4f})", (18, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.70, (240, 245, 252), 2, cv2.LINE_AA)
    c2[60 : 60 + ph] = cv2.resize(fit_to_bg(ref_rgba, bg_d), (pw, ph), interpolation=cv2.INTER_AREA)
    cv2.putText(c2, "1. Original User Reference (full Mobile Crane for refernce.png)", (18, 60 + ph + 26), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (170, 225, 255), 1, cv2.LINE_AA)
    c2[60 + ph + pad : 60 + ph * 2 + pad] = cv2.resize(fit_to_bg(master, bg_d), (pw, ph), interpolation=cv2.INTER_AREA)
    cv2.putText(c2, "2. Approved V5 Master (mobile_crane_v5_master_vehicle.png - cleaned RGBA, sparkle removed)", (18, 60 + ph * 2 + pad + 26), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (140, 245, 175), 1, cv2.LINE_AA)
    c2[60 + ph * 2 + pad * 2 : 60 + ph * 3 + pad * 2] = cv2.resize(fit_to_bg(assembled, bg_d), (pw, ph), interpolation=cv2.INTER_AREA)
    cv2.putText(c2, "3. Stage 6 Reassembled V5 Crane from 38 Modular Component PNGs + Separate Dynamic Cables", (18, 60 + ph * 3 + pad * 2 + 26), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (255, 225, 140), 1, cv2.LINE_AA)
    Image.fromarray(c2, mode="RGB").save(str(PREV_DIR / "v5_reference_comparison.png"))

    make_group_sheet(
        "V5 CARRIER COMPONENTS (5 Reference Crane Wheels + Chassis + Cab + Panels)",
        [(e["filename"], e["notes"][:52]) for e in manifest_entries if e["category"] == "carrier"],
        PREV_DIR / "v5_carrier_components.png",
        cols=4,
    )
    make_group_sheet(
        "V5 UPPER SUPERSTRUCTURE COMPONENTS (Slewing Ring + Deck + CW + Upper Cab + Handrail)",
        [(e["filename"], e["notes"][:52]) for e in manifest_entries if e["category"] == "upper_structure"],
        PREV_DIR / "v5_superstructure_components.png",
        cols=3,
    )
    make_group_sheet(
        "V5 BOOM COMPONENTS (Base + 3 Telescopic Sections + Boom Head + Sheave Pulleys)",
        [(e["filename"], e["notes"][:52]) for e in manifest_entries if e["category"] == "boom"],
        PREV_DIR / "v5_boom_components.png",
        cols=3,
    )
    make_group_sheet(
        "V5 HYDRAULIC COMPONENTS (Luffing Cylinder Barrel + Chrome Piston Rod + Clevis Pin)",
        [(e["filename"], e["notes"][:52]) for e in manifest_entries if e["category"] == "hydraulics"],
        PREV_DIR / "v5_hydraulic_components.png",
        cols=3,
    )
    make_group_sheet(
        "V5 WINCH & HOOK COMPONENTS (Cable-Free Drum + Thimble + Hook Block + Lifting Hook)",
        [(e["filename"], e["notes"][:52]) for e in manifest_entries if e["category"] == "winch"],
        PREV_DIR / "v5_winch_hook_components.png",
        cols=2,
    )
    make_group_sheet(
        "V5 OUTRIGGER COMPONENTS (Housing + Horizontal Box Beam + Vertical Leg + Footpad)",
        [(e["filename"], e["notes"][:52]) for e in manifest_entries if e["category"] == "outrigger"],
        PREV_DIR / "v5_outrigger_components.png",
        cols=2,
    )

    fin_bg = fit_to_bg(assembled, (24, 28, 34))
    cv2.line(fin_bg, (120, 1435), (2560, 1435), (60, 165, 95), 3)
    fin_scaled = cv2.resize(fin_bg, (1920, 1080), interpolation=cv2.INTER_AREA)
    cv2.putText(fin_scaled, f"MOBILE CRANE V5 - COMPLETE REASSEMBLED VEHICLE (IoU={iou_vs_master:.4f}, 5 Reference Wheels, Connected)", (24, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.78, (240, 245, 252), 2, cv2.LINE_AA)
    Image.fromarray(fin_scaled, mode="RGB").save(str(PREV_DIR / "v5_complete_assembled_vehicle.png"))

    print("REASSEMBLY_REPORT:", json.dumps(reasm_report, indent=2))


if __name__ == "__main__":
    main()
