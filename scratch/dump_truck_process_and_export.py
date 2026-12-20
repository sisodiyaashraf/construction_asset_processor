"""Phase 3-7: Dump Truck white-matte cleanup, component isolation, validation, and export packaging.

Reads untouched PNGs from `output/prepared_sprites/dump_truck/source_images/`
(copied verbatim from the user's downloads folder during Phase 1) without altering
any original download or existing catalog database (`data/assets.db`).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

import sys
ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
sys.path.insert(0, str(ROOT))

from core.stage13_quality_validator import Stage13QualityValidator  # noqa: E402


SRC_DOWNLOADS = Path(r"C:\Users\sk\Downloads\construction vehicle\new dump truck assets parts")
BASE_OUT = ROOT / "output" / "prepared_sprites" / "dump_truck"
SRC_COPIES = BASE_OUT / "source_images"
CLEANED_DIR = BASE_OUT / "cleaned"
APPROVED_DIR = BASE_OUT / "approved"
NEEDS_REVIEW_DIR = BASE_OUT / "needs_review"
REJECTED_DIR = BASE_OUT / "rejected"
PREVIEWS_DIR = BASE_OUT / "previews"
META_DIR = BASE_OUT / "metadata"
EXPORT_PKG_DIR = BASE_OUT / "export_package"

# Ensure subdirectories exist cleanly
for d in [
    CLEANED_DIR,
    APPROVED_DIR,
    NEEDS_REVIEW_DIR,
    REJECTED_DIR,
    PREVIEWS_DIR,
    META_DIR,
    EXPORT_PKG_DIR / "body",
    EXPORT_PKG_DIR / "wheels",
    EXPORT_PKG_DIR / "attachments",
    EXPORT_PKG_DIR / "details",
    EXPORT_PKG_DIR / "metadata",
]:
    d.mkdir(parents=True, exist_ok=True)


# Authoritative component routing derived from Phase 1 + Phase 2 visual + pixel inspection.
ROUTING_TABLE: List[Dict[str, Any]] = [
    {
        "src_name": "Isolated Main Chassis Frame.png",
        "out_name": "dump_truck_chassis.png",
        "category": "chassis",
        "flutter_subdir": "body",
        "status": "approved",
        "reason": "Clean pure 2D lateral right-facing main chassis frame matching Master Reference.",
    },
    {
        "src_name": "Isolated Driver Cabin (Complete Exterior Side-View Sprite).png",
        "out_name": "dump_truck_cabin.png",
        "category": "cabin",
        "flutter_subdir": "body",
        "status": "approved",
        "reason": "Clean pure 2D right-facing cabin with integrated roof beacon, mirror, steps, grille, headlight, and bumper.",
    },
    {
        "src_name": "Isolated Dump Bed ,Cargo Body.png",
        "out_name": "dump_truck_dump_bed.png",
        "category": "dump_bed",
        "flutter_subdir": "body",
        "status": "approved",
        "reason": "Clean pure 2D lateral side-view cargo dump bed matching Master Reference.",
    },
    {
        "src_name": "dump_truck_tailgate.png",
        "out_name": "dump_truck_tailgate.png",
        "category": "tailgate",
        "flutter_subdir": "attachments",
        "status": "approved",
        "reason": "Pure 2D side-view rear tailgate gate + pivot arm matching bed slope.",
    },
    {
        "src_name": "dump_truck_front_mudguard.png",
        "out_name": "dump_truck_front_mudguard.png",
        "category": "front_mudguard",
        "flutter_subdir": "body",
        "status": "approved",
        "reason": "Pure 2D side-view yellow front wheel arch mudguard with amber marker.",
    },
    {
        "src_name": "dump_truck_rear_tandem_mudguard.png",
        "out_name": "dump_truck_rear_mudguard.png",
        "category": "rear_mudguard",
        "flutter_subdir": "body",
        "status": "approved",
        "reason": "Pure 2D side-view yellow rear tandem wheel arch mudguard.",
    },
    {
        "src_name": "dump_truck_front_tyre.png",
        "out_name": "dump_truck_front_tyre.png",
        "category": "front_tyre",
        "flutter_subdir": "wheels",
        "status": "approved",
        "reason": "Circular pure 2D side-view front tyre; hub-centered on square rotation canvas.",
        "is_wheel": True,
    },
    {
        "src_name": "dump_truck_rear_tandem_tyre.png",
        "out_name": "dump_truck_rear_tyre.png",
        "category": "rear_tyre",
        "flutter_subdir": "wheels",
        "status": "approved",
        "reason": "Circular pure 2D side-view deep-dish rear tandem tyre; hub-centered on square rotation canvas.",
        "is_wheel": True,
    },
    {
        "src_name": "dump_truck_hydraulic_hoist.png",
        "out_name": "dump_truck_hoist_cylinder.png",
        "category": "hoist_cylinder",
        "flutter_subdir": "attachments",
        "status": "approved",
        "reason": "Pure 2D side-view multistage hydraulic hoist cylinder.",
    },
    {
        "src_name": "dump_truck_fuel_tank.png",
        "out_name": "dump_truck_fuel_tank.png",
        "category": "fuel_tank",
        "flutter_subdir": "details",
        "status": "approved",
        "reason": "Pure 2D side-view cylindrical fuel tank with straps and filler cap.",
    },
    {
        "src_name": "dump_truck_exteriar exhaust stack.png",
        "out_name": "dump_truck_exhaust_stack.png",
        "category": "exhaust_stack",
        "flutter_subdir": "details",
        "status": "approved",
        "reason": "Pure 2D side-view vertical perforated exhaust stack.",
    },
    {
        "src_name": "dump_truck_front_light_detail, dump_truck_rear_light_detail, dump_truck_rear_bumper.png",
        "out_name": "dump_truck_rear_bumper.png",
        "category": "rear_bumper",
        "flutter_subdir": "details",
        "status": "needs_review",
        "split_mode": "multi_part_3",
        "reason": "Cleanly isolated pure 2D rear underride bumper from 3-part sheet; held for manual review pending exact mounting verification against Master Reference.",
    },
    {
        "src_name": "Complete Assembled Vehicle Master Reference.png",
        "out_name": "rejected_master_reference.png",
        "category": "master_reference",
        "status": "rejected",
        "reason": "Complete assembled vehicle reference (used only for Phase 9 assembly verification, not an extractable component).",
    },
    {
        "src_name": "dump_truck_cabin roof warning beacon.png",
        "out_name": "rejected_cabin_roof_warning_beacon.png",
        "category": "warning_beacon",
        "status": "rejected",
        "reason": "Slight 3D oval perspective on base and redundant duplicate (already integrated on cabin roof).",
    },
    {
        "src_name": "dump_truck_cabin_side_steps.png",
        "out_name": "rejected_cabin_side_steps.png",
        "category": "side_steps",
        "status": "rejected",
        "reason": "3/4 overhead tread perspective (non-orthographic) and redundant duplicate (already integrated on cabin).",
    },
    {
        "src_name": "dump_truck_exterior fuel filler cap.png",
        "out_name": "rejected_exterior_fuel_filler_cap.png",
        "category": "fuel_filler_cap",
        "status": "rejected",
        "reason": "Tilted ~45 deg diagonal pipe cropped open at ends and redundant (filler cap already integrated on fuel tank).",
    },
    {
        "src_name": "dump_truck_front_bumper.png",
        "out_name": "rejected_front_bumper.png",
        "category": "front_bumper",
        "status": "rejected",
        "reason": "3/4 angled winch-style bumper incompatible with Master Reference and integrated cabin nose bumper.",
    },
    {
        "src_name": "dump_truck_front_grille.png",
        "out_name": "rejected_front_grille.png",
        "category": "front_grille",
        "status": "rejected",
        "reason": "3/4 front-angled grille (non-side view) and redundant duplicate (grille integrated on cabin).",
    },
    {
        "src_name": "dump_truck_rear wheel mud flaps.png",
        "out_name": "rejected_rear_wheel_mud_flaps.png",
        "category": "mud_flaps",
        "status": "rejected",
        "reason": "Rear-facing 90 deg flat view rather than 2D lateral side view.",
    },
    {
        "src_name": "dump_truck_side_mirror.png",
        "out_name": "rejected_side_mirror.png",
        "category": "side_mirror",
        "status": "rejected",
        "reason": "Redundant duplicate of cabin-integrated mirror with slight 3/4 housing angle.",
    },
]


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_rgba(path: Path) -> np.ndarray:
    arr = np.array(Image.open(path).convert("RGBA"), dtype=np.uint8)
    return arr  # RGB + A


def save_rgba(rgba: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(str(path), format="PNG", optimize=False)


def remove_corner_sparkles_and_dust(
    rgba: np.ndarray,
    preserve_multi_object: bool = False,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Remove detached Gemini BR translucent sparkles and stray low-alpha corner dust safely.

    Never deletes opaque foreground parts; only deletes disconnected components that are:
    1) Translucent watermark remnants (max alpha <= 120 and area < 6000) in outer edges/corners, OR
    2) Very low-alpha dust (max alpha <= 35 and area < 3000), OR
    3) Tiny floating specks (area < 120 and max alpha < 90).
    """
    h, w = rgba.shape[:2]
    out = rgba.copy()
    a = out[:, :, 3]
    fg_bin = (a > 0).astype(np.uint8)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(fg_bin, connectivity=8)

    if num_labels <= 1:
        return out, {"removed_components": 0, "removed_pixels": 0, "br_sparkle_removed_px": 0}

    areas = stats[:, cv2.CC_STAT_AREA]
    # Main object(s): any component >= 1% of largest object (or largest overall)
    max_area = int(np.max(areas[1:])) if num_labels > 1 else 0

    removed_comps = 0
    removed_px = 0
    br_sparkle_px = 0

    for lbl in range(1, num_labels):
        area = int(areas[lbl])
        if area == max_area and not preserve_multi_object:
            continue
        x = int(stats[lbl, cv2.CC_STAT_LEFT])
        y = int(stats[lbl, cv2.CC_STAT_TOP])
        cw = int(stats[lbl, cv2.CC_STAT_WIDTH])
        ch = int(stats[lbl, cv2.CC_STAT_HEIGHT])
        cx = x + cw * 0.5
        cy = y + ch * 0.5

        comp_mask = labels == lbl
        comp_alpha = a[comp_mask]
        max_a = int(np.max(comp_alpha))
        mean_a = float(np.mean(comp_alpha))

        in_br = cx > w * 0.78 and cy > h * 0.78
        in_any_corner = (
            (cx < w * 0.20 or cx > w * 0.80)
            and (cy < h * 0.20 or cy > h * 0.80)
        )

        drop = False
        # Typical Gemini watermark in bottom-right: ~400..1500 px, alpha ~ 77..95
        if in_br and area < 6000 and max_a <= 130:
            drop = True
            br_sparkle_px += area
        # Low-alpha corner compression/matting noise
        elif in_any_corner and area < 3500 and max_a <= 45:
            drop = True
        # Translucent tiny noise anywhere
        elif area < 200 and max_a <= 95 and mean_a <= 55.0:
            drop = True
        # Ultra-faint isolated smudge anywhere
        elif area < 800 and max_a <= 15:
            drop = True

        if drop:
            out[comp_mask, :] = 0
            removed_comps += 1
            removed_px += area

    return out, {
        "removed_components": removed_comps,
        "removed_pixels": removed_px,
        "br_sparkle_removed_px": br_sparkle_px,
    }


