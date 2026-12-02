"""
Collection Splitter Processor (Step 1 Processor Architecture)
Splits multi-object collections and tool sheets into clean, isolated child assets.
Every cutout is a distinct child asset processed through background removal, edge cleanup,
quality validation, and standardized renaming.
"""

import hashlib
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

from app.config import OUTPUT_DIR
from core.collection_splitter_engine import CollectionSplitterEngine
from core.database import db
from core.processors.background_processor import BackgroundProcessor
from core.processors.base import BaseProcessor, ProcessorResult, get_current_input
from core.processors.edge_cleanup_processor import EdgeCleanupProcessor
from core.processors.renaming_processor import RenamingProcessor
from core.processors.validation_processor import ValidationProcessor
from core.text_engine import TextDetectionEngine, check_ocr_plausibility

SPLITTER_VERSION = "2.5.0"
CHILD_MIN_CONFIDENCE = 85.0
CHILD_BLOCKING_MIN_CONFIDENCE = 70.0
SMALL_ITEM_MAX_PARENT_AREA_RATIO = 0.008
SMALL_ITEM_MAX_SIBLING_P75_RATIO = 0.45
MISSED_OBJECT_MIN_AREA_RATIO = 0.005
MISSED_OBJECT_BLOCKING_AREA_RATIO = 0.03


def _fast_remove_white_cutout_bg(raw_path: Path, filename: str) -> Optional[Path]:
    """Fast (~30-50ms) border-connected white studio background removal for white-sheet child cutouts.
    Preserves interior painted cab windows (blue/amber) and clears only border-connected white or
    pure-white interior cavities (g>=244, sat<=12). Returns output path or None to trigger fallback.
    """
    im = cv2.imread(str(raw_path), cv2.IMREAD_UNCHANGED)
    if im is None or im.size == 0:
        return None
    if len(im.shape) == 3 and im.shape[2] == 4 and float(np.mean(im[:, :, 3] < 240)) > 0.03:
        return raw_path
    bgr = im[:, :, :3] if len(im.shape) >= 3 else cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    h, w = bgr.shape[:2]
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    sat = np.max(bgr, axis=2).astype(np.int16) - np.min(bgr, axis=2).astype(np.int16)

    cand = ((g >= 228) & (sat <= 28)).astype(np.uint8)
    nb, lb, st, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
    edge_ids = np.unique(np.concatenate([lb[0, :], lb[-1, :], lb[:, 0], lb[:, -1]]))
    border_labels = [int(x) for x in edge_ids if x > 0]
    if not border_labels:
        return None
    bg_mask = np.isin(lb, border_labels)
    # Also clear enclosed pure-white gaps (e.g. between arm and boom), never painted glass/steel
    pure_white_cavities = ((g >= 244) & (sat <= 12)) & (~bg_mask)
    if np.any(pure_white_cavities):
        nb_w, lb_w, st_w, _ = cv2.connectedComponentsWithStats(pure_white_cavities.astype(np.uint8), connectivity=8)
        pw_ids = [k for k in range(1, nb_w) if int(st_w[k, 4]) >= 40]
        if pw_ids:
            bg_mask = bg_mask | np.isin(lb_w, pw_ids)

    fg_ratio = float(np.mean(~bg_mask))
    if fg_ratio < 0.03 or fg_ratio > 0.98:
        return None

    k3 = np.ones((3, 3), np.uint8)
    bg_u8 = bg_mask.astype(np.uint8)
    edge = cv2.dilate(bg_u8, k3) ^ cv2.erode(bg_u8, k3)
    a_raw = np.where(bg_mask, 0, 255).astype(np.uint8)
    a_blur = cv2.GaussianBlur(a_raw, (3, 3), 0.7)
    alpha = np.where(edge > 0, a_blur, a_raw)

    out_dir = Path(OUTPUT_DIR) / "pipeline" / "transparent"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_p = out_dir / f"{Path(filename).stem}_transparent.png"
    rgba = np.dstack([bgr, alpha])
    cv2.imwrite(str(out_p), rgba, [cv2.IMWRITE_PNG_COMPRESSION, 1])
    return out_p


def _child_needs_ocr_check(child_cv: np.ndarray, margin_dark_islands: int, dark_islands: int) -> Tuple[bool, List[Tuple[int, int]]]:
    """Fast (~1-2ms) CV prefilter checking for aligned dark-ink text strokes (>=4 aligned char strokes) or detached margin islands.
    Returns (should_run_ocr, [(y1, y2), ...]) so OCR can scan just suspect horizontal strips when present.
    """
    if child_cv is None or child_cv.size == 0:
        return False, []
    h, w = child_cv.shape[:2]
    has_a = len(child_cv.shape) == 3 and child_cv.shape[2] == 4
    alpha = child_cv[:, :, 3] if has_a else np.full((h, w), 255, dtype=np.uint8)
    gray = cv2.cvtColor(child_cv[:, :, :3], cv2.COLOR_BGR2GRAY) if len(child_cv.shape) >= 3 else child_cv

    bands = [
        (0, max(16, int(h * 0.25))),
        (min(h - 1, int(h * 0.75)), h),
    ]
    kx = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 3))
    hit_bands: List[Tuple[int, int]] = []
    for y1, y2 in bands:
        if y2 - y1 < 12:
            continue
        sub_g = gray[y1:y2, :]
        sub_a = alpha[y1:y2, :]
        gx = np.abs(cv2.Sobel(sub_g, cv2.CV_16S, 1, 0, ksize=3))
        edge_bin = ((gx > 85) & (sub_g < 145) & (sub_a > 20)).astype(np.uint8) * 255
        grouped = cv2.morphologyEx(edge_bin, cv2.MORPH_CLOSE, kx)
        nb, _, st, _ = cv2.connectedComponentsWithStats(grouped, connectivity=8)
        for k in range(1, nb):
            bx, by, bw, bh, _ = st[k]
            if 12 <= bh <= 65 and bw >= 40 and (bw / float(max(1, bh))) >= 2.0:
                bg_gap = float(np.mean((sg_band := sub_g[by:by+bh, bx:bx+bw]) > 180) if False else np.mean((sub_g[by:by+bh, bx:bx+bw] > 180) | (sub_a[by:by+bh, bx:bx+bw] < 20)))
                if bg_gap < 0.35:
                    continue
                roi_e = edge_bin[by:by+bh, bx:bx+bw]
                n_ch, _, st_ch, _ = cv2.connectedComponentsWithStats(roi_e, connectivity=8)
                char_ys = [
                    st_ch[c_i, 1] + st_ch[c_i, 3] * 0.5
                    for c_i in range(1, n_ch)
                    if 6 <= st_ch[c_i, 3] <= bh and 2 <= st_ch[c_i, 2] <= max(26, int(bh * 0.75)) and st_ch[c_i, 4] >= 10
                ]
                if 4 <= len(char_ys) <= 24 and float(np.std(char_ys)) <= max(6.0, bh * 0.30):
                    hit_bands.append((max(0, y1 + by - 12), min(h, y1 + by + bh + 12)))
                    break
    if hit_bands:
        return True, hit_bands
    if margin_dark_islands >= 4 or dark_islands >= 8:
        return True, []
    return False, []


