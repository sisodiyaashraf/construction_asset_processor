"""Phase 17.0 Complete Environment, Background, Soil & Material Processing and Audit Pipeline."""

import hashlib
import json
import math
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
SRC_DIR = Path(r"C:\Users\sk\Downloads\construction vehicle\background , environment,other materials and soil,")
PKG_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v1"
META_DIR = PKG_ROOT / "metadata"
PREV_DIR = PKG_ROOT / "previews"

DIRS = {
    "backgrounds": PKG_ROOT / "backgrounds",
    "environment": PKG_ROOT / "environment",
    "soil": PKG_ROOT / "soil",
    "ground": PKG_ROOT / "ground",
    "rocks": PKG_ROOT / "rocks",
    "construction_materials": PKG_ROOT / "construction_materials",
    "vegetation": PKG_ROOT / "vegetation",
    "other_materials": PKG_ROOT / "other_materials",
}
for d in [*DIRS.values(), META_DIR, PREV_DIR]:
    d.mkdir(parents=True, exist_ok=True)
(DIRS["vegetation"] / "extracted_side_view").mkdir(parents=True, exist_ok=True)

# Ground cross-sections needing top oblique 3/4 tabletop removal (verified visually on terrain_oblique_cut_lines.png)
OBLIQUE_GROUND_CUTS = {
    "Asphalt terrain texture.png": 700,
    "Concrete terrain texture.png": 415,
    "Limestone terrain texture.png": 375,
    "Marble terrain texture.png": 315,
    "Reinforced concrete terrain.png": 550,
    "Rubble terrain texture.png": 425,
    "Rebar terrain texture.png": 720,
}

# Reclassified filenames & true target output folder + projection audit tags
VEHICLE_REJECTED = {
    "Construction Vehicle Air Intake, Air Filters, Turbocharger & Engine Induction System_2.png",
    "Construction Vehicle Hydraulic Hoses, Cable Routing & Flexible Connections.png",
    "Construction Vehicle Radiators, Cooling Fans, Intercoolers & Airflow Animation_2.png",
    "Diesel Fuel Injection Pump, Injectors, Fuel Rails & Engine Fuel Delivery System_2.png",
    "Excavator Hydraulic Cylinder Seals, Rods, Pistons & Internal Movement Components_2.png",
    "Hydraulic Oil Flow, Pressure, Leakage & Fluid-Effect Animations_1.png",
    "Hydraulic Oil Flow, Pressure, Leakage & Fluid-Effect Animations_2.png",
    "Hydraulic Oil Reservoirs, Pumps, Valves & Distribution.png",
    "Vehicle Horns, Warning Alarms & Sound-Effect Visual Indicators.png",
}

ISOMETRIC_NEEDS_REGEN_SHEETS = {
    "CONSTRUCTION SITE DECORATION & BACKGROUND OBJECTS.png": "Mixed sprite sheet containing mostly 3/4 isometric crates, pallets, dumpsters, shelving & benches alongside some side props",
    "INDIVIDUAL BUILDING STRUCTURES.png": "Mixed sheet with 3/4 isometric stairs, concrete slabs & frames needing strict 2D side-view replacements",
    "INDUSTRIAL BUILDING DETAILS.png": "Mixed sheet containing several 3/4 isometric dock doors, stairs & HVAC details",
    "LADDERS, RAMPS & ACCESS EQUIPMENT.png": "Contains 3/4 isometric loading ramps & scaffolding towers alongside side-view ladders",
    "Construction Debris & Waste.png": "Contains 3/4 oblique debris clusters alongside flat soil/brick piles",
    "DRAINAGE & UNDERGROUND UTILITIES.png": "Contains isometric manholes & junction boxes alongside orthographic side-view pipe runs",
    "Steel beam pile.png": "Strong 3/4 perspective convergence receding to the right; regenerate/replace with orthographic side/end-on I-beam stack",
    "Individual marble pieces.png": "Cut rectangular marble prisms shown in 3/4 isometric top-and-two-side projection",
    "Individual bricks.png": "Many individual bricks rendered in 3/4 isometric perspective",
    "Individual timber pieces.png": "Individual timber beams rendered in 3/4 isometric perspective",
    "individual pieces.png": "Broken reinforced concrete slabs rendered in 3/4 isometric top-view projection",
    "Individual asphalt pieces.png": "Broken asphalt slabs rendered in 3/4 isometric projection",
    "Individual steel pieces.png": "I-beams and steel channels rendered in 3/4 isometric projection",
}