def decontaminate_white_matte(rgba: np.ndarray) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Eliminate white-matte edge contamination on semi-transparent border pixels without
    altering interior opaque vehicle pixels, highlights, windows, or dark outlines.

    Also strips sub-visible alpha <= 6 haze around the exterior border and bleeds nearest
    clean foreground RGB into 2px of adjacent alpha=0 border pixels for GPU filtering safety.
    """
    out = rgba.copy()
    a = out[:, :, 3]
    rgb = out[:, :, :3].astype(np.float32)

    # Clear ultra-faint invisible exterior haze (<=6) only if not surrounded by solid core
    core = a >= 245
    tiny_haze = (a > 0) & (a <= 6)
    dilated_core = cv2.dilate(core.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    drop_haze = tiny_haze & (~dilated_core)
    out[drop_haze, :] = 0
    a = out[:, :, 3]

    # Propagate nearest solid foreground color outward 10 iterations for matte un-mixing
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
        # Average valid neighbor pixels in 3x3 window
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

    # Only touch semi-transparent rim pixels (1 <= alpha < 248) that have propagated foreground color
    semi = (a >= 1) & (a < 248) & valid
    a_f = a.astype(np.float32) / 255.0

    # Reverse white matte: I = a * F + (1 - a) * 255  => F_unmix = (I - (1 - a)*255) / a
    unmix = np.clip((rgb - (1.0 - a_f[:, :, None]) * 255.0) / np.maximum(a_f[:, :, None], 0.12), 0.0, 255.0)

    # Blend between nearest true foreground ref_rgb and F_unmix based on alpha confidence
    w_unmix = np.clip((a.astype(np.float32) - 40.0) / 150.0, 0.0, 0.85)[:, :, None]
    decontam = w_unmix * unmix + (1.0 - w_unmix) * ref_rgb

    # Only replace pixels where observed RGB is brighter than ref_rgb (white matte lift)
    # Wait: if a legitimate white highlight sits near a dark boundary vs white highlight on white car:
    # if ref_rgb itself is white (min >= 225), decontam is ALSO white (~225..255), so white highlights stay white!
    # Check both brightness excess OR low-alpha exterior feathering:
    lum_obs = np.mean(rgb, axis=2)
    lum_ref = np.mean(ref_rgb, axis=2)
    # Contaminated if observed pixel is washed brighter than ref, or very low alpha (< 90)
    contaminated = semi & ((lum_obs > lum_ref + 4.0) | (a < 90))

    out_rgb = rgb.copy()
    out_rgb[contaminated] = decontam[contaminated]

    # Set alpha==0 adjacent 2px gutter to ref_rgb (alpha stays 0) to prevent bilinear dark/white seams
    gutter = (a == 0) & (cv2.dilate((a > 0).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & valid
    out_rgb[gutter] = ref_rgb[gutter]
    deep_empty = (a == 0) & (~gutter)
    out_rgb[deep_empty] = 0.0

    out[:, :, :3] = np.clip(np.round(out_rgb), 0, 255).astype(np.uint8)

    # Measure before/after white-halo metric (Stage13 formula: 15 < a < 240 with all rgb >= 238)
    edge_before = (rgba[:, :, 3] > 15) & (rgba[:, :, 3] < 240)
    halo_before = (
        float(np.mean(np.all(rgba[:, :, :3][edge_before] >= 238, axis=1)) * 100.0)
        if np.any(edge_before)
        else 0.0
    )
    edge_after = (out[:, :, 3] > 15) & (out[:, :, 3] < 240)
    halo_after = (
        float(np.mean(np.all(out[:, :, :3][edge_after] >= 238, axis=1)) * 100.0)
        if np.any(edge_after)
        else 0.0
    )

    return out, {
        "decontaminated_pixels": int(np.count_nonzero(contaminated)),
        "white_halo_pct_before": round(halo_before, 2),
        "white_halo_pct_after": round(halo_after, 2),
        "opaque_pixels_changed": int(np.count_nonzero(out[a >= 248, :3] != rgba[a >= 248, :3])),
    }


def crop_conservatively(
    rgba: np.ndarray,
    pad: int = 16,
    is_wheel: bool = False,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Trim outer transparent margin while preserving full outline + uniform padding.

    For wheels, computes circular centroid + radius from alpha >= 128 and centers on an
    exact square canvas so Flame rotation never wobbles.
    """
    a = rgba[:, :, 3]
    ys, xs = np.where(a > 0)
    if ys.size == 0:
        return rgba, {"empty": True}

    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    fg_w = x1 - x0 + 1
    fg_h = y1 - y0 + 1

    if not is_wheel:
        crop = rgba[y0 : y1 + 1, x0 : x1 + 1]
        out = cv2.copyMakeBorder(
            crop,
            pad,
            pad,
            pad,
            pad,
            cv2.BORDER_CONSTANT,
            value=(0, 0, 0, 0),
        )
        return out, {
            "source_fg_bbox": [x0, y0, x1 + 1, y1 + 1],
            "source_fg_size": [fg_w, fg_h],
            "padded_size": [int(out.shape[1]), int(out.shape[0])],
            "padding_px": pad,
            "wheel_centered": False,
        }

    # Wheel: measure solid core circle center + half-span precisely
    yw, xw = np.where(a >= 128)
    cx_box = 0.5 * (int(xw.min()) + int(xw.max()))
    cy_box = 0.5 * (int(yw.min()) + int(yw.max()))
    half_span = int(np.ceil(max(
        cx_box - x0,
        x1 - cx_box,
        cy_box - y0,
        y1 - cy_box,
    )))
    side = (half_span + pad) * 2
    cx_int = int(round(cx_box))
    cy_int = int(round(cy_box))

    canvas = np.zeros((side, side, 4), dtype=np.uint8)
    dx0 = max(0, cx_int - half_span - pad)
    dy0 = max(0, cy_int - half_span - pad)
    dx1 = min(rgba.shape[1], cx_int + half_span + pad)
    dy1 = min(rgba.shape[0], cy_int + half_span + pad)

    tx0 = max(0, -(cx_int - half_span - pad))
    ty0 = max(0, -(cy_int - half_span - pad))
    canvas[ty0 : ty0 + (dy1 - dy0), tx0 : tx0 + (dx1 - dx0)] = rgba[dy0:dy1, dx0:dx1]

    # Measure normalized center offset inside final square
    ay, ax = np.where(canvas[:, :, 3] >= 128)
    final_cx = 0.5 * (ax.min() + ax.max()) / float(side)
    final_cy = 0.5 * (ay.min() + ay.max()) / float(side)

    return canvas, {
        "source_fg_bbox": [x0, y0, x1 + 1, y1 + 1],
        "source_fg_size": [fg_w, fg_h],
        "padded_size": [side, side],
        "padding_px": pad,
        "wheel_centered": True,
        "wheel_center_norm": [round(float(final_cx), 5), round(float(final_cy), 5)],
        "circularity_ratio": round(fg_w / max(fg_h, 1), 4),
    }