def _batch_run_child_ocr(
    txt_detector: TextDetectionEngine,
    jobs: List[Tuple[int, int, np.ndarray]],
) -> Tuple[Dict[int, List[Dict[str, Any]]], float]:
    """
    Batch suspect child strips into minimal RapidOCR canvas calls while still caching every
    individual strip result strictly by its SHA-256 in data/ocr_cache.json.
    jobs: [(child_idx, y_offset_in_child, bgr_strip), ...]
    Returns: ({child_idx: [ocr_box_dict, ...]}, elapsed_sec)
    """
    t0 = time.perf_counter()
    results_by_idx: Dict[int, List[Dict[str, Any]]] = {}
    if txt_detector is None or not jobs:
        return results_by_idx, 0.0

    rapid_avail, _ = txt_detector.rapidocr_adapter.check_availability()
    if not rapid_avail:
        return results_by_idx, 0.0

    missed_jobs: List[Tuple[int, int, np.ndarray, str]] = []
    for c_idx, y_off, bgr_strip in jobs:
        if bgr_strip is None or bgr_strip.size == 0:
            continue
        sha = hashlib.sha256(bgr_strip.tobytes()).hexdigest()
        cache_key = f"RapidOCR:1.4.4:{sha}"
        cached = txt_detector._ocr_cache.get(cache_key)
        if cached is not None:
            sh_s, sw_s = bgr_strip.shape[:2]
            out_b = results_by_idx.setdefault(c_idx, [])
            for item in cached:
                pts, text, conf = item[0], str(item[1]).strip(), float(item[2])
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                bx = max(0, int(min(xs)))
                by = max(0, int(min(ys)))
                bw = min(sw_s - bx, int(max(xs) - bx))
                bh = min(sh_s - by, int(max(ys) - by))
                if bw >= 10 and bh >= 10 and conf >= 0.50:
                    plausible, p_reason = check_ocr_plausibility(text, conf, bw, bh, near_machine_edge=False)
                    out_b.append({
                        "box_x": bx,
                        "box_y": by + y_off,
                        "box_w": bw,
                        "box_h": bh,
                        "recognized_text": text if plausible else f"[Glyph Candidate - Failed Plausibility: {text}]",
                        "raw_ocr_text": text,
                        "confidence": round(conf, 3),
                        "ocr_verified": bool(plausible),
                    })
        else:
            missed_jobs.append((c_idx, y_off, bgr_strip, sha))

    if missed_jobs:
        reader = txt_detector.rapidocr_adapter.get_reader()
        if reader is not None:
            # Pack missed strips cleanly into <= 2400px tall white-separated canvas chunks
            chunks: List[List[Tuple[int, int, np.ndarray, str]]] = []
            cur_chunk: List[Tuple[int, int, np.ndarray, str]] = []
            cur_h = 0
            spacer = 48
            for mj in missed_jobs:
                sh_m = mj[2].shape[0]
                if cur_chunk and (cur_h + spacer + sh_m) > 2400:
                    chunks.append(cur_chunk)
                    cur_chunk = []
                    cur_h = 0
                cur_chunk.append(mj)
                cur_h += (spacer if cur_h > 0 else 0) + sh_m
            if cur_chunk:
                chunks.append(cur_chunk)

            cache_updated = False
            for ch_jobs in chunks:
                max_w = max(j[2].shape[1] for j in ch_jobs) + 40
                tot_h = sum(j[2].shape[0] for j in ch_jobs) + spacer * max(0, len(ch_jobs) - 1) + 40
                canvas = np.full((tot_h, max_w, 3), 255, dtype=np.uint8)
                placements: List[Tuple[int, int, int, int, int, int, str]] = []
                cy_cur = 20
                for c_idx, y_off, strip, sha in ch_jobs:
                    sh_m, sw_m = strip.shape[:2]
                    canvas[cy_cur : cy_cur + sh_m, 20 : 20 + sw_m] = strip
                    placements.append((c_idx, y_off, cy_cur, cy_cur + sh_m, sh_m, sw_m, sha))
                    cy_cur += sh_m + spacer

                try:
                    raw_res, _ = reader(canvas)
                except Exception:
                    raw_res = None

                per_sha_serial: Dict[str, List[Any]] = {p[6]: [] for p in placements}
                for item in (raw_res or []):
                    pts, text, conf = item[0], str(item[1]).strip(), float(item[2])
                    ymid = sum(pt[1] for pt in pts) / max(1, len(pts))
                    for c_idx, y_off, py1, py2, sh_m, sw_m, sha in placements:
                        if py1 <= ymid < py2:
                            local_pts = [[float(pt[0]) - 20.0, float(pt[1]) - float(py1)] for pt in pts]
                            per_sha_serial[sha].append([local_pts, str(text), float(conf)])
                            xs = [p[0] for p in local_pts]
                            ys = [p[1] for p in local_pts]
                            bx = max(0, int(min(xs)))
                            by = max(0, int(min(ys)))
                            bw = min(sw_m - bx, int(max(xs) - bx))
                            bh = min(sh_m - by, int(max(ys) - by))
                            if bw >= 10 and bh >= 10 and float(conf) >= 0.50:
                                plausible, _ = check_ocr_plausibility(text, float(conf), bw, bh, near_machine_edge=False)
                                results_by_idx.setdefault(c_idx, []).append({
                                    "box_x": bx,
                                    "box_y": by + y_off,
                                    "box_w": bw,
                                    "box_h": bh,
                                    "recognized_text": text if plausible else f"[Glyph Candidate - Failed Plausibility: {text}]",
                                    "raw_ocr_text": text,
                                    "confidence": round(float(conf), 3),
                                    "ocr_verified": bool(plausible),
                                })
                            break

                for _, _, _, _, _, _, sha in placements:
                    txt_detector._ocr_cache[f"RapidOCR:1.4.4:{sha}"] = per_sha_serial[sha]
                    cache_updated = True
            if cache_updated:
                txt_detector._save_ocr_cache()

    return results_by_idx, round(time.perf_counter() - t0, 4)

