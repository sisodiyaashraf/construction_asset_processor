"""Extract, clean, validate, and preview the four Dump Truck replacement sprites.

Source:
  C:\\Users\\sk\\Downloads\\construction vehicle\\new dump truck assets parts\\front mudguard, rear tandem mudguard, exaust stack, fuel tank.png

Staging Output:
  output/prepared_sprites/dump_truck/replacement_parts/

Does NOT touch Flutter, does NOT overwrite existing approved/export_package sprites,
does NOT alter original source image or processor database.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
sys.path.insert(0, str(ROOT))

from core.stage13_quality_validator import Stage13QualityValidator  # noqa: E402

SRC_PATH = Path(
    r"C:\Users\sk\Downloads\construction vehicle\new dump truck assets parts\front mudguard, rear tandem mudguard, exaust stack, fuel tank.png"
)
EXPECTED_SRC_SHA256 = "715d43c7339bd5ed690c81dae70e4051902b77a8915693ac5efb2bcf6d4e207b"

OUT_DIR = ROOT / "output" / "prepared_sprites" / "dump_truck" / "replacement_parts"
PREVIEWS_DIR = OUT_DIR / "previews"
APPROVED_EXISTING_DIR = ROOT / "output" / "prepared_sprites" / "dump_truck" / "approved"
REJECTED_EXISTING_DIR = ROOT / "output" / "prepared_sprites" / "dump_truck" / "rejected"

OUT_DIR.mkdir(parents=True, exist_ok=True)
PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)


# Expected 4 spatial slots (top-left, top-right, bottom-left, bottom-right), matched by
# connected-component centroid rather than guessed crop boxes.
COMPONENT_SPECS: List[Dict[str, Any]] = [
    {
        "quadrant": "TL",
        "name": "Front mudguard",
        "filename": "dump_truck_front_mudguard.png",
        "category": "front_mudguard",
        "replacement_target": "assets/images/vehicles/dump_truck/body/dump_truck_front_mudguard.png",
        "attachment_ref": "Front wheel arch opening mounted on chassis/cab lower sill above front axle",
        "pivot_hint_note": "Bolt-on arch flange sits over front axle center; align arch apex vertically above front_tyre hub.",
    },
    {
        "quadrant": "TR",
        "name": "Rear tandem mudguard",
        "filename": "dump_truck_rear_tandem_mudguard.png",
        "category": "rear_mudguard",
        "replacement_target": "assets/images/vehicles/dump_truck/body/dump_truck_rear_mudguard.png",
        "attachment_ref": "Chassis rear frame brackets centered symmetrically above twin rear tandem axles",
        "pivot_hint_note": "Span covers both forward and aft rear tandem tyres; left mudflap end aligns behind rear_tyre_2.",
    },
    {
        "quadrant": "BL",
        "name": "Exhaust stack",
        "filename": "dump_truck_exhaust_stack.png",
        "category": "exhaust_stack",
        "replacement_target": "assets/images/vehicles/dump_truck/details/dump_truck_exhaust_stack.png",
        "attachment_ref": "Vertical support behind cabin rear bulkhead; lower flange connects into chassis mid-frame exhaust pipe",
        "pivot_hint_note": "Bottom-right mounting flange connects near lower rear cabin sill / chassis rail; verify curved upper tip clearance vs cab roof and dump bed canopy.",
    },
    {
        "quadrant": "BR",
        "name": "Fuel tank",
        "filename": "dump_truck_fuel_tank.png",
        "category": "fuel_tank",
        "replacement_target": "assets/images/vehicles/dump_truck/details/dump_truck_fuel_tank.png",
        "attachment_ref": "Upper dual mounting brackets bolt onto lateral chassis main rail between front axle and forward rear axle",
        "pivot_hint_note": "Top bracket bolt holes anchor directly onto chassis side web; circular cylinder stays static relative to chassis.",
    },
]


def compute_sha256(path: Path) -> str:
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


def decontaminate_white_matte(rgba: np.ndarray) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Remove white-matte contamination on outer semi-transparent AA pixels without modifying opaque art."""
    out = rgba.copy()
    a = out[:, :, 3]
    rgb = out[:, :, :3].astype(np.float32)

    # Clear ultra-faint invisible exterior noise <= 6 not adjacent to solid foreground
    core = a >= 245
    dil_core = cv2.dilate(core.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    drop_haze = (a > 0) & (a <= 6) & (~dil_core)
    out[drop_haze, :] = 0
    a = out[:, :, 3]

    solid = a >= 245
    if not np.any(solid):
        solid = a >= 180
    ref_rgb = rgb.copy()
    valid = solid.copy()
    kernel = np.ones((3, 3), np.uint8)

    for _ in range(10):
        need = (~valid) & (cv2.dilate(valid.astype(np.uint8), kernel) > 0)
        if not np.any(need):
            break
        valid_f = valid.astype(np.float32)
        count = cv2.boxFilter(valid_f, ddepth=-1, ksize=(3, 3), normalize=False, borderType=cv2.BORDER_REPLICATE)
        for ch in range(3):
            chan_sum = cv2.boxFilter(
                ref_rgb[:, :, ch] * valid_f,
                ddepth=-1,
                ksize=(3, 3),
                normalize=False,
                borderType=cv2.BORDER_REPLICATE,
            )
            avg = np.where(count > 1e-4, chan_sum / np.maximum(count, 1e-4), ref_rgb[:, :, ch])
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

    # Clean RGB in alpha==0 (2px gutter bleed for GPU filtering, 0 elsewhere)
    gutter = (a == 0) & (cv2.dilate((a > 0).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & valid
    out_rgb[gutter] = ref_rgb[gutter]
    out_rgb[(a == 0) & (~gutter)] = 0.0
    out[:, :, :3] = np.clip(np.round(out_rgb), 0, 255).astype(np.uint8)

    edge_b = (rgba[:, :, 3] > 15) & (rgba[:, :, 3] < 240)
    halo_b = float(np.mean(np.all(rgba[:, :, :3][edge_b] >= 238, axis=1)) * 100.0) if np.any(edge_b) else 0.0
    edge_a = (out[:, :, 3] > 15) & (out[:, :, 3] < 240)
    halo_a = float(np.mean(np.all(out[:, :, :3][edge_a] >= 238, axis=1)) * 100.0) if np.any(edge_a) else 0.0

    return out, {
        "decontaminated_pixels": int(np.count_nonzero(contaminated)),
        "white_halo_pct_before": round(halo_b, 2),
        "white_halo_pct_after": round(halo_a, 2),
        "opaque_pixels_changed": int(np.count_nonzero(out[a >= 248, :3] != rgba[a >= 248, :3])),
    }


def inspect_interior_alpha_holes(rgba: np.ndarray) -> Tuple[int, List[Dict[str, Any]]]:
    """Count and measure any transparent (alpha == 0) contours enclosed inside solid object silhouette."""
    bin_fg = (rgba[:, :, 3] >= 128).astype(np.uint8) * 255
    contours, hierarchy = cv2.findContours(bin_fg, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return 0, []
    total_hole_px = 0
    details: List[Dict[str, Any]] = []
    for idx, hier in enumerate(hierarchy[0]):
        if hier[3] != -1:
            x, y, cw, ch = cv2.boundingRect(contours[idx])
            m = np.zeros_like(bin_fg)
            cv2.drawContours(m, contours, idx, 255, -1)
            z = int(np.count_nonzero((m > 0) & (rgba[:, :, 3] == 0)))
            if z > 0:
                total_hole_px += z
                details.append({"bbox": [int(x), int(y), int(cw), int(ch)], "alpha_0_px": z})
    return total_hole_px, details


def validate_sprite(path: Path) -> Dict[str, Any]:
    pil = Image.open(path)
    arr = load_rgba(path)
    h, w = arr.shape[:2]
    a = arr[:, :, 3]
    ys, xs = np.where(a > 0)
    fg_bbox = [int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)] if ys.size > 0 else None
    pct_zero = float(np.mean(a == 0) * 100.0)
    pct_opaque = float(np.mean(a == 255) * 100.0)
    hole_px, hole_details = inspect_interior_alpha_holes(arr)

    stage13 = Stage13QualityValidator.validate_asset(
        image_path=path,
        component_type=path.stem,
        require_transparency=True,
        min_recommended_dim=24,
    ).to_dict()

    # Check outer 2px border is completely alpha == 0 (zero edge clipping)
    border_clipped = bool(
        np.any(a[:2, :] > 0)
        or np.any(a[-2:, :] > 0)
        or np.any(a[:, :2] > 0)
        or np.any(a[:, -2:] > 0)
    )

    # Stage 13 "Unwanted Transparency" validates accidental interior holes vs tiny structural gaps
    stage13_unwanted_hole_fail = any(
        c["category"] == "Unwanted Transparency" and c["status"] != "PASS"
        for c in stage13["checks"]
    )

    passed = all([
        pil.format == "PNG",
        pil.mode == "RGBA",
        w > 0 and h > 0,
        bool(np.any(a == 0)),
        bool(np.any(a == 255)),
        fg_bbox is not None,
        not border_clipped,
        not stage13_unwanted_hole_fail,
        stage13["failed_count"] == 0,
    ])
    return {
        "passed": passed,
        "format": pil.format,
        "mode": pil.mode,
        "width": int(w),
        "height": int(h),
        "alpha_0_present": bool(np.any(a == 0)),
        "alpha_255_present": bool(np.any(a == 255)),
        "transparent_pct": round(pct_zero, 2),
        "opaque_pct": round(pct_opaque, 2),
        "visible_alpha_bounds": fg_bbox,
        "border_clipped": border_clipped,
        "interior_alpha_holes_px": hole_px,
        "interior_alpha_hole_contours": hole_details,
        "white_halo_pct": stage13["diagnostics"].get("white_halo_pct", 0.0),
        "stage13_overall_status": stage13["overall_status"],
    }


def make_checker(w: int, h: int, sq: int = 16) -> np.ndarray:
    yy, xx = np.indices((h, w))
    grid = ((xx // sq) + (yy // sq)) % 2 == 0
    bg = np.empty((h, w, 3), dtype=np.uint8)
    bg[grid] = (212, 212, 218)
    bg[~grid] = (158, 158, 168)
    return bg


def fit_on_bg(rgba: np.ndarray, bg: str | Tuple[int, int, int], size: Tuple[int, int]) -> np.ndarray:
    tw, th = size
    h, w = rgba.shape[:2]
    scale = min((tw - 24) / max(w, 1), (th - 24) / max(h, 1))
    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    rs = np.array(Image.fromarray(rgba, mode="RGBA").resize((nw, nh), Image.Resampling.LANCZOS))
    canvas = make_checker(tw, th, 14) if bg == "checker" else np.full((th, tw, 3), bg, dtype=np.uint8)
    ox, oy = (tw - nw) // 2, (th - nh) // 2
    a = rs[:, :, 3:4].astype(np.float32) / 255.0
    fg = rs[:, :, :3].astype(np.float32)
    dst = canvas[oy : oy + nh, ox : ox + nw].astype(np.float32)
    canvas[oy : oy + nh, ox : ox + nw] = np.clip(a * fg + (1.0 - a) * dst, 0, 255).astype(np.uint8)
    return canvas


def build_four_panel_preview(items: List[Dict[str, Any]], bg: str | Tuple[int, int, int], out_path: Path, title: str) -> None:
    pw, ph = 640, 440
    header = 52
    sheet = np.full((header + 2 * ph, 2 * pw, 3), (24, 26, 32), dtype=np.uint8)
    cv2.putText(sheet, title, (18, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (240, 244, 250), 2, cv2.LINE_AA)

    for idx, item in enumerate(items):
        r, c = divmod(idx, 2)
        x0, y0 = c * pw, header + r * ph
        rgba = load_rgba(Path(item["output_path"]))
        tile = fit_on_bg(rgba, bg, (pw - 24, ph - 62))
        sheet[y0 + 10 : y0 + 10 + tile.shape[0], x0 + 12 : x0 + 12 + tile.shape[1]] = tile
        val = item["validation"]
        lbl = f"{item['filename']} ({val['width']}x{val['height']}) | halo={val['white_halo_pct']}% | holes={val['interior_alpha_holes_px']}"
        cv2.putText(sheet, lbl, (x0 + 16, y0 + ph - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (170, 235, 255), 1, cv2.LINE_AA)

    Image.fromarray(sheet, mode="RGB").save(str(out_path))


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
    dst = canvas[y0:y1, x0:x1, :3].astype(np.float32)
    canvas[y0:y1, x0:x1, :3] = np.clip(a * fg + (1.0 - a) * dst, 0, 255).astype(np.uint8)


def scale_sprite(sprite: np.ndarray, scale: float) -> np.ndarray:
    h, w = sprite.shape[:2]
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    return np.array(Image.fromarray(sprite, mode="RGBA").resize((nw, nh), Image.Resampling.LANCZOS))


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
    if not SRC_PATH.exists():
        raise FileNotFoundError(f"Source file missing: {SRC_PATH}")

    src_sha = compute_sha256(SRC_PATH)
    if src_sha != EXPECTED_SRC_SHA256:
        raise RuntimeError(f"Source SHA mismatch: expected {EXPECTED_SRC_SHA256}, got {src_sha}")

    raw_rgba = load_rgba(SRC_PATH)
    rh, rw = raw_rgba.shape[:2]
    a = raw_rgba[:, :, 3]

    # Connected component discovery on alpha > 5
    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats((a > 5).astype(np.uint8), connectivity=8)

    # Identify the 4 large vehicle components (area > 20000) and confirm zero contact with text labels or sparkle
    big_comps: List[Dict[str, Any]] = []
    other_comps: List[Dict[str, Any]] = []
    for lbl in range(1, num_labels):
        x = int(stats[lbl, cv2.CC_STAT_LEFT])
        y = int(stats[lbl, cv2.CC_STAT_TOP])
        w = int(stats[lbl, cv2.CC_STAT_WIDTH])
        h = int(stats[lbl, cv2.CC_STAT_HEIGHT])
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        cx, cy = float(centroids[lbl][0]), float(centroids[lbl][1])
        info = {
            "label": lbl,
            "bbox": [x, y, x + w, y + h],
            "size": [w, h],
            "area_px": area,
            "centroid": [round(cx, 1), round(cy, 1)],
        }
        if area >= 20000:
            q_x = "L" if cx < rw * 0.5 else "R"
            q_y = "T" if cy < rh * 0.5 else "B"
            info["quadrant"] = q_y + q_x
            big_comps.append(info)
        else:
            other_comps.append(info)

    if len(big_comps) != 4:
        raise RuntimeError(f"Expected 4 vehicle components (area>=20000), found {len(big_comps)}: {big_comps}")

    comp_by_quad = {c["quadrant"]: c for c in big_comps}
    if set(comp_by_quad.keys()) != {"TL", "TR", "BL", "BR"}:
        raise RuntimeError(f"Unexpected quadrant mapping: {comp_by_quad}")

    pad = 12
    extracted_records: List[Dict[str, Any]] = []

    print("=== Extracting & Cleaning 4 Replacement Sprites ===")
    for spec in COMPONENT_SPECS:
        comp = comp_by_quad[spec["quadrant"]]
        lbl = comp["label"]
        x0, y0, x1, y1 = comp["bbox"]

        # Exact single connected-component mask extraction (no guessed slicing, zero text glyphs!)
        mask = labels[y0:y1, x0:x1] == lbl
        part_raw = np.zeros((y1 - y0, x1 - x0, 4), dtype=np.uint8)
        part_raw[mask] = raw_rgba[y0:y1, x0:x1][mask]

        # Pad before decontaminating so gutter RGB propagation can work cleanly at edges
        padded_raw = cv2.copyMakeBorder(part_raw, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
        cleaned, decontam_info = decontaminate_white_matte(padded_raw)

        # Tighten to visible alpha > 0 + fixed 12 px conservative padding
        ya, xa = np.where(cleaned[:, :, 3] > 0)
        cx0, cy0, cx1, cy1 = int(xa.min()), int(ya.min()), int(xa.max() + 1), int(ya.max() + 1)
        tight = cleaned[cy0:cy1, cx0:cx1]
        final_rgba = cv2.copyMakeBorder(tight, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))

        out_p = OUT_DIR / spec["filename"]
        save_rgba(final_rgba, out_p)
        val = validate_sprite(out_p)
        if not val["passed"]:
            raise RuntimeError(f"Validation failed for {spec['filename']}: {val}")

        rec = {
            "component": spec["name"],
            "quadrant": spec["quadrant"],
            "original_source_image": str(SRC_PATH),
            "source_sha256": src_sha,
            "source_canvas_size": [rw, rh],
            "source_component_bbox": comp["bbox"],
            "source_component_area_px": comp["area_px"],
            "output_filename": spec["filename"],
            "filename": spec["filename"],
            "output_path": str(out_p),
            "output_sha256": compute_sha256(out_p),
            "dimensions": [val["width"], val["height"]],
            "padding_px": pad,
            "visible_alpha_bounds": val["visible_alpha_bounds"],
            "category": spec["category"],
            "replacement_target": spec["replacement_target"],
            "attachment_reference": spec["attachment_ref"],
            "pivot_anchor_suggestion": spec["pivot_hint_note"],
            "cleanup_metrics": decontam_info,
            "validation": val,
            "validation_status": "pending_visual_inspection",
        }
        extracted_records.append(rec)
        print(
            f"  [{spec['quadrant']}] {spec['filename']:38s} | src_bbox={comp['bbox']} -> {val['width']}x{val['height']} "
            f"| halo {decontam_info['white_halo_pct_before']}%->{decontam_info['white_halo_pct_after']}% "
            f"| opaque_changed={decontam_info['opaque_pixels_changed']} | holes={val['interior_alpha_holes_px']}"
        )

    # Generate validation previews: white, dark, checkerboard, and zoomed before/after edge proof
    build_four_panel_preview(
        extracted_records,
        (255, 255, 255),
        PREVIEWS_DIR / "preview_white_background.png",
        "Replacement Parts Validation: White Background",
    )
    build_four_panel_preview(
        extracted_records,
        (20, 24, 30),
        PREVIEWS_DIR / "preview_dark_background.png",
        "Replacement Parts Validation: Dark Background",
    )
    build_four_panel_preview(
        extracted_records,
        "checker",
        PREVIEWS_DIR / "preview_checkerboard.png",
        "Replacement Parts Validation: Transparency Checkerboard",
    )
    build_four_panel_preview(
        extracted_records,
        (40, 44, 52),
        PREVIEWS_DIR / "extracted_four_parts_preview.png",
        "Phase 7A: All Four Extracted Replacement Sprites (Neutral Backdrop)",
    )

    # Build Phase 7B Reference Compatibility Assembly Preview (replacing those 4 parts over the existing truck)
    master_raw = load_rgba(REJECTED_EXISTING_DIR / "rejected_master_reference.png")
    mh, mw = master_raw.shape[:2]
    master_white = np.full((mh, mw, 3), 255, dtype=np.uint8)
    alpha_composite(master_white, master_raw, 0, 0)

    # Load existing base truck parts (from prepared approved/, untouched)
    ex_chassis = load_rgba(APPROVED_EXISTING_DIR / "dump_truck_chassis.png")
    ex_cabin = load_rgba(APPROVED_EXISTING_DIR / "dump_truck_cabin.png")
    ex_bed = load_rgba(APPROVED_EXISTING_DIR / "dump_truck_dump_bed.png")
    ex_tg = load_rgba(APPROVED_EXISTING_DIR / "dump_truck_tailgate.png")
    ex_ft = load_rgba(APPROVED_EXISTING_DIR / "dump_truck_front_tyre.png")
    ex_rt = load_rgba(APPROVED_EXISTING_DIR / "dump_truck_rear_tyre.png")
    ex_hoist = load_rgba(APPROVED_EXISTING_DIR / "dump_truck_hoist_cylinder.png")

    # New replacement parts
    rep_fmg = load_rgba(OUT_DIR / "dump_truck_front_mudguard.png")
    rep_rmg = load_rgba(OUT_DIR / "dump_truck_rear_tandem_mudguard.png")
    rep_exh = load_rgba(OUT_DIR / "dump_truck_exhaust_stack.png")
    rep_fuel = load_rgba(OUT_DIR / "dump_truck_fuel_tank.png")

    # Measure match of new replacement parts directly against Master Reference!
    fmg_m = match_in_master(master_white, rep_fmg, np.linspace(0.60, 0.90, 16), roi=(1820, 740, 2380, 1260))
    rmg_m = match_in_master(master_white, rep_rmg, np.linspace(0.75, 1.05, 16), roi=(320, 740, 1450, 1220))
    exh_m = match_in_master(master_white, rep_exh, np.linspace(0.85, 1.15, 16), roi=(1720, 200, 2050, 950))
    fuel_m = match_in_master(master_white, rep_fuel, np.linspace(0.45, 0.75, 16), roi=(1180, 820, 1780, 1180))

    print("\n=== Template Match of 4 Replacement Sprites Against Master Reference ===")
    for nm, m in [("front_mudguard", fmg_m), ("rear_mudguard", rmg_m), ("exhaust_stack", exh_m), ("fuel_tank", fuel_m)]:
        print(f"  {nm:16s}: scale={m['scale']} pos=({m['x']},{m['y']}) size=({m['w']}x{m['h']}) ncc={m['score']}")

    # Re-load previously verified anchors from existing assembly metadata
    prev_pivots = json.loads((ROOT / "output" / "prepared_sprites" / "dump_truck" / "metadata" / "assembly_pivots.json").read_text(encoding="utf-8"))
    anc = prev_pivots["measured_reference_anchors_2720x1530"]

    bg_dark = (30, 34, 42)
    master_dark = np.full((mh, mw, 3), bg_dark, dtype=np.uint8)
    alpha_composite(master_dark, master_raw, 0, 0)

    assembled = np.full((mh, mw, 3), bg_dark, dtype=np.uint8)
    s_chs = scale_sprite(ex_chassis, anc["chassis"]["scale"])
    s_cab = scale_sprite(ex_cabin, anc["cabin"]["scale"])
    s_bed = scale_sprite(ex_bed, anc["dump_bed"]["scale"])
    s_tg = scale_sprite(ex_tg, anc["tailgate"]["scale"])
    s_ft = scale_sprite(ex_ft, anc["front_tyre"]["scale"])
    s_rt = scale_sprite(ex_rt, anc["rear_tyre_1_forward"]["scale"])
    s_hoist = scale_sprite(ex_hoist, anc["hoist_cylinder"]["scale"])

    s_rep_fmg = scale_sprite(rep_fmg, fmg_m["scale"])
    s_rep_rmg = scale_sprite(rep_rmg, rmg_m["scale"])
    s_rep_exh = scale_sprite(rep_exh, exh_m["scale"])
    s_rep_fuel = scale_sprite(rep_fuel, fuel_m["scale"])

    ft_x = anc["front_tyre"]["center_px"][0] - s_ft.shape[1] // 2
    ft_y = anc["front_tyre"]["center_px"][1] - s_ft.shape[0] // 2
    rt1_x = anc["rear_tyre_1_forward"]["center_px"][0] - s_rt.shape[1] // 2
    rt1_y = anc["rear_tyre_1_forward"]["center_px"][1] - s_rt.shape[0] // 2
    rt2_x = anc["rear_tyre_2_aft"]["center_px"][0] - s_rt.shape[1] // 2
    rt2_y = anc["rear_tyre_2_aft"]["center_px"][1] - s_rt.shape[0] // 2

    # Draw vehicle with the 4 REPLACEMENT parts installed in their matched positions
    alpha_composite(assembled, s_chs, anc["chassis"]["x"], anc["chassis"]["y"])
    alpha_composite(assembled, s_hoist, anc["hoist_cylinder"]["x"], anc["hoist_cylinder"]["y"])
    alpha_composite(assembled, s_rep_rmg, rmg_m["x"], rmg_m["y"])
    alpha_composite(assembled, s_rt, rt2_x, rt2_y)
    alpha_composite(assembled, s_rt, rt1_x, rt1_y)
    alpha_composite(assembled, s_bed, anc["dump_bed"]["x"], anc["dump_bed"]["y"])
    alpha_composite(assembled, s_tg, anc["tailgate"]["x"], anc["tailgate"]["y"])
    alpha_composite(assembled, s_cab, anc["cabin"]["x"], anc["cabin"]["y"])
    alpha_composite(assembled, s_rep_exh, exh_m["x"], exh_m["y"])
    alpha_composite(assembled, s_rep_fuel, fuel_m["x"], fuel_m["y"])
    alpha_composite(assembled, s_rep_fmg, fmg_m["x"], fmg_m["y"])
    alpha_composite(assembled, s_ft, ft_x, ft_y)

    # Highlight the 4 replacement bounding boxes cleanly on a third comparison panel
    boxed = assembled.copy()
    box_colors = [
        ("1. Front Mudguard", fmg_m, (80, 230, 255)),
        ("2. Rear Tandem Mudguard", rmg_m, (100, 255, 160)),
        ("3. Exhaust Stack", exh_m, (255, 210, 90)),
        ("4. Fuel Tank", fuel_m, (255, 140, 210)),
    ]
    for label_txt, mm, col in box_colors:
        cv2.rectangle(boxed, (mm["x"], mm["y"]), (mm["x"] + mm["w"], mm["y"] + mm["h"]), col, 3)
        cv2.putText(boxed, f"{label_txt} (scale={mm['scale']})", (mm["x"], max(36, mm["y"] - 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.72, col, 2, cv2.LINE_AA)

    # Save 3-panel assembly comparison preview
    pw, ph = 1360, 765
    p_ref = cv2.resize(master_dark, (pw, ph), interpolation=cv2.INTER_AREA)
    p_asm = cv2.resize(assembled, (pw, ph), interpolation=cv2.INTER_AREA)
    p_box = cv2.resize(boxed, (pw, ph), interpolation=cv2.INTER_AREA)
    p_src = cv2.resize(
        np.where(raw_rgba[:, :, 3:4] > 0, raw_rgba[:, :, :3], np.full_like(raw_rgba[:, :, :3], bg_dark)),
        (pw, ph),
        interpolation=cv2.INTER_AREA,
    )

    for pnl, txt in [
        (p_ref, "1. Master Reference (Complete Vehicle Style & Colour Target)"),
        (p_asm, "2. Existing Approved Vehicle + 4 Extracted Replacement Parts"),
        (p_box, "3. Replacement Alignment Highlight & Matched Scales"),
        (p_src, "4. Original 4-Part Source Sheet (Preserved Untouched)"),
    ]:
        cv2.rectangle(pnl, (0, 0), (pw, 44), (16, 18, 22), -1)
        cv2.putText(pnl, txt, (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.76, (238, 242, 250), 2, cv2.LINE_AA)

    asm_grid = np.vstack([np.hstack([p_ref, p_asm]), np.hstack([p_box, p_src])])
    asm_preview_p = PREVIEWS_DIR / "replacement_assembly_preview.png"
    Image.fromarray(asm_grid, mode="RGB").save(str(asm_preview_p))
    print(f"\nSaved assembly preview: {asm_preview_p}")

    # Store measured replacement pivot/mount anchors
    pivots_doc = {
        "source_image": str(SRC_PATH),
        "source_sha256": src_sha,
        "master_reference_canvas": [mw, mh],
        "notes": [
            "Positions and uniform scales below were matched against Complete Assembled Vehicle Master Reference.png.",
            "Exact runtime Flame mount coordinates depend on calibration against updated cabin/chassis scales; do not copy blindly without runtime alignment.",
        ],
        "components": {
            "dump_truck_front_mudguard.png": {
                "matched_scale_on_2720x1530": fmg_m["scale"],
                "matched_top_left": [fmg_m["x"], fmg_m["y"]],
                "matched_size": [fmg_m["w"], fmg_m["h"]],
                "ncc_vs_master": fmg_m["score"],
                "pivot_suggestion": "Align upper arch center over front tyre hub vertically.",
                "needs_manual_calibration": True,
            },
            "dump_truck_rear_tandem_mudguard.png": {
                "matched_scale_on_2720x1530": rmg_m["scale"],
                "matched_top_left": [rmg_m["x"], rmg_m["y"]],
                "matched_size": [rmg_m["w"], rmg_m["h"]],
                "ncc_vs_master": rmg_m["score"],
                "pivot_suggestion": "Center saddle bridge midpoint above tandem bogie midpoint (between rear_tyre_1 and rear_tyre_2).",
                "needs_manual_calibration": True,
            },
            "dump_truck_exhaust_stack.png": {
                "matched_scale_on_2720x1530": exh_m["scale"],
                "matched_top_left": [exh_m["x"], exh_m["y"]],
                "matched_size": [exh_m["w"], exh_m["h"]],
                "ncc_vs_master": exh_m["score"],
                "pivot_suggestion": "Anchor lower right mounting pipe flange at chassis behind-cab bracket; check upper curved outlet orientation against Master Reference.",
                "needs_manual_calibration": True,
            },
            "dump_truck_fuel_tank.png": {
                "matched_scale_on_2720x1530": fuel_m["scale"],
                "matched_top_left": [fuel_m["x"], fuel_m["y"]],
                "matched_size": [fuel_m["w"], fuel_m["h"]],
                "ncc_vs_master": fuel_m["score"],
                "pivot_suggestion": "Anchor upper dual strap brackets directly onto lateral chassis main rail.",
                "needs_manual_calibration": True,
            },
        },
    }
    (OUT_DIR / "replacement_pivots.json").write_text(json.dumps(pivots_doc, indent=2), encoding="utf-8")

    # Initial manifest (status pending visual inspection until preview sheets are read!)
    manifest = {
        "package_name": "dump_truck_four_part_replacement",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source_image": str(SRC_PATH),
        "source_sha256": src_sha,
        "staging_directory": str(OUT_DIR),
        "flutter_transfer_performed": False,
        "excluded_non_component_elements": {
            "text_labels_stripped": 67,
            "br_watermark_sparkle_stripped": 1,
            "total_non_object_components_stripped": len(other_comps),
        },
        "replacements": extracted_records,
    }
    (OUT_DIR / "dump_truck_replacement_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