def extract_multi_part_3(rgba: np.ndarray) -> List[Tuple[str, np.ndarray, List[int]]]:
    """Extract the 3 disconnected components from sheet [8] left-to-right via exact component masks."""
    a = rgba[:, :, 3]
    fg = (a > 0).astype(np.uint8)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)

    parts: List[Tuple[int, int, np.ndarray]] = []
    for lbl in range(1, num_labels):
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        if area < 5000:
            continue
        x = int(stats[lbl, cv2.CC_STAT_LEFT])
        y = int(stats[lbl, cv2.CC_STAT_TOP])
        w = int(stats[lbl, cv2.CC_STAT_WIDTH])
        h = int(stats[lbl, cv2.CC_STAT_HEIGHT])
        part = np.zeros((h, w, 4), dtype=np.uint8)
        mask_slice = labels[y : y + h, x : x + w] == lbl
        part[mask_slice] = rgba[y : y + h, x : x + w][mask_slice]
        parts.append((x, lbl, part, [x, y, x + w, y + h]))

    parts.sort(key=lambda t: t[0])
    names = ["front_light_detail_3quarter", "rear_light_detail_3quarter", "rear_bumper_2d"]
    result: List[Tuple[str, np.ndarray, List[int]]] = []
    for idx, (_, _, arr, bbox) in enumerate(parts):
        nm = names[idx] if idx < len(names) else f"part_{idx}"
        padded = cv2.copyMakeBorder(arr, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
        result.append((nm, padded, bbox))
    return result


def validate_rgba_sprite(path: Path, is_wheel: bool = False) -> Dict[str, Any]:
    """Run strict Phase 6 automated PNG + RGBA validation + Stage13QualityValidator."""
    exists = path.exists()
    arr = load_rgba(path)
    h, w = arr.shape[:2]
    a = arr[:, :, 3]
    has_alpha_0 = bool(np.any(a == 0))
    has_alpha_255 = bool(np.any(a == 255))
    ys, xs = np.where(a > 0)
    valid_bbox = bool(ys.size > 0 and (xs.max() >= xs.min()) and (ys.max() >= ys.min()))
    pct_trans = float(np.mean(a == 0) * 100.0)
    pct_opaque = float(np.mean(a == 255) * 100.0)
    not_full_opaque = pct_trans > 2.0

    # Check bottom-right corner residual sparkle (translucent isolated blob in bottom-right 180x180)
    br = a[max(0, h - 180) :, max(0, w - 180) :]
    br_trans_blob_px = int(np.count_nonzero((br > 0) & (br <= 100)))

    stage13 = Stage13QualityValidator.validate_asset(
        image_path=path,
        component_type=path.stem,
        require_transparency=True,
        min_recommended_dim=24,
    ).to_dict()

    wheel_square_ok = (abs(w - h) <= 2) if is_wheel else True
    passed = all([
        exists,
        w > 0 and h > 0,
        arr.shape[2] == 4,
        has_alpha_0,
        has_alpha_255,
        valid_bbox,
        not_full_opaque,
        wheel_square_ok,
        stage13["failed_count"] == 0,
    ])

    return {
        "passed": passed,
        "width": int(w),
        "height": int(h),
        "mode": "RGBA",
        "has_alpha_0": has_alpha_0,
        "has_alpha_255": has_alpha_255,
        "transparent_pct": round(pct_trans, 2),
        "opaque_pct": round(pct_opaque, 2),
        "fg_bbox_in_sprite": [int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)] if valid_bbox else None,
        "br_low_alpha_px": br_trans_blob_px,
        "wheel_square_ok": wheel_square_ok,
        "stage13_status": stage13["overall_status"],
        "white_halo_pct": stage13["diagnostics"].get("white_halo_pct", 0.0),
    }