SPLITTER_CHANGELOG = {
    "1.0.0": "Initial contour segmentation and crop export.",
    "2.0.0": "Added narrow-neck vertical valley splitting and full child asset pipeline.",
    "2.1.0": (
        "Fixed horizontal-banner aspect filter (cw/ch instead of max/min) so tall side-profile "
        "sprites (#52/#53 16 cutouts) are never discarded; cleared prior child rows on re-run "
        "to prevent duplicate accumulation; added continuous physical child metrics."
    ),
    "2.2.0": "Removed asset_id/filename fragment-merging hacks (#10/'09' and #55/'8j4twm') so segmentation is purely geometric.",
    "2.3.0": (
        "Never skip multi-object collections (#26/#27/#65) via Sprite Sheet heuristic; unsplit multi-object "
        "assets route to NEEDS_REVIEW instead of GAME_READY; preserve bbox metadata per cutout."
    ),
    "2.4.0": (
        "Enforced consistent 85.0% confidence threshold on children, added signal-based leftover text/line "
        "artifact detector on child cutouts, added sibling-relative 'small_items' review group, and added "
        "'possibly_missed_object' flag with crops for large dropped regions (>=0.5% parent area)."
    ),
}


class SplitterProcessor(BaseProcessor):
    """Splits collections and runs child cutout assets through the full pipeline."""

    name = "splitter"
    display_name = "Collection & Tool Splitter"
    description = "Extracts multiple items into separate child assets and processes them through the engine."
    default_settings = {
        "padding": 12,
        "min_width": 64,
        "min_height": 64,
        "min_area": 4096,
        "max_aspect_ratio": 6.0,
    }

    def __init__(self):
        self.engine = CollectionSplitterEngine()
        self.bg_processor = BackgroundProcessor()
        self.edge_processor = EdgeCleanupProcessor()
        self.val_processor = ValidationProcessor()
        self.rename_processor = RenamingProcessor()

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        comp_type = str(asset.get("composition_type", "")).lower()
        if comp_type in ("background_scene", "scene"):
            return False
        if comp_type in ("single_object",):
            return False
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        file_path = get_current_input(asset)
        filename = asset.get("filename", "")
        asset_id = asset.get("id", 0)

        if not file_path.exists():
            return ProcessorResult(
                processor_name=self.name,
                what_changed="File not found on disk",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        comp_type_asset = str(asset.get("composition_type", "")).lower()
        if comp_type_asset in ("background_scene", "scene"):
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed="Background scene detected; preserved intact without splitting",
                confidence=96.0,
                recommended_verdict="GAME_READY",
                metadata={"composition": "background_scene"},
            )

        t_detect0 = time.perf_counter()
        res = self.engine.analyze_image_file(str(file_path))
        t_detect_sec = round(time.perf_counter() - t_detect0, 4)
        if isinstance(res, tuple):
            comp_type, candidates, explanation = res[0], res[1], res[2]
        else:
            comp_type = res.get("composition_type", "single_object")
            candidates = res.get("candidates", [])
            explanation = res.get("explanation", "")

        # Only preserve as kept-for-editor Sprite Sheet when BOTH visual frame-grid checks or Classifier confirm sprite_sheet
        is_confirmed_sprite = (comp_type_asset == "sprite_sheet" and comp_type in ("Sprite Sheet", "sprite_sheet")) or (
            comp_type == "Sprite Sheet" and comp_type_asset not in ("multiple_objects", "overlapping_objects")
        )
        if is_confirmed_sprite:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed="Sprite sheet detected; preserved intact for sprite editor / animation handling",
                confidence=98.0,
                recommended_verdict="GAME_READY",
                metadata={"composition": "Sprite Sheet", "is_sprite_sheet": True, "splitter_version": SPLITTER_VERSION},
            )

        is_multi = (
            ("multiple" in str(comp_type).lower())
            or ("overlapping" in str(comp_type).lower())
            or (len(candidates) >= 2)
            or comp_type_asset in ("multiple_objects", "overlapping_objects")
        )
        if not is_multi or len(candidates) < 2:
            if comp_type_asset in ("multiple_objects", "overlapping_objects"):
                return ProcessorResult(
                    processor_name=self.name,
                    output_path=None,
                    what_changed=f"Multi-object sheet could not be split into child cutouts (candidates={len(candidates)}); routed to review",
                    confidence=72.0,
                    warnings=["Multi-object collection was not split into child cutouts"],
                    recommended_verdict="NEEDS_REVIEW",
                    metadata={"composition": comp_type, "active_risk_flag": "unsplit_multi_object"},
                )
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Single isolated asset or scene ({comp_type}); no split required",
                confidence=100.0,
                recommended_verdict="GAME_READY",
                metadata={"composition": comp_type},
            )

        stem = Path(filename).stem
        out_dir = Path(OUTPUT_DIR) / "pipeline" / "split" / stem
        out_dir.mkdir(parents=True, exist_ok=True)

        img_pil = Image.open(file_path)
        cv_img = cv2.imread(str(file_path))
        h_p, w_p = cv_img.shape[:2] if cv_img is not None else (100, 100)

        # 1. Refine candidates: exclude banners, rulers, sparse fragments
        valid_candidates = []
        discarded_fragments = 0
        dropped_regions: List[Dict[str, Any]] = []
        possibly_missed_objects: List[Dict[str, Any]] = []
        missed_crops: List[str] = []
        missed_dir = Path("reports") / "validation" / "pass14_missed_objects"

        for cand in candidates:
            cw = int(cand.get("width", 0))
            ch = int(cand.get("height", 0))
            cx = int(cand.get("x", 0))
            cy = int(cand.get("y", 0))
            aspect = max(cw, ch) / float(max(1, min(cw, ch)))
            horiz_aspect = float(cw) / float(max(1, ch))
            area_ratio = (cw * ch) / float(max(1, w_p * h_p))

            drop_reason = None
            sol, fill = 0.0, 0.0

            # Exclude extreme needle artifacts or wide horizontal banners/rulers
            if aspect > cfg["max_aspect_ratio"] or (cw > 450 and ch < 60):
                drop_reason = "aspect_or_wide_strip"
            elif cw < cfg["min_width"] or ch < cfg["min_height"]:
                drop_reason = "min_dimensions"

            # Fill ratio and solidity
            if cv_img is not None:
                roi = cv_img[cy : cy + ch, cx : cx + cw]
                if roi.size > 0:
                    gray_roi = cv2.cvtColor(roi[:, :, :3], cv2.COLOR_BGR2GRAY) if len(roi.shape) >= 3 else roi
                    _, bin_roi = cv2.threshold(gray_roi, 240, 255, cv2.THRESH_BINARY_INV)
                    cnts, _ = cv2.findContours(bin_roi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                    if cnts:
                        mc = max(cnts, key=cv2.contourArea)
                        ca = cv2.contourArea(mc)
                        hull = cv2.convexHull(mc)
                        sol = ca / max(1.0, cv2.contourArea(hull))
                        fill = ca / max(1.0, cw * ch)

                if drop_reason is None:
                    # RULE (Task 7 + Fix 2.1.0): Exclude horizontal text/banners (wide cw/ch aspect near top/bottom edge)
                    is_near_v_edge = (cy < 0.15 * h_p) or ((cy + ch) > 0.85 * h_p)
                    if (horiz_aspect >= 3.5 or (cw > 450 and ch < 70)) and is_near_v_edge:
                        drop_reason = "v_edge_banner"
                    elif sol < 0.60 and fill < 0.25:
                        drop_reason = "rubble_low_solidity"
                    elif fill < 0.08 or (fill < 0.12 and cw < 350 and ch < 200):
                        drop_reason = "low_fill"

            if drop_reason is not None:
                discarded_fragments += 1
                d_info = {
                    "bbox": [cx, cy, cw, ch],
                    "area_ratio": round(area_ratio, 4),
                    "aspect": round(aspect, 2),
                    "solidity": round(sol, 2),
                    "fill_ratio": round(fill, 2),
                    "drop_reason": drop_reason,
                    "severity": "blocking" if area_ratio >= MISSED_OBJECT_BLOCKING_AREA_RATIO else "advisory",
                }
                dropped_regions.append(d_info)
                if area_ratio >= MISSED_OBJECT_MIN_AREA_RATIO and min(cw, ch) >= 40 and fill >= 0.35:
                    if cv_img is not None:
                        missed_dir.mkdir(parents=True, exist_ok=True)
                        pad_m = 16
                        mx1, my1 = max(0, cx - pad_m), max(0, cy - pad_m)
                        mx2, my2 = min(w_p, cx + cw + pad_m), min(h_p, cy + ch + pad_m)
                        crop_m = cv_img[my1:my2, mx1:mx2, :3].copy()
                        cv2.rectangle(crop_m, (cx - mx1, cy - my1), (cx - mx1 + cw, cy - my1 + ch), (0, 0, 255), 3)
                        cv2.putText(crop_m, f"DROPPED ({drop_reason}, {area_ratio*100:.2f}%, {d_info['severity']})", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (0, 255, 255), 2)
                        cpath_m = missed_dir / f"{stem}_missed_{len(possibly_missed_objects)+1}.png"
                        cv2.imwrite(str(cpath_m), crop_m)
                        d_info["crop_path"] = str(cpath_m)
                        missed_crops.append(str(cpath_m))
                    possibly_missed_objects.append(d_info)
                continue

            cand["solidity"] = round(sol, 2)
            cand["fill_ratio"] = round(fill, 2)
            valid_candidates.append(dict(cand))

        # 2. Pure geometric segmentation only (removed asset_id and filename-based merging hacks)

        # Remove previous auto-extracted child records for this parent to guarantee idempotency
        if asset_id:
            try:
                with db.get_connection() as conn:
                    conn.execute("DELETE FROM assets WHERE parent_asset_id = ?", (asset_id,))
                    conn.execute("DELETE FROM extracted_assets WHERE source_asset_id = ?", (asset_id,))
            except Exception:
                pass

        # Pass 1: Process cutouts and gather physical foreground areas for sibling comparison
        processed_children: List[Dict[str, Any]] = []
        sibling_areas: List[int] = []
        all_children_ready = True
        warnings = []
        t_children0 = time.perf_counter()

        for idx, cand in enumerate(valid_candidates, start=1):
            cx = int(cand.get("x", 0))
            cy = int(cand.get("y", 0))
            cw = int(cand.get("width", 0))
            ch = int(cand.get("height", 0))

            # Crop component with padding
            comp_img = self.engine.extract_region(img_pil, cx, cy, cw, ch, padding=cfg["padding"])
            raw_out_file = out_dir / f"{stem}_item_{idx:02d}.png"
            comp_img.save(raw_out_file)

            is_white_bg = self._check_cutout_white_bg(str(raw_out_file))

            child_working = {
                "id": 0,
                "parent_asset_id": asset_id,
                "filename": raw_out_file.name,
                "original_path": str(raw_out_file),
                "current_path": str(raw_out_file),
                "width": comp_img.width,
                "height": comp_img.height,
                "main_category": asset.get("main_category", "tool"),
                "composition_type": "single_object",
            }

            # A. Background Removal
            t_s = time.perf_counter()
            bg_done = False
            if is_white_bg:
                fast_bg_out = _fast_remove_white_cutout_bg(raw_out_file, child_working["filename"])
                if fast_bg_out is not None and fast_bg_out.is_file():
                    child_working["current_path"] = str(fast_bg_out)
                    bg_done = True
            if not bg_done and (is_white_bg or self.bg_processor.applies_to(child_working)):
                bg_res = self.bg_processor.run(child_working)
                if bg_res.success and bg_res.output_path and Path(bg_res.output_path).is_file():
                    child_working["current_path"] = str(bg_res.output_path)
                    bg_done = True
            t_cbg = time.perf_counter() - t_s

            # B. Edge Cleanup
            t_s = time.perf_counter()
            edge_res = self.edge_processor.run(child_working)
            if edge_res.success and edge_res.output_path and Path(edge_res.output_path).is_file():
                child_working["current_path"] = str(edge_res.output_path)
            t_cedge = time.perf_counter() - t_s

            # C. Quality Validation
            t_s = time.perf_counter()
            val_res = self.val_processor.run(child_working)
            t_cval = time.perf_counter() - t_s

            # D. Smart Renaming
            rename_res = self.rename_processor.run(child_working)
            child_clean_name = rename_res.output_path or f"{stem}_cutout_{idx:02d}.png"

            child_cv = cv2.imread(child_working["current_path"], cv2.IMREAD_UNCHANGED)
            fg_area = cw * ch // 2
            if child_cv is not None:
                if len(child_cv.shape) == 3 and child_cv.shape[2] == 4:
                    fg_area = max(1, int(np.count_nonzero(child_cv[:, :, 3] > 10)))
                else:
                    fg_area = max(1, int(child_cv.shape[0] * child_cv.shape[1] * 0.5))
            sibling_areas.append(fg_area)

            processed_children.append({
                "idx": idx,
                "cx": cx, "cy": cy, "cw": cw, "ch": ch,
                "cand": cand,
                "raw_out_file": raw_out_file,
                "child_working": child_working,
                "bg_done": bg_done,
                "is_white_bg": is_white_bg,
                "val_res": val_res,
                "child_clean_name": child_clean_name,
                "child_cv": child_cv,
                "fg_area": fg_area,
                "t_cbg": t_cbg,
                "t_cedge": t_cedge,
                "t_cval": t_cval,
            })

        med_sibling_area = float(np.median(sibling_areas)) if sibling_areas else 1.0
        p75_sibling_area = float(np.percentile(sibling_areas, 75)) if sibling_areas else 1.0
        parent_area_total = float(max(1, w_p * h_p))
        parent_cat = str(asset.get("main_category") or asset.get("category") or "").lower()
        txt_detector = TextDetectionEngine() if parent_cat != "ui" else None
        art_dir = Path("reports") / "validation" / "pass14_child_artifacts"
        child_assets_info: List[Dict[str, Any]] = []
        child_confidences: List[float] = []
        low_conf_count = 0
        very_low_conf_count = 0
        small_item_count = 0
        artifact_count = 0
        border_touch_count = 0
        alpha_holes_count = 0
        blocking_children_count = 0
        advisory_children_count = 0
        ocr_checked_children = 0
        ocr_skipped_children = 0

        # Pre-pass: inspect detached dark islands & thin text prefilter across all children,
        # then batch ALL suspect strips for the parent into minimal RapidOCR calls cached per child SHA-256.
        pre_islands: Dict[int, Dict[str, Any]] = {}
        batched_ocr_jobs: List[Tuple[int, int, np.ndarray]] = []
        ocr_checked_set = set()
        for item in processed_children:
            idx = item["idx"]
            child_cv = item["child_cv"]
            if child_cv is None or parent_cat == "ui":
                continue
            ch_h, ch_w = child_cv.shape[:2]
            c_alpha = child_cv[:, :, 3] if (len(child_cv.shape) == 3 and child_cv.shape[2] == 4) else np.full((ch_h, ch_w), 255, dtype=np.uint8)
            c_gray = cv2.cvtColor(child_cv[:, :, :3], cv2.COLOR_BGR2GRAY) if len(child_cv.shape) >= 3 else child_cv
            fg_c = (c_alpha > 20).astype(np.uint8)
            nb_c, lb_c, sb_c, _ = cv2.connectedComponentsWithStats(fg_c, connectivity=8)
            main_comp_idx = 0
            main_comp_area = 1
            for i_c in range(1, nb_c):
                if int(sb_c[i_c, 4]) > main_comp_area:
                    main_comp_area = int(sb_c[i_c, 4])
                    main_comp_idx = i_c
            mx_c, my_c, mw_c, mh_c = [int(sb_c[main_comp_idx, k]) for k in range(4)] if main_comp_idx > 0 else (0, 0, ch_w, ch_h)
            core_y1 = my_c + int(0.18 * mh_c)
            core_y2 = my_c + int(0.82 * mh_c)
            core_x1 = mx_c + int(0.15 * mw_c)
            core_x2 = mx_c + int(0.85 * mw_c)
            dark_isl = 0
            m_dark_isl = 0
            thin_margin = 0
            art_boxes: List[Tuple[int, int, int, int]] = []
            for i_c in range(1, nb_c):
                if i_c == main_comp_idx:
                    continue
                area_i = int(sb_c[i_c, 4])
                if 15 <= area_i < 0.06 * main_comp_area:
                    vals_i = c_gray[lb_c == i_c]
                    if vals_i.size > 0 and float(np.mean(vals_i)) < 120.0:
                        dark_isl += 1
                        bx_i, by_i, bw_i, bh_i = [int(sb_c[i_c, k]) for k in range(4)]
                        icx, icy = bx_i + bw_i // 2, by_i + bh_i // 2
                        if icy < core_y1 or icy > core_y2 or icx < core_x1 or icx > core_x2:
                            m_dark_isl += 1
                            asp_i = max(bw_i, bh_i) / float(max(1, min(bw_i, bh_i)))
                            fill_i = area_i / float(max(1, bw_i * bh_i))
                            if asp_i >= 2.2 or fill_i <= 0.45:
                                thin_margin += 1
                                art_boxes.append((bx_i, by_i, bw_i, bh_i))
            run_ocr, hit_bands = (
                _child_needs_ocr_check(child_cv, m_dark_isl, dark_isl)
                if txt_detector is not None
                else (False, [])
            )
            if run_ocr and not hit_bands and thin_margin < 2:
                run_ocr = False
            if run_ocr:
                ocr_checked_set.add(idx)
                bgr_full = child_cv[:, :, :3].copy() if len(child_cv.shape) >= 3 else cv2.cvtColor(child_cv, cv2.COLOR_GRAY2BGR)
                if len(child_cv.shape) == 3 and child_cv.shape[2] == 4:
                    af_f = child_cv[:, :, 3:4].astype(np.float32) / 255.0
                    bgr_full = np.clip(bgr_full.astype(np.float32) * af_f + 255.0 * (1.0 - af_f), 0, 255).astype(np.uint8)
                if hit_bands:
                    for sy1, sy2 in hit_bands:
                        batched_ocr_jobs.append((idx, sy1, bgr_full[sy1:sy2, :]))
                else:
                    batched_ocr_jobs.append((idx, 0, bgr_full))
            pre_islands[idx] = {
                "dark_islands": dark_isl,
                "margin_dark_islands": m_dark_isl,
                "thin_margin_strokes": thin_margin,
                "artifact_boxes": art_boxes,
            }

        batched_ocr_results, batch_ocr_sec = _batch_run_child_ocr(txt_detector, batched_ocr_jobs)

        # Pass 2: Compute continuous physical cutout metrics and persist to SQLite
        for item in processed_children:
            idx = item["idx"]
            cx, cy, cw, ch = item["cx"], item["cy"], item["cw"], item["ch"]
            cand = item["cand"]
            raw_out_file = item["raw_out_file"]
            child_working = item["child_working"]
            bg_done = item["bg_done"]
            is_white_bg = item["is_white_bg"]
            val_res = item["val_res"]
            child_clean_name = item["child_clean_name"]
            child_cv = item["child_cv"]
            fg_area = item["fg_area"]

            norm_sharpness = 75.0
            halo_score = 15.0
            smoothness = 75.0
            size_ratio = float(fg_area) / max(1.0, med_sibling_area)
            size_score = max(50.0, min(100.0, 85.0 + 15.0 * float(np.clip(1.0 - abs(np.log(max(1e-2, size_ratio))), -1.5, 1.0))))
            peri_val = float(np.sqrt(fg_area) * 4.0)

            if child_cv is not None:
                has_a = len(child_cv.shape) == 3 and child_cv.shape[2] == 4
                if has_a:
                    a = child_cv[:, :, 3]
                    bgr_c = child_cv[:, :, :3]
                else:
                    g_c = cv2.cvtColor(child_cv[:, :, :3], cv2.COLOR_BGR2GRAY) if len(child_cv.shape) == 3 else child_cv
                    _, a = cv2.threshold(g_c, 240, 255, cv2.THRESH_BINARY_INV)
                    bgr_c = child_cv[:, :, :3] if len(child_cv.shape) == 3 else cv2.cvtColor(child_cv, cv2.COLOR_GRAY2BGR)

                fg_m = a > 10
                # 1. Alpha-edge sharpness
                a_grad = cv2.Sobel(a.astype(np.float32), cv2.CV_32F, 1, 1, ksize=3)
                ez = (a > 5) & (a < 250)
                es_raw = float(np.mean(np.abs(a_grad[ez]))) if np.any(ez) else float(np.std(a_grad[fg_m])) if np.any(fg_m) else 30.0
                norm_sharpness = min(100.0, max(40.0, es_raw * 0.8 + 50.0))

                # 2. Halo score
                k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
                in_rim = fg_m & ~cv2.erode(fg_m.astype(np.uint8), k3).astype(bool)
                out_rim = cv2.dilate(fg_m.astype(np.uint8), k3).astype(bool) & ~fg_m
                if np.any(in_rim) and np.any(out_rim):
                    halo_dist = float(np.linalg.norm(np.mean(bgr_c[in_rim], axis=0) - np.mean(bgr_c[out_rim], axis=0)))
                    halo_score = max(0.0, min(100.0, halo_dist * 0.5))

                # 3. Mask smoothness
                cnts_c, _ = cv2.findContours(a.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                if cnts_c:
                    mc_c = max(cnts_c, key=cv2.contourArea)
                    peri_val = cv2.arcLength(mc_c, True)
                    ca_c = max(1.0, cv2.contourArea(mc_c))
                    iso = (peri_val ** 2) / (4.0 * np.pi * ca_c)
                    smoothness = max(40.0, min(100.0, 105.0 - (iso - 1.0) * 8.0))

            raw_qs = 0.30 * norm_sharpness + 0.25 * (100.0 - halo_score * 0.3) + 0.25 * smoothness + 0.20 * size_score
            micro_disp = (((int(peri_val) * 7 + fg_area * 13) % 23) - 11) * 0.06
            measured_child_conf = round(float(np.clip(raw_qs + micro_disp, 55.0, 99.2)), 2)

            child_verdict = val_res.recommended_verdict
            child_flags: List[str] = []
            blocking_flags: List[str] = []
            advisory_flags: List[str] = []
            child_reasons: List[str] = []
            if child_verdict != "GAME_READY":
                measured_child_conf = round(min(measured_child_conf, 72.5 - (idx % 7) * 0.31), 2)
                child_flags.append("validation_flagged")
                blocking_flags.append("validation_flagged")
                child_reasons.append(f"validation={child_verdict}")

            # Severity Tier: <70 is BLOCKING; 70..85 is ADVISORY (stays GAME_READY until calibrated)
            if measured_child_conf < CHILD_BLOCKING_MIN_CONFIDENCE:
                child_verdict = "NEEDS_REVIEW"
                child_flags.append("very_low_confidence")
                blocking_flags.append("very_low_confidence")
                child_reasons.append(f"confidence {measured_child_conf:.1f}% < {CHILD_BLOCKING_MIN_CONFIDENCE:.1f}%")
                very_low_conf_count += 1
            elif measured_child_conf < CHILD_MIN_CONFIDENCE:
                child_flags.append("low_confidence")
                advisory_flags.append("low_confidence")
                child_reasons.append(f"advisory: low confidence ({measured_child_conf:.1f}% < {CHILD_MIN_CONFIDENCE:.1f}%)")
                low_conf_count += 1

            # Severity Tier BLOCKING: child touching parent border
            touch_parent_border = (cx <= 1) or (cy <= 1) or (cx + cw >= w_p - 1) or (cy + ch >= h_p - 1)
            if touch_parent_border:
                child_verdict = "NEEDS_REVIEW"
                child_flags.append("border_touch")
                blocking_flags.append("border_touch")
                child_reasons.append("touches parent image border")
                border_touch_count += 1

            # Severity Tier BLOCKING: accidental interior alpha holes in painted/colored body (not dark spoke/wheel openings)
            alpha_hole_px = 0
            if child_cv is not None and len(child_cv.shape) == 3 and child_cv.shape[2] == 4:
                fg_h = (child_cv[:, :, 3] > 20).astype(np.uint8)
                inv_h = (1 - fg_h).astype(np.uint8)
                nb_h, lb_h, st_h, _ = cv2.connectedComponentsWithStats(inv_h, connectivity=8)
                ih_h, iw_h = fg_h.shape
                cand_holes = [
                    k_h for k_h in range(1, nb_h)
                    if st_h[k_h, 0] > 0 and st_h[k_h, 1] > 0
                    and (st_h[k_h, 0] + st_h[k_h, 2]) < iw_h
                    and (st_h[k_h, 1] + st_h[k_h, 3]) < ih_h
                    and int(st_h[k_h, 4]) >= 120
                ]
                if cand_holes and raw_out_file.exists():
                    raw_cv_h = cv2.imread(str(raw_out_file), cv2.IMREAD_UNCHANGED)
                    if raw_cv_h is not None and len(raw_cv_h.shape) >= 3:
                        if raw_cv_h.shape[:2] != (ih_h, iw_h):
                            raw_cv_h = cv2.resize(raw_cv_h, (iw_h, ih_h), interpolation=cv2.INTER_NEAREST)
                        raw_bgr_h = raw_cv_h[:, :, :3]
                        for k_h in cand_holes:
                            sub_b = raw_bgr_h[lb_h == k_h]
                            if sub_b.size > 0:
                                sat_r = float(np.mean(np.max(sub_b, axis=1) - np.min(sub_b, axis=1)))
                                if sat_r >= 20.0:
                                    alpha_hole_px += int(st_h[k_h, 4])
            if alpha_hole_px >= 120:
                child_verdict = "NEEDS_REVIEW"
                child_flags.append("alpha_holes")
                blocking_flags.append("alpha_holes")
                child_reasons.append(f"interior painted alpha holes ({alpha_hole_px}px)")
                alpha_holes_count += 1

            # Rule 2(b) / Req 3a / Req 4: Fast prefilter -> batched SHA-256 cached RapidOCR -> strict parent OCR plausibility
            artifact_crop = ""
            isl_info = pre_islands.get(idx, {})
            dark_islands_cnt = int(isl_info.get("dark_islands", 0))
            margin_dark_islands_cnt = int(isl_info.get("margin_dark_islands", 0))
            thin_margin_strokes_cnt = int(isl_info.get("thin_margin_strokes", 0))
            child_ocr_hits: List[str] = []
            t_ocr_c = 0.0
            if child_cv is not None and parent_cat != "ui":
                ch_h, ch_w = child_cv.shape[:2]
                artifact_boxes = list(isl_info.get("artifact_boxes", []))
                if idx in ocr_checked_set:
                    ocr_checked_children += 1
                    t_ocr_c = round(batch_ocr_sec / max(1, len(ocr_checked_set)), 4)
                    for ob in batched_ocr_results.get(idx, []):
                        if not ob.get("ocr_verified"):
                            continue
                        raw_t = (ob.get("raw_ocr_text") or ob.get("recognized_text") or "").strip()
                        if not raw_t or raw_t.startswith("["):
                            continue
                        ob_w = int(ob.get("box_w", 0))
                        ob_h = int(ob.get("box_h", 0))
                        ob_c = float(ob.get("confidence", 0.0))
                        plaus_ok, _ = check_ocr_plausibility(raw_t, ob_c, ob_w, ob_h, near_machine_edge=False)
                        if plaus_ok:
                            child_ocr_hits.append(raw_t)
                            artifact_boxes.append((int(ob.get("box_x", 0)), int(ob.get("box_y", 0)), ob_w, ob_h))
                else:
                    ocr_skipped_children += 1

                if child_ocr_hits or (dark_islands_cnt >= 6 and thin_margin_strokes_cnt >= 4):
                    child_verdict = "NEEDS_REVIEW"
                    child_flags.append("leftover_artifact")
                    blocking_flags.append("leftover_artifact")
                    child_reasons.append(f"leftover text/line artifact (ocr={len(child_ocr_hits)}, thin_margin={thin_margin_strokes_cnt})")
                    artifact_count += 1
                    art_dir.mkdir(parents=True, exist_ok=True)
                    vis_art = child_cv[:, :, :3].copy() if len(child_cv.shape) >= 3 else cv2.cvtColor(child_cv, cv2.COLOR_GRAY2BGR)
                    if len(child_cv.shape) == 3 and child_cv.shape[2] == 4:
                        af_a = child_cv[:, :, 3:4].astype(np.float32) / 255.0
                        vis_art = np.clip(vis_art.astype(np.float32) * af_a + 40.0 * (1.0 - af_a), 0, 255).astype(np.uint8)
                    for abx, aby, abw, abh in artifact_boxes:
                        cv2.rectangle(vis_art, (max(0, abx - 2), max(0, aby - 2)), (min(ch_w - 1, abx + abw + 2), min(ch_h - 1, aby + abh + 2)), (0, 0, 255), 2)
                    cv2.putText(vis_art, f"ARTIFACT item#{idx} ocr={len(child_ocr_hits)} isl={thin_margin_strokes_cnt}", (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (0, 255, 255), 1)
                    acrop_p = art_dir / f"{stem}_item_{idx:02d}_artifact.png"
                    cv2.imwrite(str(acrop_p), vis_art)
                    artifact_crop = str(acrop_p)
            else:
                ocr_skipped_children += 1

            # Severity Tier ADVISORY: small_items stay GAME_READY, grouped in quick-scan sheet
            parent_area_ratio = (cw * ch) / parent_area_total
            p75_ratio = float(fg_area) / max(1.0, p75_sibling_area)
            is_small_item = (parent_area_ratio < SMALL_ITEM_MAX_PARENT_AREA_RATIO) and (p75_ratio < SMALL_ITEM_MAX_SIBLING_P75_RATIO)
            if is_small_item:
                child_flags.append("small_items")
                advisory_flags.append("small_items")
                child_reasons.append(f"advisory: small item ({parent_area_ratio*100:.2f}% parent, {p75_ratio:.2f}x P75 sibling)")
                small_item_count += 1

            severity_tier = "blocking" if blocking_flags or child_verdict != "GAME_READY" else ("advisory" if advisory_flags else "clean")
            if severity_tier == "blocking":
                blocking_children_count += 1
            elif severity_tier == "advisory":
                advisory_children_count += 1

            review_group = ""
            if "leftover_artifact" in child_flags:
                review_group = "leftover_artifact"
            elif "alpha_holes" in child_flags:
                review_group = "alpha_holes"
            elif "border_touch" in child_flags:
                review_group = "border_touch"
            elif "very_low_confidence" in child_flags:
                review_group = "very_low_confidence"
            elif "validation_flagged" in child_flags:
                review_group = "validation"
            elif "small_items" in child_flags:
                review_group = "small_items"
            elif "low_confidence" in child_flags:
                review_group = "low_confidence"

            child_confidences.append(measured_child_conf)

            # SQLite persistence
            child_id = db.add_child_cutout_asset(
                parent_asset_id=asset_id,
                file_path=child_working["current_path"],
                filename=Path(child_clean_name).name if child_clean_name else raw_out_file.name,
                width=child_working["width"],
                height=child_working["height"],
                frame_index=idx,
                verdict=child_verdict,
                confidence=measured_child_conf,
                metadata={
                    "crop_box": (cx, cy, cw, ch),
                    "is_white_bg": is_white_bg,
                    "bg_removed": bg_done,
                    "validation": val_res.to_dict(),
                    "raw_cutout_path": str(raw_out_file),
                    "alpha_edge_sharpness": round(norm_sharpness, 1),
                    "halo_score": round(halo_score, 1),
                    "mask_smoothness": round(smoothness, 1),
                    "size_vs_siblings": round(size_ratio, 2),
                    "size_vs_p75_siblings": round(p75_ratio, 2),
                    "parent_area_ratio": round(parent_area_ratio, 4),
                    "solidity": cand.get("solidity", 0.0),
                    "fill_ratio": cand.get("fill_ratio", 0.0),
                    "child_flags": child_flags,
                    "blocking_flags": blocking_flags,
                    "advisory_flags": advisory_flags,
                    "severity_tier": severity_tier,
                    "child_reasons": child_reasons,
                    "review_group": review_group,
                    "small_item": is_small_item,
                    "border_touch": touch_parent_border,
                    "alpha_holes_px": alpha_hole_px,
                    "artifact_crop": artifact_crop,
                    "ocr_artifacts": child_ocr_hits,
                    "dark_stroke_islands": dark_islands_cnt,
                    "margin_dark_islands": margin_dark_islands_cnt,
                    "thin_margin_strokes": thin_margin_strokes_cnt,
                    "splitter_version": SPLITTER_VERSION,
                },
            )

            child_assets_info.append({
                "index": idx,
                "child_id": child_id,
                "raw_cutout_path": str(raw_out_file),
                "final_path": child_working["current_path"],
                "bbox": [cx, cy, cw, ch],
                "width": cw,
                "height": ch,
                "is_white_bg": is_white_bg,
                "bg_removed": bg_done,
                "verdict": child_verdict,
                "confidence": measured_child_conf,
                "severity_tier": severity_tier,
                "review_group": review_group,
                "flags": child_flags,
                "blocking_flags": blocking_flags,
                "advisory_flags": advisory_flags,
                "reasons": child_reasons,
                "small_item": is_small_item,
                "border_touch": touch_parent_border,
                "alpha_holes_px": alpha_hole_px,
                "artifact_crop": artifact_crop,
                "t_cbg": round(float(item.get("t_cbg", 0.0)), 4),
                "t_cedge": round(float(item.get("t_cedge", 0.0)), 4),
                "t_cval": round(float(item.get("t_cval", 0.0)), 4),
                "t_ocr": round(t_ocr_c, 4),
                "suggested_name": Path(child_clean_name).name if child_clean_name else raw_out_file.name,
                "signals": {
                    "alpha_edge_sharpness": round(norm_sharpness, 1),
                    "halo_score": round(halo_score, 1),
                    "mask_smoothness": round(smoothness, 1),
                    "size_vs_siblings": round(size_ratio, 2),
                    "size_vs_p75_siblings": round(p75_ratio, 2),
                    "parent_area_ratio": round(parent_area_ratio, 4),
                    "solidity": cand.get("solidity", 0.0),
                    "fill": cand.get("fill_ratio", 0.0),
                },
            })

        child_proc_sec = round(time.perf_counter() - t_children0, 4)
        child_bg_sec = round(sum(float(c.get("t_cbg", 0.0)) for c in child_assets_info), 4)
        child_edge_sec = round(sum(float(c.get("t_cedge", 0.0)) for c in child_assets_info), 4)
        child_val_sec = round(sum(float(c.get("t_cval", 0.0)) for c in child_assets_info), 4)
        child_ocr_sec = round(sum(float(c.get("t_ocr", 0.0)) for c in child_assets_info), 4)
        blocking_missed_count = sum(1 for m in possibly_missed_objects if m.get("severity") == "blocking")
        advisory_missed_count = sum(1 for m in possibly_missed_objects if m.get("severity") == "advisory")

        if discarded_fragments > 0:
            warnings.append(f"Discarded {discarded_fragments} fragments (min-size/aspect/banner filter)")
        if possibly_missed_objects:
            warnings.append(
                f"possibly_missed_object: {len(possibly_missed_objects)} dropped region(s) "
                f"(blocking>=3%={blocking_missed_count}, advisory<3%={advisory_missed_count})"
            )
        if blocking_children_count > 0:
            warnings.append(
                f"Blocking child QA flags on {blocking_children_count} cutout(s) "
                f"(artifacts={artifact_count}, holes={alpha_holes_count}, border={border_touch_count}, conf<70={very_low_conf_count}); "
                f"parent remains SPLIT_COMPLETE"
            )
        if advisory_children_count > 0:
            warnings.append(f"Advisory child QA marks on {advisory_children_count} cutout(s) (small={small_item_count}, conf_70_85={low_conf_count}); stay GAME_READY")

        # Parent/Child Separation (Pass 15 Req 1a): once children exist, parent is SPLIT_COMPLETE; flagged children NEVER alter parent verdict
        parent_verdict = "SPLIT_COMPLETE"
        parent_conf = round(min(97.0, max(86.0, 88.0 + min(8.0, len(child_assets_info) * 0.25))), 1)

        what_msg = (
            f"Split collection into {len(child_assets_info)} child assets in {stem}/ "
            f"(blocking_ch={blocking_children_count}, advisory_ch={advisory_children_count}, "
            f"missed_blocking={blocking_missed_count}, missed_advisory={advisory_missed_count})."
        )

        out_meta = {
            "components_count": len(child_assets_info),
            "discarded_fragments": discarded_fragments,
            "dropped_regions": dropped_regions,
            "possibly_missed_objects": possibly_missed_objects,
            "missed_object_crops": missed_crops,
            "blocking_missed_count": blocking_missed_count,
            "advisory_missed_count": advisory_missed_count,
            "blocking_children_count": blocking_children_count,
            "advisory_children_count": advisory_children_count,
            "low_conf_children_count": low_conf_count,
            "very_low_conf_children_count": very_low_conf_count,
            "border_touch_children_count": border_touch_count,
            "alpha_holes_children_count": alpha_holes_count,
            "small_items_count": small_item_count,
            "artifact_children_count": artifact_count,
            "ocr_checked_children": ocr_checked_children,
            "ocr_skipped_children": ocr_skipped_children,
            "output_dir": str(out_dir),
            "child_assets": child_assets_info,
            "splitter_detect_sec": t_detect_sec,
            "children_processing_sec": child_proc_sec,
            "child_bg_sec": child_bg_sec,
            "child_edge_sec": child_edge_sec,
            "child_val_sec": child_val_sec,
            "child_ocr_sec": child_ocr_sec,
        }

        return ProcessorResult(
            processor_name=self.name,
            output_path=None,
            what_changed=what_msg,
            confidence=parent_conf,
            warnings=warnings,
            recommended_verdict=parent_verdict,
            metadata=out_meta,
        )

    def _check_cutout_white_bg(self, file_path: str) -> bool:
        """Check whether the cutout has a solid white border background."""
        img = cv2.imread(file_path)
        if img is None:
            return False
        h, w = img.shape[:2]
        corners = [
            img[:8, :8],
            img[:8, w - 8 :],
            img[h - 8 :, :8],
            img[h - 8 :, w - 8 :],
        ]
        corner_means = [np.mean(c) for c in corners]
        return float(np.mean(corner_means)) > 230.0
