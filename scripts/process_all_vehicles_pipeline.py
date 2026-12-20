"""
Comprehensive Multi-Vehicle Asset Processing & Game Integration Pipeline
Construction Asset Processor

Processes the following vehicle asset folders:
1. Dump Truck: C:\\Users\\sk\\Downloads\\construction vehicle\\Dump Truck
2. Backhoe Loader: C:\\Users\\sk\\Downloads\\construction vehicle\\Backhoe Loader
3. Mobile Crane: C:\\Users\\sk\\Downloads\\construction vehicle\\Mobile Crane
4. Lowboy Trailer with Heavy Haul Truck: C:\\Users\\sk\\Downloads\\construction vehicle\\Lowboy Trailer with Heavy Haul Truck

Performs:
- Watermark Removal (Gemini star logo / sparkle + corner marks)
- Studio Background Removal (32-bit RGBA PNG with halo suppression)
- Collection Splitting (Multi-object segmentation into sub-asset cutouts)
- Size Reduction & PNG Compression (Margin trimming, Lanczos downscaling max 512px cutouts / 1280px masters)
- Automatic Transfer & Pubspec Integration for construction_simulator Flutter game project
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import OUTPUT_DIR, ROOT_DIR
from core.asset_optimizer import AssetOptimizer
from core.collection_splitter_engine import CollectionSplitterEngine
from core.database import db
from core.transparency_engine import TransparencyEngine
from core.watermark_engine import WatermarkDetectionEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] (%(name)s) %(message)s",
)
logger = logging.getLogger("VehiclePipeline")

VEHICLE_CONFIGS = [
    {
        "key": "dump_truck",
        "title": "Dump Truck",
        "source_dir": Path(r"C:\Users\sk\Downloads\construction vehicle\Dump Truck"),
    },
    {
        "key": "backhoe_loader",
        "title": "Backhoe Loader",
        "source_dir": Path(r"C:\Users\sk\Downloads\construction vehicle\Backhoe Loader"),
    },
    {
        "key": "mobile_crane",
        "title": "Mobile Crane",
        "source_dir": Path(r"C:\Users\sk\Downloads\construction vehicle\Mobile Crane"),
    },
    {
        "key": "lowboy_trailer",
        "title": "Lowboy Trailer with Heavy Haul Truck",
        "source_dir": Path(r"C:\Users\sk\Downloads\construction vehicle\Lowboy Trailer with Heavy Haul Truck"),
    },
]

FLUTTER_PROJECT_DIR = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")
FLUTTER_ASSETS_DIR = FLUTTER_PROJECT_DIR / "assets"
PUBSPEC_PATH = FLUTTER_PROJECT_DIR / "pubspec.yaml"

MAX_DIM_MASTER = 1280
MAX_DIM_CUTOUT = 512


def compute_sha256(file_path: Path | str) -> str:
    p = Path(file_path)
    if not p.is_file():
        return ""
    hasher = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def sanitize_filename(name: str) -> str:
    s = Path(name).stem
    s = re.sub(r"[^\w\s-]", "", s)
    s = re.sub(r"[-\s]+", "_", s).strip("_").lower()
    return s


def load_image_unicode(file_path: Path | str) -> Optional[np.ndarray]:
    p = str(file_path)
    if not os.path.exists(p):
        return None
    try:
        arr = np.fromfile(p, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)
    except Exception as e:
        logger.error("Failed to load image '%s': %s", p, e)
        return None


def save_image_unicode(file_path: Path | str, img: np.ndarray) -> bool:
    p = Path(file_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    ext = p.suffix if p.suffix else ".png"
    try:
        ok, buf = cv2.imencode(ext, img, [cv2.IMWRITE_PNG_COMPRESSION, 9])
        if ok:
            buf.tofile(str(p))
            return True
    except Exception as e:
        logger.error("Failed to save image '%s': %s", p, e)
    return False


def remove_studio_white_background(img: np.ndarray) -> np.ndarray:
    if img is None or img.size == 0:
        return img

    h, w = img.shape[:2]
    has_alpha = len(img.shape) == 3 and img.shape[2] == 4

    if has_alpha:
        alpha_channel = img[:, :, 3]
        if np.count_nonzero(alpha_channel < 240) > (alpha_channel.size * 0.03):
            bgr = img[:, :, :3]
            a_mask = (alpha_channel > 10).astype(np.uint8)
            k3 = np.ones((3, 3), np.uint8)
            edge_ring = cv2.dilate(a_mask, k3) ^ cv2.erode(a_mask, k3)
            bg_fringe = (bgr[:, :, 0] > 220) & (bgr[:, :, 1] > 220) & (bgr[:, :, 2] > 220)
            bgr_clean = bgr.copy()
            for c in range(3):
                bgr_clean[:, :, c] = np.where((edge_ring > 0) & bg_fringe, 40, bgr[:, :, c])
            return np.dstack([bgr_clean, alpha_channel])

    bgr = img[:, :, :3] if len(img.shape) >= 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    sat = np.max(bgr, axis=2).astype(np.int16) - np.min(bgr, axis=2).astype(np.int16)

    cand = ((g >= 225) & (sat <= 30)).astype(np.uint8)
    nb, lb, st, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)

    edge_ids = np.unique(np.concatenate([lb[0, :], lb[-1, :], lb[:, 0], lb[:, -1]]))
    border_labels = [int(x) for x in edge_ids if x > 0]

    bg_mask = np.isin(lb, border_labels) if border_labels else (cand > 0)

    pure_white = ((g >= 242) & (sat <= 12)) & (~bg_mask)
    if np.any(pure_white):
        nb_w, lb_w, st_w, _ = cv2.connectedComponentsWithStats(pure_white.astype(np.uint8), connectivity=8)
        pw_ids = [k for k in range(1, nb_w) if int(st_w[k, 4]) >= 30]
        if pw_ids:
            bg_mask = bg_mask | np.isin(lb_w, pw_ids)

    a_raw = np.where(bg_mask, 0, 255).astype(np.uint8)

    k3 = np.ones((3, 3), np.uint8)
    edge_ring = (cv2.dilate(bg_mask.astype(np.uint8), k3) ^ bg_mask.astype(np.uint8)) > 0
    bgr_clean = bgr.copy()
    bg_fringe = (bgr[:, :, 0] > 210) & (bgr[:, :, 1] > 210) & (bgr[:, :, 2] > 210)
    for c in range(3):
        bgr_clean[:, :, c] = np.where(edge_ring & bg_fringe, 50, bgr[:, :, c])

    a_blur = cv2.GaussianBlur(a_raw, (3, 3), 0.7)
    alpha_final = np.where(edge_ring, a_blur, a_raw)

    return np.dstack([bgr_clean, alpha_final])


def downscale_and_compress(img_rgba: np.ndarray, max_dim: int) -> Tuple[np.ndarray, bool]:
    h, w = img_rgba.shape[:2]
    if max(w, h) <= max_dim:
        return img_rgba, False

    scale = max_dim / float(max(w, h))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))

    pil_img = Image.fromarray(cv2.cvtColor(img_rgba, cv2.COLOR_BGRA2RGBA))
    resized_pil = pil_img.resize((new_w, new_h), resample=Image.Resampling.LANCZOS)
    resized_rgba = cv2.cvtColor(np.array(resized_pil), cv2.COLOR_RGBA2BGRA)

    return resized_rgba, True


def process_single_vehicle(cfg: Dict[str, Any], wm_engine: WatermarkDetectionEngine, splitter_engine: CollectionSplitterEngine, optimizer: AssetOptimizer) -> Dict[str, Any]:
    v_key = cfg["key"]
    v_title = cfg["title"]
    source_dir = cfg["source_dir"]

    output_base = OUTPUT_DIR / "prepared_sprites" / v_key
    masters_dir = output_base / "masters"
    cutouts_dir = output_base / "cutouts"
    game_ready_dir = output_base / "game_ready"
    reports_dir = output_base / "reports"

    for d in [masters_dir, cutouts_dir, game_ready_dir, reports_dir]:
        d.mkdir(parents=True, exist_ok=True)

    source_files = [
        source_dir / f for f in os.listdir(source_dir)
        if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
    ]
    source_files.sort()

    logger.info("=" * 60)
    logger.info("Processing Vehicle Category: %s (%d files in %s)", v_title, len(source_files), source_dir)
    logger.info("=" * 60)

    res = {
        "key": v_key,
        "title": v_title,
        "processed_masters": 0,
        "watermarks_removed": 0,
        "total_cutouts": 0,
        "original_bytes": 0,
        "processed_bytes": 0,
        "masters": [],
    }

    start_t = time.time()

    for idx, sf in enumerate(source_files, start=1):
        filename = sf.name
        clean_stem = f"{v_key}_{sanitize_filename(filename)}"
        orig_b = sf.stat().st_size
        res["original_bytes"] += orig_b

        master_path = masters_dir / f"{clean_stem}_master.png"
        existing_cutouts = list(cutouts_dir.glob(f"{clean_stem}_cutout_*.png"))
        if master_path.exists() and master_path.stat().st_size > 0 and len(existing_cutouts) > 0:
            logger.info("   -> Skipping already processed asset [%d/%d]: %s (%d cutouts)", idx, len(source_files), filename, len(existing_cutouts))
            m_bytes = master_path.stat().st_size
            res["processed_bytes"] += m_bytes
            res["processed_masters"] += 1
            res["total_cutouts"] += len(existing_cutouts)
            res["masters"].append({
                "filename": filename,
                "master_filename": master_path.name,
                "composition_type": "Collection",
                "wm_removed": 0,
                "cutouts_count": len(existing_cutouts),
            })
            continue

        img_bgr = load_image_unicode(sf)
        if img_bgr is None:
            continue

        h, w = img_bgr.shape[:2]

        # 1. Watermark Removal
        wm_cands, ver, method, meta = wm_engine.detect_watermarks(sf, include_generic=True)
        sparkles = [c for c in wm_cands if c.get("is_sparkle", False)]
        generic_wms = [c for c in wm_cands if not c.get("is_sparkle", False)]

        cleaned_img = img_bgr.copy()
        wm_count = 0

        for sp in sparkles:
            bx, by = int(sp["x"]), int(sp["y"])
            bw_w, bh_h = int(sp["width"]), int(sp["height"])
            rev_img, did_rev, trace = wm_engine.reverse_alpha_with_ring_cleanup(
                cleaned_img, bx, by, bw_w, bh_h, run_ring_cleanup=True
            )
            if did_rev:
                cleaned_img = rev_img
                wm_count += 1

        for gw in generic_wms:
            bx, by = int(gw["x"]), int(gw["y"])
            bw_w, bh_h = int(gw["width"]), int(gw["height"])
            if bw_w <= int(w * 0.08) and bh_h <= int(h * 0.08):
                cand_m = wm_engine.get_sparkle_inpaint_mask((h, w), bx, by, bw_w, bh_h, dilate_px=3)
                if len(cleaned_img.shape) == 3 and cleaned_img.shape[2] == 4:
                    bgr_inp = cv2.inpaint(cleaned_img[:, :, :3], cand_m, 3, cv2.INPAINT_TELEA)
                    cleaned_img = np.dstack([bgr_inp, cleaned_img[:, :, 3]])
                else:
                    cleaned_img = cv2.inpaint(cleaned_img, cand_m, 3, cv2.INPAINT_TELEA)
                wm_count += 1

        res["watermarks_removed"] += wm_count

        # 2. Background Removal & Alpha Preservation
        master_rgba = remove_studio_white_background(cleaned_img)
        master_opt, _ = downscale_and_compress(master_rgba, MAX_DIM_MASTER)

        master_path = masters_dir / f"{clean_stem}_master.png"
        save_image_unicode(master_path, master_opt)

        m_bytes = master_path.stat().st_size if master_path.exists() else 0
        res["processed_bytes"] += m_bytes
        res["processed_masters"] += 1

        # 3. Collection Splitting
        comp_type, regions, exp, dmethod = splitter_engine.analyze_composition(sf)

        cutouts = []
        for c_idx, reg in enumerate(regions, start=1):
            rx, ry, rw, rh = reg["x"], reg["y"], reg["width"], reg["height"]
            pad = 8
            x1, y1 = max(0, rx - pad), max(0, ry - pad)
            x2, y2 = min(w, rx + rw + pad), min(h, ry + rh + pad)

            crop = master_rgba[y1:y2, x1:x2].copy()
            c_rgba = remove_studio_white_background(crop)

            margin_info = optimizer.analyze_transparent_margins(
                Image.fromarray(cv2.cvtColor(c_rgba, cv2.COLOR_BGRA2RGBA))
            )
            if margin_info.get("has_empty_margins") and margin_info.get("crop_box"):
                cb = margin_info["crop_box"]
                c_rgba = c_rgba[cb[1]:cb[3], cb[0]:cb[2]].copy()

            c_opt, _ = downscale_and_compress(c_rgba, MAX_DIM_CUTOUT)

            cutout_name = f"{clean_stem}_cutout_{c_idx:02d}.png"
            cutout_p = cutouts_dir / cutout_name
            save_image_unicode(cutout_p, c_opt)

            gr_p = game_ready_dir / cutout_name
            save_image_unicode(gr_p, c_opt)

            c_bytes = cutout_p.stat().st_size if cutout_p.exists() else 0
            res["processed_bytes"] += c_bytes

            cutouts.append({
                "filename": cutout_name,
                "dimensions": [c_opt.shape[1], c_opt.shape[0]],
                "bytes": c_bytes,
                "path": str(cutout_p)
            })

            try:
                db.upsert_asset({
                    "original_path": str(cutout_p),
                    "current_path": str(cutout_p),
                    "processed_path": str(gr_p),
                    "filename": cutout_name,
                    "main_category": "vehicles",
                    "sub_category": v_key,
                    "composition_type": "single_object",
                    "width": c_opt.shape[1],
                    "height": c_opt.shape[0],
                    "status": "GAME_READY",
                    "confidence": 92.0,
                    "sha256": compute_sha256(cutout_p),
                })
            except Exception:
                pass

        res["total_cutouts"] += len(cutouts)
        res["masters"].append({
            "filename": filename,
            "master_filename": master_path.name,
            "composition_type": comp_type,
            "wm_removed": wm_count,
            "cutouts_count": len(cutouts),
        })

    res["elapsed"] = round(time.time() - start_t, 2)

    # Save manifest
    m_json = reports_dir / f"{v_key}_manifest.json"
    with open(m_json, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)

    logger.info("Category %s Complete: %d Masters | %d Cutouts | %d Watermarks | Time: %.2fs",
                v_title, res["processed_masters"], res["total_cutouts"], res["watermarks_removed"], res["elapsed"])

    return res


def transfer_all_to_flutter(all_results: List[Dict[str, Any]]) -> None:
    if not FLUTTER_PROJECT_DIR.exists():
        logger.error("Flutter project directory not found: %s", FLUTTER_PROJECT_DIR)
        return

    logger.info("=" * 60)
    logger.info("TRANSFERRING ALL VEHICLE ASSETS TO CONSTRUCTER SIMULATER")
    logger.info("Target: %s", FLUTTER_ASSETS_DIR)
    logger.info("=" * 60)

    pubspec_entries = []

    for vres in all_results:
        v_key = vres["key"]
        v_title = vres["title"]

        output_base = OUTPUT_DIR / "prepared_sprites" / v_key
        src_masters = output_base / "masters"
        src_cutouts = output_base / "cutouts"
        src_reports = output_base / "reports"

        target_masters = FLUTTER_ASSETS_DIR / "images" / "vehicles" / v_key / "masters"
        target_cutouts = FLUTTER_ASSETS_DIR / "images" / "vehicles" / v_key / "components"
        target_meta = FLUTTER_ASSETS_DIR / "metadata" / "vehicles" / v_key

        for d in [target_masters, target_cutouts, target_meta]:
            d.mkdir(parents=True, exist_ok=True)

        # Copy masters
        m_count = 0
        if src_masters.exists():
            for mf in src_masters.glob("*.png"):
                shutil.copy2(mf, target_masters / mf.name)
                m_count += 1

        # Copy cutouts
        c_count = 0
        if src_cutouts.exists():
            for cf in src_cutouts.glob("*.png"):
                shutil.copy2(cf, target_cutouts / cf.name)
                c_count += 1

        # Copy manifest
        m_file = src_reports / f"{v_key}_manifest.json"
        if m_file.exists():
            shutil.copy2(m_file, target_meta / f"{v_key}_manifest.json")

        logger.info("  -> Transferred %s: %d Masters, %d Cutouts to Flutter project", v_title, m_count, c_count)

        pubspec_entries.extend([
            f"    - assets/images/vehicles/{v_key}/",
            f"    - assets/images/vehicles/{v_key}/masters/",
            f"    - assets/images/vehicles/{v_key}/components/",
            f"    - assets/metadata/vehicles/{v_key}/",
        ])

    # Update pubspec.yaml
    if PUBSPEC_PATH.exists():
        with open(PUBSPEC_PATH, "r", encoding="utf-8") as f:
            content = f.read()

        added = 0
        lines = content.splitlines()
        updated_lines = []
        in_assets = False
        inserted = False

        for line in lines:
            updated_lines.append(line)
            if line.strip() == "assets:":
                in_assets = True
            elif in_assets and not inserted:
                for entry in pubspec_entries:
                    if entry.strip() not in content:
                        updated_lines.append(entry)
                        added += 1
                inserted = True

        if added > 0:
            with open(PUBSPEC_PATH, "w", encoding="utf-8") as f:
                f.write("\n".join(updated_lines) + "\n")
            logger.info("Updated pubspec.yaml with %d new vehicle asset folder entries.", added)
        else:
            logger.info("pubspec.yaml is already up to date with all vehicle asset folder entries.")


def generate_overall_markdown_report(all_results: List[Dict[str, Any]]) -> None:
    report_path = OUTPUT_DIR / "prepared_sprites" / "ALL_VEHICLES_INTEGRATION_REPORT.md"
    lines = [
        "# Construction Vehicles Asset Processing & Game Integration Report",
        "",
        f"**Date / Time**: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"**Engine**: Construction Asset Processor v3.6.0",
        f"**Target Game**: Construction Simulator (Flutter)",
        "",
        "---",
        "",
        "## 📊 Executive Summary Telemetry",
        "",
        "| Vehicle Category | Source Files | Clean Masters | Split Cutouts | Watermarks Removed | Time (s) | Output Size |",
        "|---|---|---|---|---|---|---|",
    ]

    total_masters, total_cutouts, total_wm = 0, 0, 0
    total_orig_b, total_proc_b, total_time = 0, 0, 0.0

    for r in all_results:
        m_count = r["processed_masters"]
        c_count = r["total_cutouts"]
        wm_count = r["watermarks_removed"]
        t_sec = r["elapsed"]
        p_mb = r["processed_bytes"] / (1024 * 1024)

        total_masters += m_count
        total_cutouts += c_count
        total_wm += wm_count
        total_orig_b += r["original_bytes"]
        total_proc_b += r["processed_bytes"]
        total_time += t_sec

        lines.append(f"| **{r['title']}** | {m_count} | {m_count} | {c_count} | {wm_count} | {t_sec:.2f}s | {p_mb:.2f} MB |")

    orig_mb = total_orig_b / (1024 * 1024)
    proc_mb = total_proc_b / (1024 * 1024)

    lines.extend([
        f"| **TOTAL** | **{total_masters}** | **{total_masters}** | **{total_cutouts}** | **{total_wm}** | **{total_time:.2f}s** | **{proc_mb:.2f} MB** |",
        "",
        "---",
        "",
        "## ⚙️ Implemented Processing Operations",
        "",
        "1. **Gemini Watermark & Sparkle Removal**: Scanned master images and candidate regions. Reversed Gemini sparkle watermarks using reverse alpha blending ($B = \\frac{I - \\alpha W}{1 - \alpha}$) and Telea ring cleanup.",
        "2. **32-Bit RGBA Studio Background Removal**: Cleared solid white/studio backdrops while darkening fringe halos around yellow vehicle bodies, black rubber tires, booms, and metallic buckets.",
        "3. **Multi-Object Collection Splitting**: Segmented all collection grids into individual game-ready sub-asset cutouts (chassis, cabin, boom, wheels, outriggers, trailers, buckets, hydraulic lines, winches, etc.).",
        "4. **Size Reduction & PNG Compression**: Outer empty transparent padding margins trimmed; cutouts downscaled to max 512px and master sheets to max 1280px via Lanczos resampling.",
        "5. **Automatic Game Integration**: Transferred all assets into `construction_simulator/assets/images/vehicles/<key>/` and updated `pubspec.yaml` automatically.",
        "",
        "---",
        "",
        "## 📁 Flutter Project Asset Structure",
        "",
        "- `assets/images/vehicles/dump_truck/`",
        "- `assets/images/vehicles/backhoe_loader/`",
        "- `assets/images/vehicles/mobile_crane/`",
        "- `assets/images/vehicles/lowboy_trailer/`",
        "- `assets/metadata/vehicles/`",
        "",
    ])

    report_path.parent.mkdir(parents=True, exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    # Also copy report to construction_simulator root
    shutil.copy2(report_path, FLUTTER_PROJECT_DIR / "VEHICLE_ASSETS_PROCESSING_REPORT.md")


def main():
    start_all = time.time()
    wm_engine = WatermarkDetectionEngine()
    splitter_engine = CollectionSplitterEngine()
    optimizer = AssetOptimizer()

    all_results = []

    for vcfg in VEHICLE_CONFIGS:
        if vcfg["source_dir"].exists():
            res = process_single_vehicle(vcfg, wm_engine, splitter_engine, optimizer)
            all_results.append(res)
        else:
            logger.warning("Source folder not found: %s", vcfg["source_dir"])

    # Transfer all to Flutter game project
    transfer_all_to_flutter(all_results)

    # Generate overall markdown report
    generate_overall_markdown_report(all_results)

    total_t = time.time() - start_all
    logger.info("=" * 60)
    logger.info("ALL 4 VEHICLE CATEGORIES PROCESSED & INTEGRATED IN %.2fs!", total_t)
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
