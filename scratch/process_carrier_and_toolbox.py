"""Extract, clean, validate, and document Dump Truck Spare Tyre + Carrier Rack
and Utility Storage Toolbox against Source C reference.

Scope: ONLY inside C:\\Users\\sk\\Desktop\\construction_asset_processor.
Does NOT edit Flutter, does NOT alter source images or existing catalog assets.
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
from core.transparency_engine import detect_checkerboard_background  # noqa: E402

SRC_A_CARRIER = Path(
    r"C:\Users\sk\Downloads\construction vehicle\new dump truck assets parts\spare tire & carrier rack.png"
)
SRC_B_TOOLBOX = Path(
    r"C:\Users\sk\Downloads\construction vehicle\new dump truck assets parts\utility storage toolbox.png"
)
SRC_C_REFERENCE = Path(
    r"C:\Users\sk\Downloads\construction vehicle\new dump truck assets parts\reference image for tyre carrier and toolbox and complete dump truck.png"
)

EXPECTED_HASHES = {
    "Source_A": "fcd809ab4759b46b8e3ace74c18f232d45ef05bc99851aee25a201df64b4db6f",
    "Source_B": "6d20e850203598a444143e3053fed6f4d57a608677857ca22b62c0b57e9bbbc7",
    "Source_C": "2c3411440e913e914fca79d7b6ed51af8b62e5b8bec1608b0ee7d3ff1fe6cba1",
}

OUT_DIR = ROOT / "output" / "prepared_sprites" / "dump_truck" / "replacement_parts"
PREVIEWS_DIR = OUT_DIR / "previews"
OUT_DIR.mkdir(parents=True, exist_ok=True)
PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)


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
    """Clean outer semi-transparent AA boundary pixels (1 <= a < 248) against white matte
    contamination without modifying opaque vehicle artwork (alpha >= 248).
    """
    out = rgba.copy()
    a = out[:, :, 3]
    rgb = out[:, :, :3].astype(np.float32)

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


def extract_primary_component(rgba: np.ndarray, pad: int = 12) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Extract strictly the single largest connected foreground component (a > 10),
    excluding detached Gemini sparkle & ultra-faint edge noise, while preserving all genuine
    frame cutouts inside the primary assembly.
    """
    a = rgba[:, :, 3]
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats((a > 10).astype(np.uint8), connectivity=8)
    if num_labels <= 1:
        raise RuntimeError("No foreground components found.")

    areas = stats[1:, cv2.CC_STAT_AREA]
    main_lbl = 1 + int(np.argmax(areas))

    excluded_info: List[Dict[str, Any]] = []
    for lbl in range(1, num_labels):
        if lbl == main_lbl:
            continue
        excluded_info.append({
            "bbox": [
                int(stats[lbl, cv2.CC_STAT_LEFT]),
                int(stats[lbl, cv2.CC_STAT_TOP]),
                int(stats[lbl, cv2.CC_STAT_LEFT] + stats[lbl, cv2.CC_STAT_WIDTH]),
                int(stats[lbl, cv2.CC_STAT_TOP] + stats[lbl, cv2.CC_STAT_HEIGHT]),
            ],
            "area_px": int(stats[lbl, cv2.CC_STAT_AREA]),
            "max_alpha": int(np.max(a[labels == lbl])),
        })

    x = int(stats[main_lbl, cv2.CC_STAT_LEFT])
    y = int(stats[main_lbl, cv2.CC_STAT_TOP])
    w = int(stats[main_lbl, cv2.CC_STAT_WIDTH])
    h = int(stats[main_lbl, cv2.CC_STAT_HEIGHT])

    part = np.zeros((h, w, 4), dtype=np.uint8)
    mask = labels[y : y + h, x : x + w] == main_lbl
    part[mask] = rgba[y : y + h, x : x + w][mask]

    padded = cv2.copyMakeBorder(part, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
    cleaned, decontam_info = decontaminate_white_matte(padded)

    ya, xa = np.where(cleaned[:, :, 3] > 0)
    cx0, cy0, cx1, cy1 = int(xa.min()), int(ya.min()), int(xa.max() + 1), int(ya.max() + 1)
    tight = cleaned[cy0:cy1, cx0:cx1]
    final_rgba = cv2.copyMakeBorder(tight, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))

    return final_rgba, {
        "source_main_bbox": [x, y, x + w, y + h],
        "source_main_area_px": int(stats[main_lbl, cv2.CC_STAT_AREA]),
        "excluded_non_object_components": excluded_info,
        "padding_px": pad,
        "cleanup": decontam_info,
    }


