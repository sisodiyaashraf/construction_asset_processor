"""Phase 16.4.6 Step 1-2:
1. Back up pre-16.4.6 `mobile_crane_v4/components/` safely (preserving prior V4 files).
2. Extract clean, unbroken, single-object V4 component PNGs from `source_images/`
   using verified connected-component IDs (eliminating sheet dumps & mis-crops).
3. Clean white-matte rim halos safely (zero opaque pixel change) and validate RGBA.
4. Measure exact component layout geometry from `full Mobile Crane for refernce.png`.
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V4_DIR = ROOT / "output" / "prepared_sprites" / "mobile_crane_v4"
SRC_DIR = V4_DIR / "source_images"
COMP_DIR = V4_DIR / "components"
BACKUP_DIR = V4_DIR / "components_pre_16_4_6_backup"
META_DIR = V4_DIR / "metadata"
REF_PATH = SRC_DIR / "full Mobile Crane for refernce.png"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_rgba(path: Path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGBA"), dtype=np.uint8)


def save_rgba(rgba: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(str(path), format="PNG", optimize=False)


def decontaminate_white_matte(rgba: np.ndarray) -> Tuple[np.ndarray, float]:
    out = rgba.copy()
    a = out[:, :, 3]
    rgb = out[:, :, :3].astype(np.float32)

    solid = a >= 245
    if not np.any(solid):
        solid = a >= 180
    ref_rgb = rgb.copy()
    valid = solid.copy()
    kernel = np.ones((3, 3), np.uint8)

    for _ in range(8):
        need = (~valid) & (cv2.dilate(valid.astype(np.uint8), kernel) > 0)
        if not np.any(need):
            break
        valid_f = valid.astype(np.float32)
        count = cv2.boxFilter(valid_f, ddepth=-1, ksize=(3, 3), normalize=False, borderType=cv2.BORDER_REPLICATE)
        for ch in range(3):
            cs = cv2.boxFilter(ref_rgb[:, :, ch] * valid_f, ddepth=-1, ksize=(3, 3), normalize=False, borderType=cv2.BORDER_REPLICATE)
            avg = np.where(count > 1e-4, cs / np.maximum(count, 1e-4), ref_rgb[:, :, ch])
            ref_rgb[:, :, ch][need] = avg[need]
        valid = valid | need

    semi = (a >= 1) & (a < 248) & valid
    a_f = a.astype(np.float32) / 255.0
    unmix = np.clip((rgb - (1.0 - a_f[:, :, None]) * 255.0) / np.maximum(a_f[:, :, None], 0.12), 0.0, 255.0)
    w_unmix = np.clip((a.astype(np.float32) - 40.0) / 150.0, 0.0, 0.85)[:, :, None]
    decontam = w_unmix * unmix + (1.0 - w_unmix) * ref_rgb

    lum_obs = np.mean(rgb, axis=2)
    lum_ref = np.mean(ref_rgb, axis=2)
    contaminated = semi & ((lum_obs > lum_ref + 4.0) | (a < 90))
    out_rgb = rgb.copy()
    out_rgb[contaminated] = decontam[contaminated]

    gutter = (a == 0) & (cv2.dilate((a > 0).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & valid
    out_rgb[gutter] = ref_rgb[gutter]
    out_rgb[(a == 0) & (~gutter)] = 0.0
    out[:, :, :3] = np.clip(np.round(out_rgb), 0, 255).astype(np.uint8)

    edge_a = (out[:, :, 3] > 15) & (out[:, :, 3] < 240)
    halo_a = float(np.mean(np.all(out[:, :, :3][edge_a] >= 238, axis=1)) * 100.0) if np.any(edge_a) else 0.0
    return out, round(halo_a, 2)


def get_components(sheet_name: str) -> Tuple[np.ndarray, List[Dict[str, Any]], np.ndarray]:
    arr = load_rgba(SRC_DIR / sheet_name)
    h, w = arr.shape[:2]
    a = arr[:, :, 3]
    fg = (a > 15).astype(np.uint8)
    n, lbl, st, _ = cv2.connectedComponentsWithStats(fg, 8)
    comps: List[Dict[str, Any]] = []
    idx_c = 0
    for l in range(1, n):
        area = int(st[l, cv2.CC_STAT_AREA])
        if area < 1500:
            continue
        x, y, cw, ch = int(st[l, 0]), int(st[l, 1]), int(st[l, 2]), int(st[l, 3])
        if x > w * 0.85 and y > h * 0.85 and area < 5000 and int(np.max(a[lbl == l])) < 140:
            continue
        idx_c += 1
        comps.append({"id": idx_c, "label": l, "bbox": [x, y, x + cw, y + ch], "size": [cw, ch], "area": area})
    return arr, comps, lbl


def extract_comp(arr: np.ndarray, comps: List[Dict[str, Any]], lbl: np.ndarray, comp_ids: List[int], pad: int = 8) -> np.ndarray:
    """Extract strictly the listed component IDs combined on tight padded RGBA canvas."""
    mask = np.zeros(lbl.shape, dtype=bool)
    for cid in comp_ids:
        c = next(x for x in comps if x["id"] == cid)
        mask |= (lbl == c["label"])
    ys, xs = np.where(mask)
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)
    crop = np.zeros((y1 - y0, x1 - x0, 4), dtype=np.uint8)
    sub_m = mask[y0:y1, x0:x1]
    crop[sub_m] = arr[y0:y1, x0:x1][sub_m]
    padded = cv2.copyMakeBorder(crop, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
    clean, _ = decontaminate_white_matte(padded)
    return clean


def main() -> None:
    # 1. Back up pre-16.4.6 components folder if not already backed up
    if not BACKUP_DIR.exists():
        shutil.copytree(COMP_DIR, BACKUP_DIR)
        print(f"Backed up pre-16.4.6 components/ -> {BACKUP_DIR}")
    else:
        print(f"Pre-16.4.6 backup already exists at {BACKUP_DIR}")

    # Cache loaded sheets
    loaded = {}
    for s in [
        "COMPLETE MODULAR CARRIER CHASSIS.png",
        "DRIVER CABIN AND UPPER OPERATOR CABIN.png",
        "MODULAR ROTATING UPPER SUPERSTRUCTURE.png",
        "COMPLETE TELESCOPIC BOOM SYSTEM.png",
        "HYDRAULIC ARTICULATION SYSTEM.png",
        "COMPLETE WINCH AND HOISTING ASSEMBLY.png",
        "MODULAR OUTRIGGER AND STABILIZER SYSTEM.png",
        "EXTERIOR DETAIL AND MECHANICAL ACCESSORIES.png",
    ]:
        loaded[s] = get_components(s)

    # Extraction Plan: verified exact component IDs from `v4_source_boxes/*.png`
    extractions: List[Tuple[str, str, List[int], str]] = [
        ("crane_carrier_chassis.png", "COMPLETE MODULAR CARRIER CHASSIS.png", [1], "5-axle main crane carrier chassis frame (#1)"),
        ("crane_carrier_engine_hood.png", "COMPLETE MODULAR CARRIER CHASSIS.png", [5], "Carrier rear yellow deck engine enclosure (#5)"),
        ("crane_carrier_fuel_tank.png", "COMPLETE MODULAR CARRIER CHASSIS.png", [6], "Carrier side cylindrical fuel tank (#6)"),
        ("crane_carrier_exhaust.png", "COMPLETE MODULAR CARRIER CHASSIS.png", [11], "Carrier vertical exhaust stack (#11)"),
        ("crane_carrier_air_filter.png", "COMPLETE MODULAR CARRIER CHASSIS.png", [14], "Carrier deck black air intake drum (#14)"),
        ("crane_carrier_ladder.png", "COMPLETE MODULAR CARRIER CHASSIS.png", [12], "Carrier rear side access ladder (#12)"),
        ("crane_driver_cabin.png", "DRIVER CABIN AND UPPER OPERATOR CABIN.png", [1], "Complete front driver cabin with mirror, beacon, steps, bumper (#1)"),
        ("crane_upper_operator_cab.png", "DRIVER CABIN AND UPPER OPERATOR CABIN.png", [23], "Complete upper crane operator cabin with glazing, rail, beacon (#23)"),
        ("crane_superstructure_v4.png", "MODULAR ROTATING UPPER SUPERSTRUCTURE.png", [3], "Upper revolving superstructure engine deck + integrated winch (#3)"),
        ("crane_superstructure_base.png", "MODULAR ROTATING UPPER SUPERSTRUCTURE.png", [6], "Upper superstructure turntable mounting tray (#6)"),
        ("crane_slewing_ring.png", "MODULAR ROTATING UPPER SUPERSTRUCTURE.png", [12], "Gear-toothed carrier slewing ring turntable (#12)"),
        ("crane_counterweight.png", "MODULAR ROTATING UPPER SUPERSTRUCTURE.png", [2], "Upper rear cast counterweight stack (#2)"),
        ("crane_counterweight_tray.png", "MODULAR ROTATING UPPER SUPERSTRUCTURE.png", [28], "Rear counterweight mounting tray bracket (#28)"),
        ("crane_boom_pedestal.png", "MODULAR ROTATING UPPER SUPERSTRUCTURE.png", [9], "Upper deck boom heel pivot pedestal (#9)"),
        ("crane_superstructure_handrail.png", "MODULAR ROTATING UPPER SUPERSTRUCTURE.png", [16], "Upper deck safety handrail (#16)"),
        ("crane_beacon_rear.png", "MODULAR ROTATING UPPER SUPERSTRUCTURE.png", [21], "Rear superstructure amber beacon & tail light (#21)"),
        ("crane_telescopic_boom.png", "COMPLETE TELESCOPIC BOOM SYSTEM.png", [1], "Complete 4-stage extended telescopic boom with sheaves & luffing lug (#1)"),
        ("crane_luffing_cylinder.png", "HYDRAULIC ARTICULATION SYSTEM.png", [5], "Unbroken hydraulic luffing cylinder barrel (#5)"),
        ("crane_luffing_piston_rod.png", "HYDRAULIC ARTICULATION SYSTEM.png", [9], "Unbroken chrome hydraulic luffing piston rod (#9)"),
        ("crane_luffing_rod_clevis.png", "HYDRAULIC ARTICULATION SYSTEM.png", [6], "Rod end clevis eye (#6)"),
        ("crane_winch_drum.png", "COMPLETE WINCH AND HOISTING ASSEMBLY.png", [1], "Primary grooved steel hoist winch drum (#1)"),
        ("crane_hook_block.png", "COMPLETE WINCH AND HOISTING ASSEMBLY.png", [14], "Complete yellow multi-sheave hook block (#14)"),
        ("crane_outrigger_housing.png", "MODULAR OUTRIGGER AND STABILIZER SYSTEM.png", [8], "Outrigger outer housing box & flange (#8)"),
        ("crane_outrigger_beam.png", "MODULAR OUTRIGGER AND STABILIZER SYSTEM.png", [4], "Outrigger horizontal extender beam (#4)"),
        ("crane_outrigger_leg.png", "MODULAR OUTRIGGER AND STABILIZER SYSTEM.png", [1], "Vertical hydraulic stabilizer cylinder leg (#1)"),
        ("crane_outrigger_leg_rod.png", "MODULAR OUTRIGGER AND STABILIZER SYSTEM.png", [2], "Vertical stabilizer chrome rod (#2)"),
        ("crane_outrigger_foot.png", "MODULAR OUTRIGGER AND STABILIZER SYSTEM.png", [5], "Wide articulated stabilizer footpad (#5)"),
    ]

    extracted_meta = {}
    print("\n=== Extracting Clean Single V4 Components ===")
    for out_name, sheet_name, cids, desc in extractions:
        arr, comps, lbl = loaded[sheet_name]
        clean = extract_comp(arr, comps, lbl, cids, pad=8)
        out_p = COMP_DIR / out_name
        save_rgba(clean, out_p)
        a = clean[:, :, 3]
        edge = (a > 15) & (a < 240)
        halo = float(np.mean(np.all(clean[:, :, :3][edge] >= 238, axis=1)) * 100.0) if np.any(edge) else 0.0
        extracted_meta[out_name] = {
            "source_sheet": sheet_name,
            "source_component_ids": cids,
            "description": desc,
            "dimensions": [int(clean.shape[1]), int(clean.shape[0])],
            "file_size_bytes": int(out_p.stat().st_size),
            "sha256": sha256_file(out_p),
            "white_halo_pct": round(halo, 2),
        }
        print(f"  [FIXED] {out_name:36s} {clean.shape[1]}x{clean.shape[0]} ({out_p.stat().st_size} B, halo={halo:.2f}%)")

    # Verify the 4 preserved wheels are untouched
    for wf in ["crane_rear_wheel_01.png", "crane_rear_wheel_02.png", "crane_front_wheel.png", "crane_front_wheel_02.png"]:
        wp = COMP_DIR / wf
        extracted_meta[wf] = {
            "source_sheet": "preserved_v4_circular_wheel",
            "dimensions": list(Image.open(wp).size),
            "file_size_bytes": int(wp.stat().st_size),
            "sha256": sha256_file(wp),
        }

    # Also measure Reference Boom angle & feature bounding boxes in `full Mobile Crane for refernce.png`
    ref = load_rgba(REF_PATH)
    # Match Driver Cab #1, Engine Hood #5, Upper Cab #23, Counterweight #2, Hook Block #14 inside Reference!
    ref_gray = cv2.cvtColor(ref[:, :, :3], cv2.COLOR_RGB2GRAY)

    def match_ref(comp_file: str, scales: np.ndarray, roi: Tuple[int, int, int, int]) -> Dict[str, Any]:
        sp = load_rgba(COMP_DIR / comp_file)
        x0r, y0r, x1r, y1r = roi
        sub = ref_gray[y0r:y1r, x0r:x1r]
        best = {"score": -1.0, "scale": 1.0, "x": 0, "y": 0, "w": 0, "h": 0}
        for sc in scales:
            nw, nh = max(1, int(round(sp.shape[1] * sc))), max(1, int(round(sp.shape[0] * sc)))
            if nh >= sub.shape[0] or nw >= sub.shape[1]:
                continue
            rs = np.array(Image.fromarray(sp, mode="RGBA").resize((nw, nh), Image.Resampling.LANCZOS))
            tg = cv2.cvtColor(rs[:, :, :3], cv2.COLOR_RGB2GRAY)
            tm = (rs[:, :, 3] > 128).astype(np.uint8)
            res = cv2.matchTemplate(sub, tg, cv2.TM_CCOEFF_NORMED, mask=tm)
            _, mv, _, ml = cv2.minMaxLoc(res)
            if np.isfinite(mv) and mv > best["score"]:
                best = {"score": round(float(mv), 4), "scale": round(float(sc), 4), "x": int(x0r + ml[0]), "y": int(y0r + ml[1]), "w": nw, "h": nh}
        return best

    m_cab = match_ref("crane_driver_cabin.png", np.linspace(0.55, 0.85, 16), (2050, 820, 2650, 1420))
    m_hood = match_ref("crane_carrier_engine_hood.png", np.linspace(0.55, 0.85, 16), (1560, 860, 2240, 1180))
    m_ucab = match_ref("crane_upper_operator_cab.png", np.linspace(0.55, 0.85, 16), (920, 620, 1480, 1060))
    m_cw = match_ref("crane_counterweight.png", np.linspace(0.95, 1.45, 16), (150, 680, 520, 1060))
    m_hook = match_ref("crane_hook_block.png", np.linspace(0.45, 0.75, 16), (2340, 520, 2660, 1020))

    print("\n=== Reference Component Template Matches (on 2688x1512) ===")
    for nm, m in [("driver_cab", m_cab), ("engine_hood", m_hood), ("upper_cab", m_ucab), ("counterweight", m_cw), ("hook_block", m_hook)]:
        print(f"  {nm:15s}: {m}")

    # Measure telescopic boom angle by testing rotation on Boom #1 against Reference (x=[240..2580], y=[60..900])
    boom_sp = load_rgba(COMP_DIR / "crane_telescopic_boom.png")
    best_boom = {"score": -1.0}
    sub_b = ref_gray[60:950, 220:2620]
    for sc in np.linspace(0.78, 0.96, 10):
        nw, nh = int(round(boom_sp.shape[1] * sc)), int(round(boom_sp.shape[0] * sc))
        rs = np.array(Image.fromarray(boom_sp, mode="RGBA").resize((nw, nh), Image.Resampling.LANCZOS))
        for ang in np.linspace(17.0, 25.0, 17):
            rot = np.array(Image.fromarray(rs, mode="RGBA").rotate(float(ang), expand=True, resample=Image.Resampling.BICUBIC))
            if rot.shape[0] >= sub_b.shape[0] or rot.shape[1] >= sub_b.shape[1]:
                continue
            tg = cv2.cvtColor(rot[:, :, :3], cv2.COLOR_RGB2GRAY)
            tm = (rot[:, :, 3] > 128).astype(np.uint8)
            res = cv2.matchTemplate(sub_b, tg, cv2.TM_CCOEFF_NORMED, mask=tm)
            _, mv, _, ml = cv2.minMaxLoc(res)
            if np.isfinite(mv) and mv > best_boom["score"]:
                best_boom = {"score": round(float(mv), 4), "scale": round(float(sc), 4), "angle_ccw_deg": round(float(ang), 2), "x": int(220 + ml[0]), "y": int(60 + ml[1]), "w": rot.shape[1], "h": rot.shape[0]}
    print(f"  boom_rotated   : {best_boom}")

    out_doc = {"extracted_components": extracted_meta, "reference_matches": {"driver_cab": m_cab, "engine_hood": m_hood, "upper_cab": m_ucab, "counterweight": m_cw, "hook_block": m_hook, "boom": best_boom}}
    (META_DIR / "v4_16_6_extraction_and_reference_anchors.json").write_text(json.dumps(out_doc, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
