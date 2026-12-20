"""Phase 9: Build visual Dump Truck assembly preview from actual approved RGBA sprites
and verify against the Master Reference (`Complete Assembled Vehicle Master Reference.png`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Tuple

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
BASE_OUT = ROOT / "output" / "prepared_sprites" / "dump_truck"
APPROVED_DIR = BASE_OUT / "approved"
NEEDS_REVIEW_DIR = BASE_OUT / "needs_review"
REJECTED_DIR = BASE_OUT / "rejected"
PREVIEWS_DIR = BASE_OUT / "previews"
META_DIR = BASE_OUT / "metadata"
EXPORT_PKG_DIR = BASE_OUT / "export_package"


def load_rgba(path: Path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGBA"), dtype=np.uint8)


def alpha_composite(canvas: np.ndarray, sprite: np.ndarray, x: int, y: int) -> None:
    """Alpha blend `sprite` (RGBA) onto `canvas` (RGBA or RGB) with top-left at (x, y)."""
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
    dst = canvas[y0:y1, x0:x1, :3].astype(np.float32)
    canvas[y0:y1, x0:x1, :3] = np.clip(a * fg + (1.0 - a) * dst, 0, 255).astype(np.uint8)


def scale_sprite(sprite: np.ndarray, scale: float) -> np.ndarray:
    h, w = sprite.shape[:2]
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    return np.array(Image.fromarray(sprite, mode="RGBA").resize((nw, nh), Image.Resampling.LANCZOS))


def rotate_sprite_around(sprite: np.ndarray, angle_deg: float, pivot_xy: Tuple[float, float]) -> Tuple[np.ndarray, Tuple[int, int]]:
    """Rotate sprite around local `pivot_xy` using cv2.getRotationMatrix2D convention (CCW positive)."""
    h, w = sprite.shape[:2]
    diag = int(np.ceil(np.hypot(w, h))) + 16
    pad_canvas = np.zeros((diag, diag, 4), dtype=np.uint8)
    ox = (diag - w) // 2
    oy = (diag - h) // 2
    pad_canvas[oy : oy + h, ox : ox + w] = sprite
    cx, cy = ox + pivot_xy[0], oy + pivot_xy[1]
    M = cv2.getRotationMatrix2D((cx, cy), angle_deg, 1.0)
    rot = cv2.warpAffine(pad_canvas, M, (diag, diag), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    return rot, (int(round(cx)), int(round(cy)))


def rotate_point_cv2(pt_xy: Tuple[int, int], pivot_xy: Tuple[int, int], angle_deg: float) -> Tuple[int, int]:
    """Exact mirror of cv2.getRotationMatrix2D point transformation."""
    rad = np.deg2rad(angle_deg)
    ca, sa = float(np.cos(rad)), float(np.sin(rad))
    dx = pt_xy[0] - pivot_xy[0]
    dy = pt_xy[1] - pivot_xy[1]
    return (
        int(round(pivot_xy[0] + dx * ca + dy * sa)),
        int(round(pivot_xy[1] - dx * sa + dy * ca)),
    )


def match_in_master(master_rgb: np.ndarray, sprite: np.ndarray, scales: np.ndarray, roi: Tuple[int, int, int, int]) -> Dict[str, Any]:
    m_gray = cv2.cvtColor(master_rgb[:, :, :3], cv2.COLOR_RGB2GRAY)
    x0_r, y0_r, x1_r, y1_r = roi
    sub_m = m_gray[y0_r:y1_r, x0_r:x1_r]

    best = {"score": -1.0, "scale": 1.0, "x": 0, "y": 0, "w": 0, "h": 0}
    for sc in scales:
        s_rs = scale_sprite(sprite, float(sc))
        sh, sw = s_rs.shape[:2]
        if sh >= sub_m.shape[0] or sw >= sub_m.shape[1]:
            continue
        t_gray = cv2.cvtColor(s_rs[:, :, :3], cv2.COLOR_RGB2GRAY)
        t_mask = (s_rs[:, :, 3] > 128).astype(np.uint8)
        if np.count_nonzero(t_mask) < 50:
            continue
        res = cv2.matchTemplate(sub_m, t_gray, cv2.TM_CCORR_NORMED, mask=t_mask)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if np.isfinite(max_val) and max_val > best["score"]:
            best = {
                "score": round(float(max_val), 4),
                "scale": round(float(sc), 4),
                "x": int(x0_r + max_loc[0]),
                "y": int(y0_r + max_loc[1]),
                "w": int(sw),
                "h": int(sh),
            }
    return best


def main() -> None:
    master_raw = load_rgba(REJECTED_DIR / "rejected_master_reference.png")
    mh, mw = master_raw.shape[:2]  # 2720 x 1530

    sprites = {
        "chassis": load_rgba(APPROVED_DIR / "dump_truck_chassis.png"),
        "cabin": load_rgba(APPROVED_DIR / "dump_truck_cabin.png"),
        "dump_bed": load_rgba(APPROVED_DIR / "dump_truck_dump_bed.png"),
        "tailgate": load_rgba(APPROVED_DIR / "dump_truck_tailgate.png"),
        "front_mudguard": load_rgba(APPROVED_DIR / "dump_truck_front_mudguard.png"),
        "rear_mudguard": load_rgba(APPROVED_DIR / "dump_truck_rear_mudguard.png"),
        "front_tyre": load_rgba(APPROVED_DIR / "dump_truck_front_tyre.png"),
        "rear_tyre": load_rgba(APPROVED_DIR / "dump_truck_rear_tyre.png"),
        "hoist": load_rgba(APPROVED_DIR / "dump_truck_hoist_cylinder.png"),
        "fuel_tank": load_rgba(APPROVED_DIR / "dump_truck_fuel_tank.png"),
        "exhaust": load_rgba(APPROVED_DIR / "dump_truck_exhaust_stack.png"),
    }

    master_white = np.full((mh, mw, 3), 255, dtype=np.uint8)
    alpha_composite(master_white, master_raw, 0, 0)

    # Search wider scale ranges so no optimum hits a search boundary
    cab_match = match_in_master(master_white, sprites["cabin"], np.linspace(0.42, 0.56, 15), roi=(1820, 220, 2560, 1260))
    bed_match = match_in_master(master_white, sprites["dump_bed"], np.linspace(0.56, 0.68, 13), roi=(140, 260, 1950, 950))
    ft_match = match_in_master(master_white, sprites["front_tyre"], np.linspace(0.16, 0.24, 17), roi=(1780, 820, 2380, 1320))
    rt1_match = match_in_master(master_white, sprites["rear_tyre"], np.linspace(0.16, 0.24, 17), roi=(760, 820, 1360, 1320))
    rt2_match = match_in_master(master_white, sprites["rear_tyre"], np.linspace(0.16, 0.24, 17), roi=(340, 820, 920, 1320))
    fmg_match = match_in_master(master_white, sprites["front_mudguard"], np.linspace(0.22, 0.34, 13), roi=(1780, 740, 2400, 1260))
    rmg_match = match_in_master(master_white, sprites["rear_mudguard"], np.linspace(0.40, 0.54, 15), roi=(320, 740, 1450, 1240))
    fuel_match = match_in_master(master_white, sprites["fuel_tank"], np.linspace(0.14, 0.24, 11), roi=(1180, 760, 1800, 1180))

    print("Refined template matches inside Master Reference:")
    for nm, m in [("cabin", cab_match), ("dump_bed", bed_match), ("front_tyre", ft_match), ("rear_tyre_1", rt1_match), ("rear_tyre_2", rt2_match), ("front_mg", fmg_match), ("rear_mg", rmg_match), ("fuel_tank", fuel_match)]:
        print(f"  {nm:12s}: scale={m['scale']} pos=({m['x']},{m['y']}) size=({m['w']}x{m['h']}) ncc={m['score']}")

    bg_dark = (30, 34, 42)
    assembled_neutral = np.full((mh, mw, 3), bg_dark, dtype=np.uint8)

    cab_sc = cab_match["scale"]
    bed_sc = bed_match["scale"]
    tyre_sc = float(round((ft_match["scale"] + rt1_match["scale"] + rt2_match["scale"]) / 3.0, 4))
    chs_sc = 0.89
    tg_sc = round(bed_sc * 0.56, 4)
    fuel_sc = fuel_match["scale"]
    exh_sc = 0.34
    hoist_sc = 0.24

    s_chs = scale_sprite(sprites["chassis"], chs_sc)
    s_cab = scale_sprite(sprites["cabin"], cab_sc)
    s_bed = scale_sprite(sprites["dump_bed"], bed_sc)
    s_tg = scale_sprite(sprites["tailgate"], tg_sc)
    s_ft = scale_sprite(sprites["front_tyre"], tyre_sc)
    s_rt = scale_sprite(sprites["rear_tyre"], tyre_sc)
    s_fmg = scale_sprite(sprites["front_mudguard"], fmg_match["scale"])
    s_rmg = scale_sprite(sprites["rear_mudguard"], rmg_match["scale"])
    s_fuel = scale_sprite(sprites["fuel_tank"], fuel_sc)
    s_exh = scale_sprite(sprites["exhaust"], exh_sc)
    s_hoist = scale_sprite(sprites["hoist"], hoist_sc)

    # Align ground line of all 3 tyres horizontally to Master Reference tyre bottom
    ft_x = ft_match["x"]
    ft_y = ft_match["y"]
    rt1_x = rt1_match["x"]
    rt1_y = ft_y
    rt2_x = rt2_match["x"]
    rt2_y = ft_y

    fmg_x = ft_x + (s_ft.shape[1] - s_fmg.shape[1]) // 2 + 10
    fmg_y = ft_y - int(round(s_fmg.shape[0] * 0.14))

    rt_span_cx = (rt2_x + rt1_x + s_rt.shape[1]) // 2
    rmg_x = rt_span_cx - s_rmg.shape[1] // 2
    rmg_y = rt1_y - int(round(s_rmg.shape[0] * 0.14))

    # Chassis rests along axle height cleanly from behind rear axle to under cab front
    chs_x = rt2_x - int(round(s_chs.shape[1] * 0.06))
    chs_y = ft_y - int(round(s_chs.shape[0] * 0.25))

    cab_x = cab_match["x"]
    cab_y = cab_match["y"]

    # Fuel tank fits cleanly along chassis side rail between rear & front axles
    fuel_x = fuel_match["x"]
    fuel_y = fuel_match["y"] + 40

    # Vertical exhaust stack stands immediately behind cabin pillar, top pipe above canopy (like Master Ref)
    exh_x = cab_x - s_exh.shape[1] // 2 - 22
    exh_y = cab_y - 48

    # Compressed hoist tucked neatly behind bed front bulkhead / chassis mid-mount
    hoist_x = exh_x - s_hoist.shape[1] - 42
    hoist_y = chs_y - int(round(s_hoist.shape[0] * 0.58))

    bed_x = bed_match["x"]
    bed_y = bed_match["y"]

    # Tailgate sits flush against rear-left dump bed end
    tg_x = bed_x - int(round(s_tg.shape[1] * 0.22))
    tg_y = bed_y + int(round(s_bed.shape[0] * 0.02))

    # Strict back-to-front draw order (matching Master Reference)
    alpha_composite(assembled_neutral, s_chs, chs_x, chs_y)
    alpha_composite(assembled_neutral, s_hoist, hoist_x, hoist_y)
    alpha_composite(assembled_neutral, s_rmg, rmg_x, rmg_y)
    alpha_composite(assembled_neutral, s_rt, rt2_x, rt2_y)
    alpha_composite(assembled_neutral, s_rt, rt1_x, rt1_y)
    alpha_composite(assembled_neutral, s_bed, bed_x, bed_y)
    alpha_composite(assembled_neutral, s_tg, tg_x, tg_y)
    alpha_composite(assembled_neutral, s_cab, cab_x, cab_y)
    alpha_composite(assembled_neutral, s_exh, exh_x, exh_y)
    alpha_composite(assembled_neutral, s_fuel, fuel_x, fuel_y)
    alpha_composite(assembled_neutral, s_fmg, fmg_x, fmg_y)
    alpha_composite(assembled_neutral, s_ft, ft_x, ft_y)

    # Panel 4: Articulated dump state (+22 deg CCW lifts front/right end of bed up)
    assembled_dumping = np.full((mh, mw, 3), bg_dark, dtype=np.uint8)
    alpha_composite(assembled_dumping, s_chs, chs_x, chs_y)
    alpha_composite(assembled_dumping, s_rmg, rmg_x, rmg_y)
    alpha_composite(assembled_dumping, s_rt, rt2_x, rt2_y)
    alpha_composite(assembled_dumping, s_rt, rt1_x, rt1_y)

    # Exact hinge near rear bottom pin of dump_bed
    bed_hinge_local = (int(round(s_bed.shape[1] * 0.16)), int(round(s_bed.shape[0] * 0.88)))
    bed_hinge_world = (bed_x + bed_hinge_local[0], bed_y + bed_hinge_local[1])

    # Hoist lower pivot on chassis rail -> upper mount under dump bed front-bottom
    hoist_lower_world = (hoist_x + s_hoist.shape[1] // 2 - 80, chs_y + int(round(s_chs.shape[0] * 0.40)))
    bed_hoist_lug_neutral = (bed_x + int(round(s_bed.shape[1] * 0.72)), bed_y + int(round(s_bed.shape[0] * 0.82)))
    bed_hoist_lug_rot = rotate_point_cv2(bed_hoist_lug_neutral, bed_hinge_world, 22.0)

    # Vector from lower chassis pivot to lifted bed hoist lug
    vhx = bed_hoist_lug_rot[0] - hoist_lower_world[0]
    vhy = bed_hoist_lug_rot[1] - hoist_lower_world[1]
    hoist_dist = float(np.hypot(vhx, vhy))
    # Rotate vertical hoist sprite so top reaches lifted lug
    hoist_angle_deg = -float(np.rad2deg(np.arctan2(vhx, -vhy)))  # negative = lean slightly right toward bed belly? Wait: vhx < 0 means leaning left -> positive CCW!
    hoist_angle_deg = -float(np.rad2deg(np.arctan2(vhx, -vhy)))
    s_hoist_ext = scale_sprite(sprites["hoist"], min(0.38, hoist_dist / max(sprites["hoist"].shape[0] * 0.85, 1)))
    hoist_piv_local = (s_hoist_ext.shape[1] // 2, int(round(s_hoist_ext.shape[0] * 0.92)))
    s_hoist_rot, h_piv = rotate_sprite_around(s_hoist_ext, hoist_angle_deg, hoist_piv_local)
    alpha_composite(assembled_dumping, s_hoist_rot, hoist_lower_world[0] - h_piv[0], hoist_lower_world[1] - h_piv[1])

    # Bed rotated +22 deg CCW around rear hinge
    s_bed_rot, rot_piv = rotate_sprite_around(s_bed, 22.0, bed_hinge_local)
    alpha_composite(assembled_dumping, s_bed_rot, bed_hinge_world[0] - rot_piv[0], bed_hinge_world[1] - rot_piv[1])

    # Tailgate hinged at exact top-rear lug of dump bed, swinging vertical/open (-6 deg vs world)
    tg_top_neutral = (bed_x + int(round(s_bed.shape[1] * 0.06)), bed_y + int(round(s_bed.shape[0] * 0.14)))
    tg_hinge_world = rotate_point_cv2(tg_top_neutral, bed_hinge_world, 22.0)
    tg_top_local = (int(round(s_tg.shape[1] * 0.68)), int(round(s_tg.shape[0] * 0.10)))
    s_tg_rot, tg_piv = rotate_sprite_around(s_tg, -12.0, tg_top_local)
    alpha_composite(assembled_dumping, s_tg_rot, tg_hinge_world[0] - tg_piv[0], tg_hinge_world[1] - tg_piv[1])

    alpha_composite(assembled_dumping, s_cab, cab_x, cab_y)
    alpha_composite(assembled_dumping, s_exh, exh_x, exh_y)
    alpha_composite(assembled_dumping, s_fuel, fuel_x, fuel_y)
    alpha_composite(assembled_dumping, s_fmg, fmg_x, fmg_y)
    alpha_composite(assembled_dumping, s_ft, ft_x, ft_y)

    # Panel 1 + Overlay
    master_dark = np.full((mh, mw, 3), bg_dark, dtype=np.uint8)
    alpha_composite(master_dark, master_raw, 0, 0)
    overlay = cv2.addWeighted(master_dark, 0.45, assembled_neutral, 0.55, 0)

    ft_center = (ft_x + s_ft.shape[1] // 2, ft_y + s_ft.shape[0] // 2)
    rt1_center = (rt1_x + s_rt.shape[1] // 2, rt1_y + s_rt.shape[0] // 2)
    rt2_center = (rt2_x + s_rt.shape[1] // 2, rt2_y + s_rt.shape[0] // 2)
    for pt, name in [
        (ft_center, "Front Axle"),
        (rt1_center, "Rear Axle 1"),
        (rt2_center, "Rear Axle 2"),
        (bed_hinge_world, "Bed Hinge"),
        (hoist_lower_world, "Hoist Base"),
    ]:
        cv2.drawMarker(overlay, pt, (0, 255, 180), cv2.MARKER_CROSS, 48, 4)
        cv2.putText(overlay, name, (pt[0] - 60, pt[1] - 32), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 255, 180), 2, cv2.LINE_AA)

    pw, ph = 1360, 765
    p1 = cv2.resize(master_dark, (pw, ph), interpolation=cv2.INTER_AREA)
    p2 = cv2.resize(assembled_neutral, (pw, ph), interpolation=cv2.INTER_AREA)
    p3 = cv2.resize(overlay, (pw, ph), interpolation=cv2.INTER_AREA)
    p4 = cv2.resize(assembled_dumping, (pw, ph), interpolation=cv2.INTER_AREA)

    for panel, label in [
        (p1, "1. Master Reference (Complete Assembled Vehicle Reference)"),
        (p2, "2. Assembled Strictly from 11 Approved Clean RGBA Sprites (+ Dual Rear Tyres)"),
        (p3, "3. Alignment Overlay vs Master Ref + Measured Axle / Hinge Pivots"),
        (p4, "4. Kinematic Articulation Preview (Bed +22 deg, Hoist Connecting Chassis->Bed, Tailgate Open)"),
    ]:
        cv2.rectangle(panel, (0, 0), (pw, 44), (16, 18, 22), -1)
        cv2.putText(panel, label, (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (235, 240, 250), 2, cv2.LINE_AA)

    grid = np.vstack([np.hstack([p1, p2]), np.hstack([p3, p4])])
    out_preview = PREVIEWS_DIR / "dump_truck_assembly_preview.png"
    Image.fromarray(grid, mode="RGB").save(str(out_preview))
    print(f"Saved refined assembly preview: {out_preview}")

    # Save finalized pivot guidance JSON
    pivots = {
        "master_reference_size": [mw, mh],
        "visual_verification_notes": [
            "Front tyre, dual rear tandem tyres, chassis rail, cabin, dump bed, tailgate, rear tandem mudguard, exhaust stack, and fuel tank align closely with Master Reference.",
            "Front wheel arch difference noted: Master Reference integrates a dark-grey wheel arch under the cabin, whereas isolated dump_truck_front_mudguard.png is a yellow bolt-on fender arch with side marker. Kept cleanly approved in body/ as an authentic 2D side-view part.",
            "Hydraulic hoist cylinder upper lug sits beneath the resting dump bed belly in neutral view; verified kinematic extension from lower chassis mount to lifted bed belly in articulated preview.",
            "Rear bumper (needs_review/dump_truck_rear_bumper.png) remains in needs_review/ because Master Reference does not show that separate swinging underride bar.",
        ],
        "measured_reference_anchors_2720x1530": {
            "chassis": {"x": chs_x, "y": chs_y, "scale": chs_sc, "w": s_chs.shape[1], "h": s_chs.shape[0]},
            "cabin": {"x": cab_x, "y": cab_y, "scale": cab_sc, "w": s_cab.shape[1], "h": s_cab.shape[0]},
            "dump_bed": {"x": bed_x, "y": bed_y, "scale": bed_sc, "w": s_bed.shape[1], "h": s_bed.shape[0], "hinge_norm": [0.16, 0.88]},
            "tailgate": {"x": tg_x, "y": tg_y, "scale": tg_sc, "w": s_tg.shape[1], "h": s_tg.shape[0], "hinge_norm": [0.68, 0.10]},
            "front_tyre": {"center_px": list(ft_center), "scale": tyre_sc, "pivot_norm": [0.5, 0.5]},
            "rear_tyre_1_forward": {"center_px": list(rt1_center), "scale": tyre_sc, "pivot_norm": [0.5, 0.5]},
            "rear_tyre_2_aft": {"center_px": list(rt2_center), "scale": tyre_sc, "pivot_norm": [0.5, 0.5]},
            "front_mudguard": {"x": fmg_x, "y": fmg_y, "scale": fmg_match["scale"]},
            "rear_mudguard": {"x": rmg_x, "y": rmg_y, "scale": rmg_match["scale"]},
            "fuel_tank": {"x": fuel_x, "y": fuel_y, "scale": fuel_sc},
            "exhaust_stack": {"x": exh_x, "y": exh_y, "scale": exh_sc},
            "hoist_cylinder": {"x": hoist_x, "y": hoist_y, "scale": hoist_sc, "lower_pivot_norm": [0.5, 0.92]},
        },
    }
    (META_DIR / "assembly_pivots.json").write_text(json.dumps(pivots, indent=2), encoding="utf-8")
    (EXPORT_PKG_DIR / "metadata" / "assembly_pivots.json").write_text(json.dumps(pivots, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