def make_checker_tile(w: int, h: int, sq: int = 16) -> np.ndarray:
    yy, xx = np.indices((h, w))
    grid = ((xx // sq) + (yy // sq)) % 2 == 0
    bg = np.empty((h, w, 3), dtype=np.uint8)
    bg[grid] = (205, 205, 212)
    bg[~grid] = (155, 155, 165)
    return bg


def composite_on_bg(rgba: np.ndarray, bg_rgb: Tuple[int, int, int] | str, size: Tuple[int, int]) -> np.ndarray:
    tw, th = size
    h, w = rgba.shape[:2]
    scale = min((tw - 16) / max(w, 1), (th - 16) / max(h, 1))
    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    resized = np.array(Image.fromarray(rgba, mode="RGBA").resize((nw, nh), Image.Resampling.LANCZOS))

    if bg_rgb == "checker":
        canvas = make_checker_tile(tw, th, 14)
    else:
        canvas = np.full((th, tw, 3), bg_rgb, dtype=np.uint8)

    ox = (tw - nw) // 2
    oy = (th - nh) // 2
    a = resized[:, :, 3:4].astype(np.float32) / 255.0
    fg = resized[:, :, :3].astype(np.float32)
    dst = canvas[oy : oy + nh, ox : ox + nw].astype(np.float32)
    canvas[oy : oy + nh, ox : ox + nw] = np.clip(a * fg + (1.0 - a) * dst, 0, 255).astype(np.uint8)
    return canvas


def build_backdrop_sheet(items: List[Dict[str, Any]], mode: str | Tuple[int, int, int], out_path: Path, title: str) -> None:
    cols = 4
    cell_w, cell_h = 460, 320
    rows = (len(items) + cols - 1) // cols
    header_h = 54
    sheet = np.full((header_h + rows * cell_h, cols * cell_w, 3), (28, 30, 36), dtype=np.uint8)
    cv2.putText(sheet, title, (18, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (240, 240, 245), 2, cv2.LINE_AA)

    for idx, item in enumerate(items):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell_w, header_h + r * cell_h
        rgba = load_rgba(Path(item["cleaned_path"]))
        tile = composite_on_bg(rgba, mode, (cell_w - 16, cell_h - 52))
        sheet[y0 + 8 : y0 + 8 + tile.shape[0], x0 + 8 : x0 + 8 + tile.shape[1]] = tile
        label = f"{item['out_name']} ({item['validation']['width']}x{item['validation']['height']}) [{item['status'].upper()}]"
        col = (120, 235, 140) if item["status"] == "approved" else (255, 200, 90)
        cv2.putText(sheet, label[:52], (x0 + 12, y0 + cell_h - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1, cv2.LINE_AA)

    Image.fromarray(sheet, mode="RGB").save(str(out_path))


def build_br_before_after_sheet(records: List[Dict[str, Any]], out_path: Path) -> None:
    """Compare raw source BR corner & rim crop before vs after Phase 3 cleanup on dark backdrop."""
    cols = 4
    rows = (len(records) + cols - 1) // cols
    cell_w, cell_h = 420, 220
    header_h = 48
    sheet = np.full((header_h + rows * cell_h, cols * cell_w, 3), (20, 22, 26), dtype=np.uint8)
    cv2.putText(sheet, "Phase 3 Cleanup Proof: Left=Raw Alpha*2.5 / Right=Cleaned RGB+Alpha (Tyre/Edge + BR)", (16, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (235, 240, 250), 2, cv2.LINE_AA)

    for idx, item in enumerate(records):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell_w, header_h + r * cell_h
        raw = load_rgba(SRC_COPIES / item["src_name"])
        clean = load_rgba(Path(item["cleaned_path"]))

        # Left pane: BR 180x180 amplified raw alpha showing sparkle that existed in source
        rh, rw = raw.shape[:2]
        br_a = raw[max(0, rh - 180) :, max(0, rw - 180) :, 3]
        br_vis = np.clip(br_a.astype(np.float32) * 3.0, 0, 255).astype(np.uint8)
        br_rgb = np.stack([br_vis, np.where(br_a > 0, 60, 0).astype(np.uint8), br_vis], axis=2)
        br_sm = np.array(Image.fromarray(br_rgb).resize((180, 160), Image.Resampling.NEAREST))

        # Right pane: Clean sprite over deep dark charcoal (20,24,28)
        cl_tile = composite_on_bg(clean, (20, 24, 28), (200, 160))

        sheet[y0 + 10 : y0 + 170, x0 + 12 : x0 + 192] = br_sm
        sheet[y0 + 10 : y0 + 170, x0 + 206 : x0 + 406] = cl_tile
        lbl = f"{item['out_name']} | halo {item['cleanup']['white_halo_pct_before']}->{item['cleanup']['white_halo_pct_after']}%"
        cv2.putText(sheet, lbl[:56], (x0 + 12, y0 + cell_h - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (160, 230, 255), 1, cv2.LINE_AA)

    Image.fromarray(sheet, mode="RGB").save(str(out_path))


def main() -> None:
    print("=== Dump Truck Phase 3-7 Processing & Export ===")

    # Verify all 20 original download files match Phase 1 source copies intact
    src_files = sorted(SRC_DOWNLOADS.glob("*.png"))
    if len(src_files) != 20:
        raise RuntimeError(f"Expected 20 source files, got {len(src_files)}")

    manifest_entries: List[Dict[str, Any]] = []
    review_entries: List[Dict[str, Any]] = []
    rejected_entries: List[Dict[str, Any]] = []
    cleaned_records: List[Dict[str, Any]] = []

    for rule in ROUTING_TABLE:
        src_path = SRC_COPIES / rule["src_name"]
        if not src_path.exists():
            raise FileNotFoundError(f"Missing source copy: {src_path}")

        src_sha = compute_sha256(src_path)
        dl_sha = compute_sha256(SRC_DOWNLOADS / rule["src_name"])
        if src_sha != dl_sha:
            raise RuntimeError(f"Source checksum mismatch on {rule['src_name']}")

        raw_rgba = load_rgba(src_path)
        is_multi = rule.get("split_mode") == "multi_part_3"
        step1_rgba, spk_info = remove_corner_sparkles_and_dust(raw_rgba, preserve_multi_object=is_multi)

        if is_multi:
            parts = extract_multi_part_3(step1_rgba)
            for part_name, part_rgba, orig_bbox in parts:
                decontam_rgba, decontam_info = decontaminate_white_matte(part_rgba)
                cleaned_p = CLEANED_DIR / f"{part_name}.png"
                save_rgba(decontam_rgba, cleaned_p)

                if part_name == "rear_bumper_2d":
                    dest_p = NEEDS_REVIEW_DIR / rule["out_name"]
                    save_rgba(decontam_rgba, dest_p)
                    val = validate_rgba_sprite(dest_p, is_wheel=False)
                    rec = {
                        "filename": rule["out_name"],
                        "original_source_filename": rule["src_name"],
                        "source_sha256": src_sha,
                        "source_part_bbox": orig_bbox,
                        "component_category": rule["category"],
                        "flutter_subdir": rule["flutter_subdir"],
                        "status": "needs_review",
                        "reason": rule["reason"],
                        "cleaned_path": str(cleaned_p),
                        "routed_path": str(dest_p),
                        "sparkle_cleanup": spk_info,
                        "cleanup": decontam_info,
                        "validation": val,
                        "out_name": rule["out_name"],
                        "src_name": rule["src_name"],
                    }
                    review_entries.append(rec)
                    cleaned_records.append(rec)
                    save_json_path = META_DIR / f"{Path(rule['out_name']).stem}.json"
                    save_json_path.write_text(json.dumps(rec, indent=2), encoding="utf-8")
                    print(f"[NEEDS_REVIEW] {rule['out_name']} ({val['width']}x{val['height']}) halo {decontam_info['white_halo_pct_before']}%->{decontam_info['white_halo_pct_after']}%")
                else:
                    rej_p = REJECTED_DIR / f"rejected_{part_name}.png"
                    save_rgba(decontam_rgba, rej_p)
                    rejected_entries.append({
                        "original_source_filename": f"{rule['src_name']} [{part_name}]",
                        "rejected_filename": rej_p.name,
                        "source_sha256": src_sha,
                        "source_part_bbox": orig_bbox,
                        "status": "rejected",
                        "reason": "3/4 angled component detail extracted from 3-part sheet (fails strict 2D side-view requirement).",
                    })
                    print(f"[REJECTED split part] {rej_p.name} bbox={orig_bbox}")
            continue

        # Standard single-asset path
        decontam_rgba, decontam_info = decontaminate_white_matte(step1_rgba)

        if rule["status"] == "rejected":
            rej_p = REJECTED_DIR / rule["out_name"]
            save_rgba(decontam_rgba, rej_p)
            rejected_entries.append({
                "original_source_filename": rule["src_name"],
                "rejected_filename": rule["out_name"],
                "source_sha256": src_sha,
                "component_category": rule["category"],
                "status": "rejected",
                "reason": rule["reason"],
                "sparkle_cleanup": spk_info,
            })
            print(f"[REJECTED] {rule['src_name']} -> {rule['out_name']}")
            continue

        # Approved single component
        is_wheel = bool(rule.get("is_wheel", False))
        cropped_rgba, crop_info = crop_conservatively(decontam_rgba, pad=16, is_wheel=is_wheel)
        cleaned_p = CLEANED_DIR / rule["out_name"]
        approved_p = APPROVED_DIR / rule["out_name"]
        pkg_p = EXPORT_PKG_DIR / rule["flutter_subdir"] / rule["out_name"]

        save_rgba(cropped_rgba, cleaned_p)
        save_rgba(cropped_rgba, approved_p)
        shutil.copy2(approved_p, pkg_p)

        val = validate_rgba_sprite(pkg_p, is_wheel=is_wheel)
        if not val["passed"]:
            raise RuntimeError(f"Automated validation FAILED on approved sprite {rule['out_name']}: {val}")

        entry = {
            "filename": rule["out_name"],
            "out_name": rule["out_name"],
            "src_name": rule["src_name"],
            "original_source_filename": rule["src_name"],
            "source_sha256": src_sha,
            "export_sha256": compute_sha256(pkg_p),
            "component_category": rule["category"],
            "flutter_destination_subdir": rule["flutter_subdir"],
            "status": "approved",
            "reason": rule["reason"],
            "width": val["width"],
            "height": val["height"],
            "color_mode": "RGBA",
            "alpha_channel": True,
            "bounding_box": val["fg_bbox_in_sprite"],
            "source_fg_bbox": crop_info["source_fg_bbox"],
            "crop_info": crop_info,
            "sparkle_cleanup": spk_info,
            "cleanup": decontam_info,
            "validation": val,
            "cleaned_path": str(cleaned_p),
            "approved_path": str(approved_p),
            "export_package_relpath": f"{rule['flutter_subdir']}/{rule['out_name']}",
            "manual_review_notes": "",
            "pivot_guidance": "Pending Phase 9 visual assembly verification against Master Reference.",
        }
        manifest_entries.append(entry)
        cleaned_records.append(entry)
        (META_DIR / f"{Path(rule['out_name']).stem}.json").write_text(json.dumps(entry, indent=2), encoding="utf-8")
        print(
            f"[APPROVED] {rule['out_name']} ({val['width']}x{val['height']}, {rule['flutter_subdir']}/) "
            f"| spk_rm={spk_info['br_sparkle_removed_px']}px | halo {decontam_info['white_halo_pct_before']}%->{decontam_info['white_halo_pct_after']}% "
            f"| opaque_changed={decontam_info['opaque_pixels_changed']}"
        )

    # Save previews (dark, light, checker, before/after zoom)
    build_backdrop_sheet(cleaned_records, (18, 22, 26), PREVIEWS_DIR / "phase6_dark_background_preview.png", "Phase 6 QC: Dark Background Preview (Approved + Needs Review)")
    build_backdrop_sheet(cleaned_records, (245, 245, 248), PREVIEWS_DIR / "phase6_light_background_preview.png", "Phase 6 QC: Light Background Preview (Approved + Needs Review)")
    build_backdrop_sheet(cleaned_records, "checker", PREVIEWS_DIR / "phase6_checker_preview.png", "Phase 6 QC: Transparency Checkerboard Preview (Inspection Only)")
    build_br_before_after_sheet(cleaned_records, PREVIEWS_DIR / "phase3_cleanup_before_after.png")

    # Build export manifest & root manifest
    manifest = {
        "package_name": "dump_truck_approved_sprites",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source_directory": str(SRC_DOWNLOADS),
        "total_source_images": 20,
        "approved_count": len(manifest_entries),
        "needs_review_count": len(review_entries),
        "rejected_count": len(rejected_entries),
        "sprites": manifest_entries,
        "needs_review_items": review_entries,
        "rejected_items": rejected_entries,
    }
    (EXPORT_PKG_DIR / "dump_truck_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (BASE_OUT / "dump_truck_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    shutil.copy2(EXPORT_PKG_DIR / "dump_truck_manifest.json", EXPORT_PKG_DIR / "metadata" / "dump_truck_manifest.json")

    print("\nSummary:")
    print(f"  Approved:     {len(manifest_entries)}")
    print(f"  Needs review: {len(review_entries)}")
    print(f"  Rejected:     {len(rejected_entries)} (including split parts)")
    print(f"  Manifest:     {EXPORT_PKG_DIR / 'dump_truck_manifest.json'}")


if __name__ == "__main__":
    main()