FLAT_CARPET_TEXTURES = {
    "Crushed stone terrain texture.png",
    "Gravel terrain texture.png",
    "Stone terrain texture.png",
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def halo_pct(rgba: np.ndarray) -> float:
    al = rgba[:, :, 3]
    fg = al > 15
    if not fg.any():
        return 0.0
    er = cv2.erode(fg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    eb = fg & (~er)
    rgb = rgba[:, :, :3]
    we = eb & (rgb[:, :, 0] >= 242) & (rgb[:, :, 1] >= 242) & (rgb[:, :, 2] >= 242)
    return round(100.0 * float(we.sum()) / max(1, int(eb.sum())), 2)


def remove_br_sparkle_rgba(arr: np.ndarray) -> Tuple[np.ndarray, bool]:
    """Remove disconnected bottom-right sparkle watermark CC from transparent RGBA canvas."""
    H, W = arr.shape[:2]
    out = arr.copy()
    al = out[:, :, 3]
    n_cc, lbl, st, _ = cv2.connectedComponentsWithStats((al > 5).astype(np.uint8), connectivity=8)
    removed = False
    for i in range(1, n_cc):
        x, y, w, h, area = [int(v) for v in st[i]]
        # Typical bottom-right sparkle: x >= W-220, y >= H-220, small area < 3500
        if x >= W - 230 and y >= H - 230 and area <= 3500 and (w <= 120 and h <= 120):
            # Preserve dense particle sheets only if particles exist uniformly across bottom-right? Wait: sparkle is specifically ~48x48 @ ~2576,1386!
            if 2520 <= x <= W - 20 and 1320 <= y <= H - 20 and w >= 20 and h >= 20:
                m = cv2.dilate((lbl == i).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
                out[m] = 0
                removed = True
    return out, removed


def decontaminate_white_halo(arr: np.ndarray, aggressive_thin_outline: bool = False) -> np.ndarray:
    """Remove pale white-matte edge halo around semi-transparent outer pixels while keeping valid light paint."""
    out = arr.copy()
    al = out[:, :, 3]
    if np.all(al > 250):
        return out
    dil_zero = cv2.dilate((al == 0).astype(np.uint8), np.ones((5, 5), np.uint8), iterations=1) > 0
    rim = (al > 0) & dil_zero
    rgb_f = out[:, :, :3].astype(np.float32)
    a_f = al.astype(np.float32) / 255.0
    semi = rim & (al < 238)
    for c in range(3):
        unmix = (rgb_f[:, :, c] - (1.0 - a_f) * 255.0) / np.maximum(a_f, 0.08)
        rgb_f[:, :, c] = np.where(semi, np.clip(unmix, 0, 238), rgb_f[:, :, c])
    out[:, :, :3] = np.clip(rgb_f, 0, 255).astype(np.uint8)

    # Clear pale semi-transparent fringe
    pale = rim & (al < 145) & (np.min(out[:, :, :3], axis=2) > 190)
    out[pale] = 0

    # Clamp single bright edge pixels >= 240
    er1 = cv2.erode((out[:, :, 3] > 15).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    outer1 = (out[:, :, 3] > 15) & (~er1)
    bright1 = outer1 & (out[:, :, 0] >= 240) & (out[:, :, 1] >= 240) & (out[:, :, 2] >= 240)
    if aggressive_thin_outline:
        out[bright1] = 0
    else:
        out[bright1, :3] = np.clip(out[bright1, :3].astype(np.int32) - 42, 0, 232).astype(np.uint8)

    out[out[:, :, 3] <= 4] = 0
    out[out[:, :, 3] == 0, :3] = 0
    return out


def remove_opaque_white_bg(arr: np.ndarray, tol: int = 236) -> np.ndarray:
    """Edge-connected white background removal + smooth anti-aliased edge unmixing (preserves interior whites!)."""
    out = arr.copy()
    H, W = out.shape[:2]
    rgb = out[:, :, :3]
    # Remove BR sparkle on white first if present via locality
    out = remove_br_sparkle_opaque(out, white_bg=True)[0]
    rgb = out[:, :, :3]

    is_white = (rgb[:, :, 0] >= tol) & (rgb[:, :, 1] >= tol) & (rgb[:, :, 2] >= tol)
    # Also bridge thin 1px anti-aliased light neutral bg gaps via 4-connected seed from outer frame border
    border_seed = is_white.copy()
    border_seed[0, :] = True
    border_seed[-1, :] = True
    border_seed[:, 0] = True
    border_seed[:, -1] = True
    n_cc, lbl, _, _ = cv2.connectedComponentsWithStats(border_seed.astype(np.uint8), connectivity=4)
    ext_lbl = int(lbl[0, 0])
    bg = (lbl == ext_lbl) & is_white
    # Expand 1px onto adjacent near-white antialiased skirt (min>=200 & low chroma <28)
    bg_dil = cv2.dilate(bg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    chroma = np.max(rgb, axis=2).astype(np.int32) - np.min(rgb, axis=2).astype(np.int32)
    lum = np.mean(rgb, axis=2)
    skirt = bg_dil & (~bg) & (lum > 185) & (chroma < 32)
    out[bg, 3] = 0
    out[bg, :3] = 0
    # Alpha taper on skirt proportional to darkness below white
    alpha_skirt = np.clip((252.0 - lum) / (252.0 - 150.0) * 255.0, 0, 255).astype(np.uint8)
    out[skirt, 3] = np.minimum(out[skirt, 3], alpha_skirt[skirt])
    out = decontaminate_white_halo(out, aggressive_thin_outline=False)
    return out


def remove_br_sparkle_opaque(arr: np.ndarray, white_bg: bool = False) -> Tuple[np.ndarray, bool]:
    """Remove canonical bottom-right 4-point star watermark (~2600,1410 on 2720x1530) from opaque images."""
    out = arr.copy()
    H, W = out.shape[:2]
    if white_bg:
        sub = out[H - 220 : H, W - 220 : W, :3]
        gray = cv2.cvtColor(sub, cv2.COLOR_RGB2GRAY).astype(np.float32)
        blur = cv2.GaussianBlur(gray, (31, 31), 0)
        diff = np.abs(gray - blur)
        if float(diff[15:205, 15:205].max()) <= 36.0:
            return out, False
        my, mx = np.unravel_index(np.argmax(diff[15:205, 15:205]), diff[15:205, 15:205].shape)
        gx, gy = W - 220 + 15 + mx, H - 220 + 15 + my
        y0, y1 = max(0, gy - 42), min(H, gy + 42)
        x0, x1 = max(0, gx - 42), min(W, gx + 42)
        out[y0:y1, x0:x1] = [255, 255, 255, 255]
        return out, True

    # On opaque textured terrain (2720x1530), check exact canonical stamp center ~ (2600, 1410)
    cx, cy = (2600, 1410) if (W == 2720 and H == 1530) else (W - 120, H - 120)
    x0, x1 = max(0, cx - 34), min(W, cx + 34)
    y0, y1 = max(0, cy - 34), min(H, cy + 34)
    patch = out[y0:y1, x0:x1, :3]
    gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY).astype(np.float32)
    # Build positive brightness anomaly vs patch 25th-percentile surround + canonical 4-point star diamond kernel
    bg_med = float(np.median(gray))
    bright = np.clip(gray - bg_med, 0, 255)
    yy, xx = np.ogrid[: patch.shape[0], : patch.shape[1]]
    dy = np.abs(yy - (cy - y0))
    dx = np.abs(xx - (cx - x0))
    # 4-point star geometric footprint: vertical spine + horizontal spine + diamond core
    star_geom = (((dx + dy) <= 12) | ((dx <= 26) & (dy <= 4)) | ((dy <= 26) & (dx <= 4))) & ((dx <= 28) & (dy <= 28))
    inside_mean = float(bright[star_geom].mean()) if star_geom.any() else 0.0
    outside_mean = float(bright[~star_geom].mean()) if (~star_geom).any() else 0.0
    if inside_mean > outside_mean + 8.0 or float(bright[star_geom].max()) > 22.0:
        mask = np.zeros((H, W), dtype=np.uint8)
        dil_star = cv2.dilate(star_geom.astype(np.uint8), np.ones((5, 5), np.uint8), iterations=1)
        mask[y0:y1, x0:x1] = dil_star * 255
        rep = cv2.inpaint(out[:, :, :3], mask, 5, cv2.INPAINT_TELEA)
        m_bool = mask > 0
        out[m_bool, :3] = rep[m_bool]
        return out, True
    return out, False


def make_seamless_horizontal(rgb_or_rgba: np.ndarray, band_w: int = 32) -> np.ndarray:
    """Blend left/right wrap boundary cleanly across narrow band_w px while keeping center rock/soil detail sharp."""
    out = rgb_or_rgba.copy()
    H, W = out.shape[:2]
    bw = min(band_w, W // 12)
    left = out[:, :bw, :3].astype(np.float32)
    right = out[:, W - bw : W, :3].astype(np.float32)
    avg_edge = 0.5 * (left[:, 0:1, :] + right[:, -1:, :])
    ramp = np.cos(0.5 * np.pi * np.arange(bw, dtype=np.float32) / bw) ** 2
    ramp_l = ramp[None, :, None]
    ramp_r = ramp[::-1][None, :, None]
    out[:, :bw, :3] = np.clip(ramp_l * avg_edge + (1.0 - ramp_l) * left, 0, 255).astype(np.uint8)
    out[:, W - bw :, :3] = np.clip(ramp_r * avg_edge + (1.0 - ramp_r) * right, 0, 255).astype(np.uint8)
    return out


def flatten_oblique_to_side_view(arr: np.ndarray, cut_y: int) -> np.ndarray:
    """Slice off oblique 3/4 receding tabletop above cut_y, leaving strict 2D flat side-view ground cross-section."""
    H, W = arr.shape[:2]
    # Keep a subtle 4px dark/textured surface crust line at top + entire vertical side cross-section
    cropped = arr[cut_y:H, :].copy()
    # Add crisp 3px horizontal top crust outline so tile sits cleanly under vehicles
    cropped[0:2, :, :3] = np.clip(cropped[0:2, :, :3].astype(np.int32) - 55, 15, 220).astype(np.uint8)
    return cropped


def extract_individual_sprites(rgba: np.ndarray, out_dir: Path, prefix: str, min_area: int = 800, skip_bottom_y: int = None) -> List[dict]:
    """Extract clean individual sprites from multi-item RGBA sheet (used for clean side-view vegetation & rocks)."""
    al = rgba[:, :, 3]
    fg = (al > 15).astype(np.uint8)
    # Bridge tiny internal leaf/twig gaps (5x5 close) so each tree/bush/rock is 1 CC
    fg_closed = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    n_cc, lbl, st, _ = cv2.connectedComponentsWithStats(fg_closed, connectivity=8)
    items = []
    idx = 0
    # Sort top-to-bottom rows then left-to-right
    boxes = []
    for i in range(1, n_cc):
        x, y, w, h, area = [int(v) for v in st[i]]
        if area < min_area:
            continue
        if skip_bottom_y is not None and (y + h * 0.5) > skip_bottom_y:
            continue
        boxes.append((y // 260, x, i, x, y, w, h, area))
    boxes.sort()

    pad = 4
    for _, _, lbl_id, x, y, w, h, area in boxes:
        idx += 1
        sub_mask = (lbl[y : y + h, x : x + w] == lbl_id) & (al[y : y + h, x : x + w] > 4)
        crop = np.zeros((h + 2 * pad, w + 2 * pad, 4), dtype=np.uint8)
        patch = rgba[y : y + h, x : x + w].copy()
        patch[~sub_mask] = 0
        crop[pad : pad + h, pad : pad + w] = patch
        out_name = f"{prefix}_{idx:02d}.png"
        out_p = out_dir / out_name
        Image.fromarray(crop, mode="RGBA").save(str(out_p))
        items.append({"filename": out_name, "w": int(w + 2 * pad), "h": int(h + 2 * pad), "source_bbox": [x, y, x + w, y + h], "sha256": sha256_file(out_p)})
    return items


def classify_target_bucket(item: dict) -> Tuple[str, str]:
    """Return (target_folder_key, semantic_category) using visual audit findings (fixes misnamed files!)."""
    n = item["filename"]
    nl = n.lower()
    if n in VEHICLE_REJECTED:
        return "REJECTED", "Unknown or unclassified assets (Vehicle Mechanical Subsystem - Out of Scope)"
    if n in {"Construction Vehicle Smoke, Dust & Exhaust Effects1.png", "Construction Vehicle Smoke, Dust & Exhaust Effects2.png"}:
        return "other_materials", "Decorative elements (VFX Smoke & Dust)"
    if n in {"Granite terrain texture.png"}:
        return "rocks", "Rocks and stones (reclassified from misnamed terrain texture -> granite pile)"
    if n in {"Sand.png"}:
        return "soil", "Soil and dirt (reclassified sand pile)"
    if n in {"water texture.png", "Four ice asset variations.png", "Four snow asset variations.png"}:
        return "ground", "Ground and terrain"
    if n == "CONSTRUCTION SITE DECORATION & BACKGROUND OBJECTS.png":
        return "environment", "Environmental objects (reclassified from misnamed background objects -> site props)"
    if "asphalt" in nl and "terrain" in nl:
        return "ground", "Road and road markings (side-view road terrain cross-section)"
    if "asphalt" in nl:
        return "construction_materials", "Road and road markings"
    if "terrain" in nl or "surface texture" in nl:
        return "ground", "Ground and terrain"
    if any(k in nl for k in ("soil", "mud", "clay", "topsoil", "sand ", "excavator digging")):
        return "soil", "Soil and dirt"
    if any(k in nl for k in ("stone", "granite", "limestone", "marble", "gravel", "rubble")):
        return "rocks", "Rocks and stones"
    if any(k in nl for k in ("trees", "vegetation")):
        return "vegetation", "Trees and vegetation"
    if any(k in nl for k in ("building", "scaffolding", "ladders")):
        return "environment", "Buildings and structures"
    if any(k in nl for k in ("construction site",)):
        return "environment", "Environmental objects"
    return "construction_materials", "Construction materials"


def main():
    raw_meta = json.loads((META_DIR / "source_inventory_raw.json").read_text(encoding="utf-8"))["items"]
    records = []
    rejected = []
    needs_regen = []
    camera_audit = []
    extracted_veg = []

    for it in raw_meta:
        src_p = Path(it["folder"]) / it["filename"]
        bucket, semantic_cat = classify_target_bucket(it)
        if bucket == "REJECTED":
            rejected.append({
                "filename": it["filename"],
                "sha256": it["sha256"],
                "category": semantic_cat,
                "reason": "Vehicle mechanical/engine/hydraulic/horn diagram sheet unrelated to environment, soil, rocks, or construction materials",
                "decision": "REJECTED_OUT_OF_SCOPE",
            })
            records.append({**it, "output_bucket": "REJECTED", "semantic_category": semantic_cat, "decision": "REJECTED_OUT_OF_SCOPE", "camera_view": "NON_ENVIRONMENT_DIAGRAM", "output_path": None})
            continue

        with Image.open(src_p) as im:
            rgba = np.array(im.convert("RGBA"), dtype=np.uint8)
        H, W = rgba.shape[:2]
        before_halo = halo_pct(rgba)
        corrections = []
        decision = "ALREADY_CORRECT_PRESERVED"
        cam_status = "SIDE_VIEW_VALID"

        if it["bg_type"] == "opaque_full_frame":
            # Ground / Road texture
            out_arr, sp_rem = remove_br_sparkle_opaque(rgba, white_bg=False)
            if sp_rem:
                corrections.append("removed_br_sparkle_watermark")
            if it["filename"] in OBLIQUE_GROUND_CUTS:
                cut_y = OBLIQUE_GROUND_CUTS[it["filename"]]
                out_arr = flatten_oblique_to_side_view(out_arr, cut_y)
                corrections.append(f"removed_oblique_top_plane_y<{cut_y}_for_flat_side_view")
                cam_status = "OBLIQUE_FLATTENED_TO_SIDE"
                decision = "CORRECTED_SIDE_VIEW"
            elif it["filename"] in FLAT_CARPET_TEXTURES:
                cam_status = "FLAT_PATTERN_CARPET"
            else:
                cam_status = "SIDE_VIEW_OR_FLAT_ELEVATION"

            # Apply clean horizontal seamless blending across left/right boundary
            col0 = out_arr[:, 0, :3].astype(np.float32)
            col1 = out_arr[:, -1, :3].astype(np.float32)
            pre_seam = float(np.mean(np.abs(col0 - col1)))
            if pre_seam > 1.0:
                out_arr = make_seamless_horizontal(out_arr, band_w=32)
                corrections.append(f"seamless_horizontal_blend (seam_mae {pre_seam:.2f} -> {float(np.mean(np.abs(out_arr[:,0,:3].astype(np.float32)-out_arr[:,-1,:3].astype(np.float32)))):.2f})")
            if corrections and decision == "ALREADY_CORRECT_PRESERVED":
                decision = "CORRECTED_CLEANUP_SEAMLESS"

        elif it["bg_type"] == "opaque_white_bg":
            out_arr = remove_opaque_white_bg(rgba, tol=235)
            corrections.append("converted_opaque_white_bg_to_transparent_rgba")
            corrections.append("removed_br_sparkle_and_halo")
            decision = "CORRECTED_TRANSPARENCY"
        else:
            out_arr, sp_rem = remove_br_sparkle_rgba(rgba)
            if sp_rem:
                corrections.append("removed_br_sparkle_watermark")
            if before_halo > 0.0:
                out_arr = decontaminate_white_halo(out_arr)
                corrections.append(f"decontaminated_white_halo ({before_halo}% -> {halo_pct(out_arr)}%)")
            else:
                out_arr[out_arr[:, :, 3] <= 4] = 0
                out_arr[out_arr[:, :, 3] == 0, :3] = 0
            if corrections:
                decision = "CORRECTED_CLEANUP"

        if it["filename"] in ISOMETRIC_NEEDS_REGEN_SHEETS:
            cam_status = "ISOMETRIC_3_4_OR_MIXED_NEEDS_REGENERATION"
            needs_regen.append({
                "filename": it["filename"],
                "bucket": bucket,
                "reason": ISOMETRIC_NEEDS_REGEN_SHEETS[it["filename"]],
                "decision": "NEEDS_REGENERATION_STRICT_SIDE_VIEW",
            })

        out_path = DIRS[bucket] / it["filename"]
        Image.fromarray(out_arr, mode="RGBA").save(str(out_path))
        after_halo = halo_pct(out_arr)
        out_sha = sha256_file(out_path)

        # Extract clean individual 2D side-view vegetation sprites (trees, bushes, stumps, logs — exclude bottom isometric planters!)
        if it["filename"] == "LANDSCAPING & VEGETATION.png":
            ext = extract_individual_sprites(out_arr, DIRS["vegetation"] / "extracted_side_view", "veg_landscaping", min_area=1800, skip_bottom_y=1245)
            extracted_veg.extend(ext)
        elif it["filename"] == "Rocks, Trees & Environmental Objects for a realistic.png":
            # Extract middle & bottom rows (side trees, stumps, logs, bushes, grass, roots, soil mound/ditch) — exclude row 1 isometric stones
            sub_m = out_arr.copy()
            sub_m[:450, :] = 0
            ext = extract_individual_sprites(sub_m, DIRS["vegetation"] / "extracted_side_view", "veg_and_soil_side", min_area=1800, skip_bottom_y=None)
            extracted_veg.extend(ext)

        rec = {
            **it,
            "output_bucket": bucket,
            "semantic_category": semantic_cat,
            "output_path": str(out_path.relative_to(PKG_ROOT)),
            "output_width": int(out_arr.shape[1]),
            "output_height": int(out_arr.shape[0]),
            "output_sha256": out_sha,
            "after_white_halo_pct": after_halo,
            "camera_view": cam_status,
            "corrections": corrections,
            "decision": decision,
        }
        records.append(rec)
        camera_audit.append({"filename": it["filename"], "bucket": bucket, "camera_view": cam_status, "decision": decision})

    # Add explicit missing backgrounds entry
    bg_missing = {
        "status": "NEEDS_REGENERATION",
        "count_in_source": 0,
        "reason": "Source folder contained 0 distant landscape/sky/horizon parallax backgrounds (CONSTRUCTION SITE DECORATION & BACKGROUND OBJECTS.png was a prop sprite sheet).",
        "recommended_layers": ["sky_gradient_and_clouds_layer", "distant_hills_and_city_horizon_layer", "midground_site_crane_silhouettes_layer"],
    }
    (DIRS["backgrounds"] / "MISSING_PARALLAX_BACKGROUNDS.json").write_text(json.dumps(bg_missing, indent=2), encoding="utf-8")
    needs_regen.insert(0, {"filename": "<MISSING_LANDSCAPE_BACKGROUNDS>", "bucket": "backgrounds", "reason": bg_missing["reason"], "decision": "NEEDS_REGENERATION"})

    (META_DIR / "original_inventory.json").write_text(json.dumps({"total": len(raw_meta), "items": raw_meta}, indent=2), encoding="utf-8")
    (META_DIR / "asset_classification_manifest.json").write_text(json.dumps({"total": len(records), "extracted_side_view_vegetation_count": len(extracted_veg), "extracted_side_view_vegetation": extracted_veg, "items": records}, indent=2), encoding="utf-8")
    (META_DIR / "camera_view_audit.json").write_text(json.dumps({"total": len(camera_audit), "items": camera_audit}, indent=2), encoding="utf-8")
    (META_DIR / "rejected_assets_report.json").write_text(json.dumps({"rejected_count": len(rejected), "items": rejected}, indent=2), encoding="utf-8")
    (META_DIR / "needs_regeneration_report.json").write_text(json.dumps({"needs_regeneration_count": len(needs_regen), "items": needs_regen}, indent=2), encoding="utf-8")

    # Summary counts
    from collections import Counter
    print("TOTAL PROCESSED:", len(records))
    print("BY BUCKET:", dict(Counter(r["output_bucket"] for r in records)))
    print("BY DECISION:", dict(Counter(r["decision"] for r in records)))
    print("BY CAMERA:", dict(Counter(r["camera_view"] for r in records)))
    print("EXTRACTED SIDE-VIEW VEG SPRITES:", len(extracted_veg))
    print("REJECTED:", len(rejected), "NEEDS_REGEN:", len(needs_regen))


if __name__ == "__main__":
    main()