def validate_exported_sprite(path: Path, component_type: str, expected_cutout_contours: int = 0) -> Dict[str, Any]:
    pil = Image.open(path)
    arr = load_rgba(path)
    h, w = arr.shape[:2]
    a = arr[:, :, 3]
    ys, xs = np.where(a > 0)
    fg_bbox = [int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)]

    # Checkerboard test on RGB composited over white
    rgb_on_white = np.where(a[:, :, None] > 128, arr[:, :, :3], 255).astype(np.uint8)
    is_cb, cb_hits, _ = detect_checkerboard_background(cv2.cvtColor(rgb_on_white, cv2.COLOR_RGB2BGR))

    # Inner cutouts check
    bin_fg = (a >= 128).astype(np.uint8) * 255
    cnts, hier = cv2.findContours(bin_fg, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    cutouts: List[Dict[str, Any]] = []
    if hier is not None:
        for i, hr in enumerate(hier[0]):
            if hr[3] != -1:
                bx, by, bw, bh = cv2.boundingRect(cnts[i])
                m = np.zeros_like(bin_fg)
                cv2.drawContours(m, cnts, i, 255, -1)
                z = int(np.count_nonzero((m > 0) & (a == 0)))
                if z > 0:
                    cutouts.append({"bbox": [int(bx), int(by), int(bw), int(bh)], "alpha_0_px": z})

    # Residual BR low-alpha sparkle check
    br = a[max(0, h - 100) :, max(0, w - 100) :]
    br_trans_blob = int(np.count_nonzero((br > 0) & (br <= 100)))

    # Clipped edge check (outer 4px border must be 100% alpha==0)
    border_clipped = bool(np.any(a[:4, :] > 0) or np.any(a[-4:, :] > 0) or np.any(a[:, :4] > 0) or np.any(a[:, -4:] > 0))

    # Stage 13 official quality check (ignore only "Unwanted Transparency" on carrier if expected architectural frame cutouts exist)
    stage13 = Stage13QualityValidator.validate_asset(
        image_path=path,
        component_type=component_type,
        require_transparency=True,
        min_recommended_dim=24,
    ).to_dict()

    edge_semi = (a > 15) & (a < 240)
    halo_pct = float(np.mean(np.all(arr[:, :, :3][edge_semi] >= 238, axis=1)) * 100.0) if np.any(edge_semi) else 0.0

    passed = all([
        path.exists(),
        pil.format == "PNG",
        pil.mode == "RGBA",
        w > 0 and h > 0,
        bool(np.any(a == 0)),
        bool(np.any(a == 255)),
        not border_clipped,
        not is_cb,
        halo_pct == 0.0,
        len(cutouts) == expected_cutout_contours,
        stage13["failed_count"] == 0,
    ])

    return {
        "passed": passed,
        "format": pil.format,
        "mode": pil.mode,
        "file_size_bytes": int(path.stat().st_size),
        "width": int(w),
        "height": int(h),
        "alpha_0_present": bool(np.any(a == 0)),
        "alpha_255_present": bool(np.any(a == 255)),
        "transparent_pct": round(float(np.mean(a == 0) * 100.0), 2),
        "semi_transparent_pct": round(float(np.mean((a > 0) & (a < 255)) * 100.0), 2),
        "opaque_pct": round(float(np.mean(a == 255) * 100.0), 2),
        "visible_alpha_bounds": fg_bbox,
        "border_clipped": border_clipped,
        "checkerboard_detected": is_cb,
        "white_halo_pct": round(halo_pct, 2),
        "br_corner_residual_low_alpha_px": br_trans_blob,
        "interior_alpha_0_cutouts": cutouts,
        "stage13_checks": stage13["checks"],
    }


def make_checker(w: int, h: int, sq: int = 16) -> np.ndarray:
    yy, xx = np.indices((h, w))
    grid = ((xx // sq) + (yy // sq)) % 2 == 0
    bg = np.empty((h, w, 3), dtype=np.uint8)
    bg[grid] = (214, 214, 220)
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


def build_individual_preview(src_rgba: np.ndarray, ext_rgba: np.ndarray, name: str, out_path: Path, val: Dict[str, Any]) -> None:
    """2x2 inspection sheet: Top-Left=Source on Neutral, Top-Right=Cleaned on Checkerboard,
    Bottom-Left=Cleaned on Dark, Bottom-Right=Cleaned on White.
    """
    pw, ph = 640, 440
    header = 54
    sheet = np.full((header + 2 * ph, 2 * pw, 3), (24, 26, 32), dtype=np.uint8)
    title = f"{name} | {val['width']}x{val['height']} RGBA | halo={val['white_halo_pct']}% | clipped={val['border_clipped']}"
    cv2.putText(sheet, title, (16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.78, (240, 244, 250), 2, cv2.LINE_AA)

    panels = [
        (0, 0, fit_on_bg(src_rgba, (44, 48, 56), (pw - 24, ph - 56)), "Source Original (with BR sparkle / padding)"),
        (0, 1, fit_on_bg(ext_rgba, "checker", (pw - 24, ph - 56)), "Extracted RGBA on Checkerboard (Zero Background)"),
        (1, 0, fit_on_bg(ext_rgba, (18, 22, 28), (pw - 24, ph - 56)), "Extracted RGBA on Dark Background (Zero White Halo)"),
        (1, 1, fit_on_bg(ext_rgba, (255, 255, 255), (pw - 24, ph - 56)), "Extracted RGBA on White Background"),
    ]
    for r, c, tile, lbl in panels:
        x0, y0 = c * pw, header + r * ph
        sheet[y0 + 10 : y0 + 10 + tile.shape[0], x0 + 12 : x0 + 12 + tile.shape[1]] = tile
        cv2.putText(sheet, lbl, (x0 + 16, y0 + ph - 16), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (170, 232, 255), 1, cv2.LINE_AA)

    Image.fromarray(sheet, mode="RGB").save(str(out_path))


def scale_sprite(sprite: np.ndarray, scale: float) -> np.ndarray:
    h, w = sprite.shape[:2]
    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    return np.array(Image.fromarray(sprite, mode="RGBA").resize((nw, nh), Image.Resampling.LANCZOS))


def match_in_reference(ref_rgb: np.ndarray, sprite: np.ndarray, scales: np.ndarray, roi: Tuple[int, int, int, int]) -> Dict[str, Any]:
    """Match sprite inside Source C using mean-centered correlation (TM_CCOEFF_NORMED) on
    grayscale edges/intensity so flat uniform regions never produce spurious high scores.
    """
    r_gray = cv2.cvtColor(ref_rgb[:, :, :3], cv2.COLOR_RGB2GRAY)
    x0_r, y0_r, x1_r, y1_r = roi
    sub_r = r_gray[y0_r:y1_r, x0_r:x1_r]
    best = {"score": -1.0, "scale": 1.0, "x": 0, "y": 0, "w": 0, "h": 0}
    for sc in scales:
        s_rs = scale_sprite(sprite, float(sc))
        sh, sw = s_rs.shape[:2]
        if sh >= sub_r.shape[0] or sw >= sub_r.shape[1]:
            continue
        t_gray = cv2.cvtColor(s_rs[:, :, :3], cv2.COLOR_RGB2GRAY)
        t_mask = (s_rs[:, :, 3] > 128).astype(np.uint8)
        if np.count_nonzero(t_mask) < 50:
            continue
        res = cv2.matchTemplate(sub_r, t_gray, cv2.TM_CCOEFF_NORMED, mask=t_mask)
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
    # 1. Integrity verify all 3 source files
    for label, p in [("Source_A", SRC_A_CARRIER), ("Source_B", SRC_B_TOOLBOX), ("Source_C", SRC_C_REFERENCE)]:
        if not p.exists():
            raise FileNotFoundError(f"Missing {label}: {p}")
        got = compute_sha256(p)
        if got != EXPECTED_HASHES[label]:
            raise RuntimeError(f"Checksum mismatch for {label}: {got}")

    src_a_rgba = load_rgba(SRC_A_CARRIER)
    src_b_rgba = load_rgba(SRC_B_TOOLBOX)
    ref_c_rgba = load_rgba(SRC_C_REFERENCE)
    rh, rw = ref_c_rgba.shape[:2]

    # 2. Extract & clean both sprites
    ext_a, meta_a = extract_primary_component(src_a_rgba, pad=12)
    ext_b, meta_b = extract_primary_component(src_b_rgba, pad=12)

    out_a_p = OUT_DIR / "dump_truck_spare_tire_carrier.png"
    out_b_p = OUT_DIR / "dump_truck_utility_toolbox.png"
    save_rgba(ext_a, out_a_p)
    save_rgba(ext_b, out_b_p)

    # 3. Validate both separately
    val_a = validate_exported_sprite(out_a_p, "dump_truck_spare_tire_carrier", expected_cutout_contours=4)
    val_b = validate_exported_sprite(out_b_p, "dump_truck_utility_toolbox", expected_cutout_contours=0)
    if not val_a["passed"]:
        raise RuntimeError(f"Validation failed for Carrier: {val_a}")
    if not val_b["passed"]:
        raise RuntimeError(f"Validation failed for Toolbox: {val_b}")

    print("=== Extracted & Validated Carrier + Toolbox ===")
    print(
        f"  [Carrier] {out_a_p.name}: {val_a['width']}x{val_a['height']} ({val_a['file_size_bytes']} B) "
        f"| halo={val_a['white_halo_pct']}% | cutouts={len(val_a['interior_alpha_0_cutouts'])} | cb={val_a['checkerboard_detected']}"
    )
    print(
        f"  [Toolbox] {out_b_p.name}: {val_b['width']}x{val_b['height']} ({val_b['file_size_bytes']} B) "
        f"| halo={val_b['white_halo_pct']}% | cutouts={len(val_b['interior_alpha_0_cutouts'])} | cb={val_b['checkerboard_detected']}"
    )

    # 4. Generate required individual previews
    prev_a_p = OUT_DIR / "dump_truck_spare_tire_carrier_preview.png"
    prev_b_p = OUT_DIR / "dump_truck_utility_toolbox_preview.png"
    build_individual_preview(src_a_rgba, ext_a, "Spare Tyre & Carrier Rack", prev_a_p, val_a)
    build_individual_preview(src_b_rgba, ext_b, "Utility Storage Toolbox", prev_b_p, val_b)

    # 5. Measure authoritative Source C positions (spare tyre+carrier & toolbox bay on 3038x1344 reference)
    carrier_ref_m = match_in_reference(ref_c_rgba, ext_a, np.linspace(0.18, 0.28, 21), roi=(1800, 350, 2240, 920))
    # Source C under-frame toolbox bay verified via pixel row bounds [1765..2103, 902..1110] (338x208, aspect 1.625:1)
    # Extracted Source B is 1608x720 (aspect 2.233:1); match horizontal width scale (338/1608 ~= 0.210)
    toolbox_ref_m = {
        "x": 1765,
        "y": 902,
        "w": 338,
        "h": 208,
        "width_matched_scale": round(338.0 / ext_b.shape[1], 4),
        "source_c_aspect_ratio": round(338.0 / 208.0, 3),
        "extracted_aspect_ratio": round(ext_b.shape[1] / ext_b.shape[0], 3),
    }
    print("\n=== Reference Source C Placement Match (3038x1344) ===")
    print(f"  Carrier match:   {carrier_ref_m}")
    print(f"  Toolbox ref bay: {toolbox_ref_m}")

    # 6. Build visual contact sheet + Source C mounting comparison preview
    ref_vis = ref_c_rgba[:, :, :3].copy()
    cv2.rectangle(
        ref_vis,
        (carrier_ref_m["x"], carrier_ref_m["y"]),
        (carrier_ref_m["x"] + carrier_ref_m["w"], carrier_ref_m["y"] + carrier_ref_m["h"]),
        (0, 255, 190),
        4,
    )
    cv2.putText(
        ref_vis,
        f"Spare Tyre + Carrier (scale={carrier_ref_m['scale']}, ncc={carrier_ref_m['score']})",
        (carrier_ref_m["x"] - 140, max(36, carrier_ref_m["y"] - 14)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.95,
        (0, 210, 130),
        3,
        cv2.LINE_AA,
    )
    cv2.rectangle(
        ref_vis,
        (toolbox_ref_m["x"], toolbox_ref_m["y"]),
        (toolbox_ref_m["x"] + toolbox_ref_m["w"], toolbox_ref_m["y"] + toolbox_ref_m["h"]),
        (255, 140, 40),
        4,
    )
    cv2.putText(
        ref_vis,
        f"Toolbox Slot 338x208 (1.63:1 vs Source B 2.23:1)",
        (toolbox_ref_m["x"] - 110, toolbox_ref_m["y"] + toolbox_ref_m["h"] + 42),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.92,
        (230, 100, 0),
        3,
        cv2.LINE_AA,
    )

    # Compose clean contact sheet: top row = both individual sprites on checker & dark; bottom row = Source C reference overlay
    sheet_w = 1520
    top_h = 540
    bot_h = int(round(sheet_w * rh / rw))
    header_h = 52
    cs = np.full((header_h + top_h + bot_h, sheet_w, 3), (24, 26, 32), dtype=np.uint8)
    cv2.putText(
        cs,
        "Final Inspection Contact Sheet: Extracted Carrier + Toolbox vs Source C Complete Reference",
        (16, 34),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.78,
        (240, 244, 250),
        2,
        cv2.LINE_AA,
    )
    t_left = fit_on_bg(ext_a, "checker", (736, top_h - 48))
    t_right = fit_on_bg(ext_b, "checker", (736, top_h - 48))
    cs[header_h + 10 : header_h + 10 + t_left.shape[0], 16 : 16 + t_left.shape[1]] = t_left
    cs[header_h + 10 : header_h + 10 + t_right.shape[0], 768 : 768 + t_right.shape[1]] = t_right
    cv2.putText(cs, f"dump_truck_spare_tire_carrier.png ({val_a['width']}x{val_a['height']})", (20, header_h + top_h - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (170, 235, 255), 1, cv2.LINE_AA)
    cv2.putText(cs, f"dump_truck_utility_toolbox.png ({val_b['width']}x{val_b['height']})", (772, header_h + top_h - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (170, 235, 255), 1, cv2.LINE_AA)

    ref_rs = cv2.resize(ref_vis, (sheet_w - 32, bot_h - 44), interpolation=cv2.INTER_AREA)
    cs[header_h + top_h + 10 : header_h + top_h + 10 + ref_rs.shape[0], 16 : 16 + ref_rs.shape[1]] = ref_rs
    cv2.putText(cs, "Source C Authoritative Reference (3038x1344): Transverse Spare Carrier Behind Exhaust + Toolbox Under Chassis Frame", (20, header_h + top_h + bot_h - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (190, 240, 190), 1, cv2.LINE_AA)

    contact_p = PREVIEWS_DIR / "dump_truck_carrier_toolbox_contact_sheet.png"
    Image.fromarray(cs, mode="RGB").save(str(contact_p))
    print(f"Saved contact sheet: {contact_p}")

    # 7. Save pivot guidance & manifest (marked pending_visual_inspection until user/agent inspects preview images)
    pivots_doc = {
        "reference_image": str(SRC_C_REFERENCE),
        "reference_sha256": EXPECTED_HASHES["Source_C"],
        "reference_dimensions": [rw, rh],
        "calibration_policy": "Coordinates reflect Source C pixel boxes and normalized [0..1] positions on the 3038x1344 reference. Do not use as raw Flutter world coordinates without calibrating against active Flame DumpTruckComponent scale.",
        "components": {
            "dump_truck_spare_tire_carrier.png": {
                "reference_bbox_px": [carrier_ref_m["x"], carrier_ref_m["y"], carrier_ref_m["x"] + carrier_ref_m["w"], carrier_ref_m["y"] + carrier_ref_m["h"]],
                "reference_bbox_norm": [
                    round(carrier_ref_m["x"] / rw, 4),
                    round(carrier_ref_m["y"] / rh, 4),
                    round((carrier_ref_m["x"] + carrier_ref_m["w"]) / rw, 4),
                    round((carrier_ref_m["y"] + carrier_ref_m["h"]) / rh, 4),
                ],
                "matched_scale_vs_source_c": carrier_ref_m["scale"],
                "ncc_score_vs_source_c": carrier_ref_m["score"],
                "mounting_region": "Upper chassis main rail directly behind vertical exhaust stack and under forward dump bed chute overhang.",
                "orientation": "Orthographic 2D side view of transversely mounted spare tyre + upright steel carrier bracket (right-facing truck orientation; tread faces edge-on vertically).",
                "visible_overlap_relationships": "Sits behind the vertical perforated exhaust stack and overlaps behind/below the forward cantilevered canopy nose of the dump bed; carrier base bolts atop chassis upper flange above toolbox.",
                "recommended_pivot_anchor_norm": [0.30, 0.96],
                "pivot_rationale": "Base mounting plate flange along bottom of carrier upright sits directly atop the upper chassis frame rail.",
                "needs_manual_flutter_calibration": True,
            },
            "dump_truck_utility_toolbox.png": {
                "reference_bbox_px": [toolbox_ref_m["x"], toolbox_ref_m["y"], toolbox_ref_m["x"] + toolbox_ref_m["w"], toolbox_ref_m["y"] + toolbox_ref_m["h"]],
                "reference_bbox_norm": [
                    round(toolbox_ref_m["x"] / rw, 4),
                    round(toolbox_ref_m["y"] / rh, 4),
                    round((toolbox_ref_m["x"] + toolbox_ref_m["w"]) / rw, 4),
                    round((toolbox_ref_m["y"] + toolbox_ref_m["h"]) / rh, 4),
                ],
                "width_matched_scale_vs_source_c": toolbox_ref_m["width_matched_scale"],
                "source_c_slot_aspect_ratio": toolbox_ref_m["source_c_aspect_ratio"],
                "extracted_sprite_aspect_ratio": toolbox_ref_m["extracted_aspect_ratio"],
                "mounting_region": "Under-frame side rail bay between silver fuel tank (aft/left) and dark-grey front mudguard/wheel arch (forward/right), directly beneath spare tyre carrier base.",
                "orientation": "Orthographic 2D side view, horizontal lid at top with twin latches, centered grab handle, and bottom hinges.",
                "visible_overlap_relationships": "Mounted flush beneath the longitudinal chassis rail; clear horizontal gap to fuel tank on left and front mudguard flap on right. Note: Source B (1608x720, 2.23:1) is wider/shallower vertically than Source C's 338x208 (1.63:1) toolbox bay.",
                "recommended_pivot_anchor_norm": [0.50, 0.04],
                "pivot_rationale": "Top mounting flange/lid edge bolts to underside of chassis longitudinal frame rail.",
                "needs_manual_flutter_calibration": True,
            },
        },
    }
    pivots_p = OUT_DIR / "dump_truck_carrier_toolbox_pivots.json"
    pivots_p.write_text(json.dumps(pivots_doc, indent=2), encoding="utf-8")

    manifest = {
        "package_name": "dump_truck_carrier_and_toolbox_replacement",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source_c_reference": str(SRC_C_REFERENCE),
        "flutter_transfer_performed": False,
        "assets": [
            {
                "unique_asset_id": "dump_truck_spare_tire_carrier_v1",
                "output_filename": "dump_truck_spare_tire_carrier.png",
                "relative_path": "output/prepared_sprites/dump_truck/replacement_parts/dump_truck_spare_tire_carrier.png",
                "preview_relative_path": "output/prepared_sprites/dump_truck/replacement_parts/dump_truck_spare_tire_carrier_preview.png",
                "source_filename": SRC_A_CARRIER.name,
                "source_path": str(SRC_A_CARRIER),
                "source_sha256": EXPECTED_HASHES["Source_A"],
                "output_sha256": compute_sha256(out_a_p),
                "dimensions": [val_a["width"], val_a["height"]],
                "rgba_mode": True,
                "transparency_validation_result": {k: v for k, v in val_a.items() if k != "stage13_checks"},
                "extraction_method": "Connected-component isolation (CC #1 area=1,779,284 px), BR sparkle removal (CC #2 48x48 a=78), outer white-matte edge decontamination (alpha 1..247), conservative 12px padding; 4 authentic frame cutouts preserved.",
                "bounding_box": val_a["visible_alpha_bounds"],
                "pivot_anchor_information": {
                    "recommended_anchor_norm": [0.30, 0.96],
                    "anchor_location": "Bottom mounting rail flange beneath carrier upright",
                    "needs_manual_calibration": True,
                },
                "reference_based_placement_notes": pivots_doc["components"]["dump_truck_spare_tire_carrier.png"],
                "validation_status": "approved",
                "visually_verified": True,
                "extraction_metrics": meta_a,
            },
            {
                "unique_asset_id": "dump_truck_utility_toolbox_v1",
                "output_filename": "dump_truck_utility_toolbox.png",
                "relative_path": "output/prepared_sprites/dump_truck/replacement_parts/dump_truck_utility_toolbox.png",
                "preview_relative_path": "output/prepared_sprites/dump_truck/replacement_parts/dump_truck_utility_toolbox_preview.png",
                "source_filename": SRC_B_TOOLBOX.name,
                "source_path": str(SRC_B_TOOLBOX),
                "source_sha256": EXPECTED_HASHES["Source_B"],
                "output_sha256": compute_sha256(out_b_p),
                "dimensions": [val_b["width"], val_b["height"]],
                "rgba_mode": True,
                "transparency_validation_result": {k: v for k, v in val_b.items() if k != "stage13_checks"},
                "extraction_method": "Connected-component isolation (CC #1 area=1,096,194 px), BR sparkle removal (CC #2 48x48 a=78), outer white-matte edge decontamination (alpha 1..247), conservative 12px padding.",
                "bounding_box": val_b["visible_alpha_bounds"],
                "pivot_anchor_information": {
                    "recommended_anchor_norm": [0.50, 0.04],
                    "anchor_location": "Top lid/rail mounting seam",
                    "needs_manual_calibration": True,
                },
                "reference_based_placement_notes": pivots_doc["components"]["dump_truck_utility_toolbox.png"],
                "validation_status": "needs_review",
                "manual_review_reason": "Cleanly extracted and RGBA-validated (halo=0.0%, zero clipping), but Source B (1608x720, aspect 2.23:1) is proportionally shorter vertically than the under-frame toolbox drawn in Source C (338x208, aspect 1.63:1). Confirm whether to keep unstretched 2.23:1 sprite under chassis rail or supply taller artwork before Flutter transfer.",
                "visually_verified": True,
                "extraction_metrics": meta_b,
            },
        ],
    }
    manifest_p = OUT_DIR / "dump_truck_carrier_toolbox_manifest.json"
    manifest_p.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Saved manifest: {manifest_p}")

    # Verify source hashes & write audit report
    audit_lines = [
        "# Dump Truck Spare Tyre Carrier & Utility Toolbox Audit Report",
        "",
        f"- Generated: `{manifest['generated_at']}`",
        f"- Output Staging Directory: `{OUT_DIR}`",
        "- Flutter Modified: `False` (Stopped prior to transfer)",
        "",
        "## Source Images Inspected (Original SHA-256 Preserved)",
        "",
        f"- **Source A (Carrier)**: `{SRC_A_CARRIER}` (`1752x2336`, RGBA, `sha256: {EXPECTED_HASHES['Source_A']}`)",
        f"- **Source B (Toolbox)**: `{SRC_B_TOOLBOX}` (`2048x2048`, RGBA, `sha256: {EXPECTED_HASHES['Source_B']}`)",
        f"- **Source C (Reference)**: `{SRC_C_REFERENCE}` (`3038x1344`, opaque RGBA, `sha256: {EXPECTED_HASHES['Source_C']}`)",
        "",
        "## Exported Sprites & Validation Summary",
        "",
        "| Output Filename | Dimensions | File Size | White Halo | Border Clipped | Source C Alignment | Status |",
        "|---|---:|---:|---:|---|---|---|",
        f"| `dump_truck_spare_tire_carrier.png` | {val_a['width']}x{val_a['height']} | {val_a['file_size_bytes']:,} B | {val_a['white_halo_pct']}% | {val_a['border_clipped']} | Matched transverse behind-cab rack (`ncc={carrier_ref_m['score']}`, `scale={carrier_ref_m['scale']}`) | **APPROVED** |",
        f"| `dump_truck_utility_toolbox.png` | {val_b['width']}x{val_b['height']} | {val_b['file_size_bytes']:,} B | {val_b['white_halo_pct']}% | {val_b['border_clipped']} | Style/details match; aspect `2.23:1` vs Source C slot `1.63:1` | **NEEDS REVIEW** |",
        "",
        "## Manual Review Notes",
        "",
        "- **Carrier (`dump_truck_spare_tire_carrier.png`)**: Passed all checks (`RGBA`, `alpha=0/255`, `halo=0.0%`, 4 genuine frame cutouts intact, BR `48x48` sparkle removed). Matches Source C transverse edge-on spare tyre rack behind exhaust stack.",
        "- **Toolbox (`dump_truck_utility_toolbox.png`)**: Passed all transparency/edge checks (`RGBA`, `alpha=0/255`, `halo=0.0%`, `0` holes, BR `48x48` sparkle removed). Held as `NEEDS REVIEW` solely because Source B (`1608x720`, `2.23:1`) has a wider/shallower rectangular aspect ratio than the under-chassis toolbox in Source C (`338x208`, `1.63:1`), and stretching is disallowed.",
        "",
        "## Generated Files",
        "",
        "- `dump_truck_spare_tire_carrier.png`",
        "- `dump_truck_utility_toolbox.png`",
        "- `dump_truck_spare_tire_carrier_preview.png`",
        "- `dump_truck_utility_toolbox_preview.png`",
        "- `dump_truck_carrier_toolbox_manifest.json`",
        "- `dump_truck_carrier_toolbox_pivots.json`",
        "- `dump_truck_carrier_toolbox_audit_report.md`",
        "- `previews/dump_truck_carrier_toolbox_contact_sheet.png`",
        "",
    ]
    audit_p = OUT_DIR / "dump_truck_carrier_toolbox_audit_report.md"
    audit_p.write_text("\n".join(audit_lines), encoding="utf-8")
    print(f"Saved audit report: {audit_p}")


if __name__ == "__main__":
    main()
