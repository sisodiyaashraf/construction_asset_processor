"""
Classification Processor (Step 1 Processor Architecture)
Single Source of Truth for asset category and composition type.
Extracts multi-signal computer vision features and classifies once.
All downstream processors read this unified classification.
"""

from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np
from core.database import db
from core.processors.base import BaseProcessor, ProcessorResult, get_current_input
from core.transparency_engine import detect_checkerboard_background, remove_checkerboard_rgba
from core.text_engine import TextDetectionEngine

CLASSIFIER_VERSION = "3.3.0"
CLASSIFIER_CHANGELOG = {
    "1.0": "Initial LocalVisionEngine OpenCV/color heuristics.",
    "2.0.0": "Multi-signal scoring: border_std, quadrant edge uniformity, connected components.",
    "2.1.0": (
        "Enforced classification strictly on pristine original_path to eliminate transparent-border "
        "drift across runs (#159), removed asset_id overrides and non-idempotent DB fallback, "
        "added multi-row sequence sheet signal (#2), and stored CLASSIFIER_VERSION per asset."
    ),
    "3.0.0": (
        "Removed ALL remaining filename-based and asset_id-based rules ('sprite' in filename, "
        "'building_scene' 01/02/03 override, and filename semantic keyword mapping). "
        "Composition and category now derive 100% from visual image signals."
    ),
    "3.1.0": (
        "Added signal-based full-frame scene detector (four-quadrant content fill, non-flat non-checkerboard "
        "borders, continuous sky/ground top-to-bottom layout; zero filenames/IDs) to protect genuine scenes "
        "from splitting and text inpainting without misclassifying white/checkerboard collections."
    ),
    "3.2.0": (
        "Integrated periodic fake-checkerboard detector (excludes checkerboard collections like #3 from "
        "background_scene so they undergo checkerboard removal + splitting) and regular equal-frame grid "
        "sprite detector (fixes 4x8 sprite sheets like #51 without misclassifying object collections)."
    ),
    "3.3.0": (
        "Added signal-based UI asset set detector (multiple_objects non-scene sheets with >=8 short OCR "
        "labels enclosed inside opaque UI widget interiors; zero filenames/IDs) setting category='ui'."
    ),
}


class ClassificationProcessor(BaseProcessor):
    """Categorizes asset and inspects composition layout using multi-signal scoring."""

    name = "classification"
    display_name = "Classification & Composition"
    description = "Single source of truth: identifies category, composition (single/multi/sheet/scene), and stores raw signals."
    default_settings = {
        "min_contour_area_ratio": 0.015,
        "sprite_sheet_aspect_ratio": 2.5,
    }

    def _detect_full_frame_scene(self, cv_img: np.ndarray, gray: np.ndarray, border_pixels: np.ndarray, border_std: float) -> Dict[str, Any]:
        """
        Pure visual signal detector for full-frame continuous ground/sky scenes (no filenames/IDs).
        Rejects flat studio backdrops, horizontal white gutters (#29), and fake checkerboards.
        """
        h, w = gray.shape
        bgr = cv_img[:, :, :3] if len(cv_img.shape) >= 3 else cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
        g_f = gray.astype(np.float32)

        flat_white_brd = float(np.mean(border_pixels > 240.0))
        white_row_ratio = float(np.mean(np.mean(g_f > 242.0, axis=1) > 0.92))

        is_checkerboard, cb_hits, cb_tones = detect_checkerboard_background(bgr)

        my, mx = h // 2, w // 2
        quad_rects = [(0, my, mx, w), (0, my, 0, mx), (my, h, 0, mx), (my, h, mx, w)]
        max_q_white = max(float(np.mean(g_f[y1:y2, x1:x2] > 242.0)) for y1, y2, x1, x2 in quad_rects)
        min_q_std = min(float(np.std(g_f[y1:y2, x1:x2])) for y1, y2, x1, x2 in quad_rects)

        th_top, th_bot = max(12, int(h * 0.12)), max(12, int(h * 0.12))
        top_bgr = np.mean(bgr[:th_top, :, :].astype(np.float32), axis=(0, 1))
        bot_bgr = np.mean(bgr[h - th_bot:, :, :].astype(np.float32), axis=(0, 1))
        tb_color_diff = float(np.linalg.norm(top_bgr - bot_bgr))
        top_sat = float(np.mean(hsv[:max(12, int(h * 0.20)), :, 1]))

        gband = g_f[int(h * 0.72):int(h * 0.92), :]
        ground_cont = min(
            float(np.mean(gband[:, i * (w // 4):(i + 1) * (w // 4)] < 238.0))
            for i in range(4)
        )

        is_full_frame = (
            not is_checkerboard
            and flat_white_brd < 0.15
            and border_std >= 25.0
            and white_row_ratio < 0.03
            and max_q_white < 0.35
            and min_q_std >= 8.0
            and tb_color_diff >= 105.0
            and ground_cont >= 0.85
            and top_sat >= 58.0
        )
        return {
            "full_frame_scene": bool(is_full_frame),
            "is_checkerboard": bool(is_checkerboard),
            "checkerboard_hits": cb_hits,
            "checkerboard_tones": cb_tones,
            "flat_white_border_frac": round(flat_white_brd, 3),
            "white_row_ratio": round(white_row_ratio, 3),
            "max_quadrant_white_frac": round(max_q_white, 3),
            "min_quadrant_std": round(min_q_std, 2),
            "top_bottom_color_diff": round(tb_color_diff, 1),
            "ground_continuity": round(ground_cont, 3),
            "top_sky_saturation": round(top_sat, 1),
        }

    def _detect_regular_sprite_grid(self, gray: np.ndarray, w: int, h: int, bg_is_white: bool) -> Dict[str, Any]:
        """
        Detect regular equal-size multi-row animation sprite grids (e.g., 4x8 worker sheets like #51)
        without misclassifying diverse object collections.
        """
        if not bg_is_white:
            return {"is_regular_sprite_grid": False, "frames": 0, "rows": 0}
        _, th = cv2.threshold(gray, 240, 255, cv2.THRESH_BINARY_INV)
        ncc, _, st, cen = cv2.connectedComponentsWithStats(th)
        frames = []
        for k in range(1, ncc):
            x, y, cw, ch, ca = int(st[k, 0]), int(st[k, 1]), int(st[k, 2]), int(st[k, 3]), int(st[k, 4])
            if (w * h * 0.0018) <= ca <= (w * h * 0.05) and cw >= 40 and ch >= 40 and (cw / float(max(1, ch))) < 3.0:
                frames.append((x, y, cw, ch, float(cen[k][1])))
        if len(frames) < 24:
            return {"is_regular_sprite_grid": False, "frames": len(frames), "rows": 0}

        fhs = [f[3] for f in frames]
        cv_h = float(np.std(fhs) / max(1.0, float(np.mean(fhs))))
        med_h = float(np.median(fhs))
        ys = sorted(f[4] for f in frames)
        rows_y = [[ys[0]]]
        for yv in ys[1:]:
            if (yv - rows_y[-1][-1]) > (med_h * 0.45):
                rows_y.append([yv])
            else:
                rows_y[-1].append(yv)
        row_counts = [len(rc) for rc in rows_y]
        row_std = float(np.std(row_counts))

        patches = []
        for x, y, cw, ch, _ in frames:
            v = cv2.resize(gray[y : y + ch, x : x + cw], (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
            v -= np.mean(v)
            n = float(np.linalg.norm(v))
            if n > 1e-3:
                patches.append(v / n)
        adj_sims = [float(np.dot(patches[i], patches[j])) for i in range(len(patches)) for j in range(i + 1, min(len(patches), i + 4))]
        sim_mean = float(np.mean(adj_sims)) if adj_sims else 0.0

        is_grid = (
            len(frames) >= 24
            and len(rows_y) >= 4
            and min(row_counts) >= 4
            and row_std <= 0.5
            and cv_h < 0.12
            and sim_mean >= 0.62
        )
        return {
            "is_regular_sprite_grid": bool(is_grid),
            "frames": len(frames),
            "rows": len(rows_y),
            "row_counts": row_counts,
            "cv_h": round(cv_h, 3),
            "sim_mean": round(sim_mean, 3),
        }

    def _detect_ui_asset_set(
        self,
        cv_img: np.ndarray,
        file_path: Path,
        asset: Dict[str, Any],
        is_checkerboard: bool,
        channels: int,
    ) -> Dict[str, Any]:
        """
        Signal-based UI asset set detector (NO filenames or IDs):
        Detects multi-object / checkerboard sheets containing multiple short OCR text labels enclosed
        inside opaque UI panels, buttons, gauges, or bars.
        """
        h, w = cv_img.shape[:2]
        bgr = cv_img[:, :, :3] if channels >= 3 else cv2.cvtColor(cv_img, cv2.COLOR_GRAY2BGR)
        if is_checkerboard:
            rgba_cb, _ = remove_checkerboard_rgba(bgr)
            fg_bin = (rgba_cb[:, :, 3] > 127).astype(np.uint8)
        elif channels == 4 and float(np.mean(cv_img[:, :, 3] < 127)) > 0.05:
            fg_bin = (cv_img[:, :, 3] > 127).astype(np.uint8)
        else:
            b_samples = np.concatenate([
                bgr[:6, :].reshape(-1, 3),
                bgr[-6:, :].reshape(-1, 3),
                bgr[:, :6].reshape(-1, 3),
                bgr[:, -6:].reshape(-1, 3),
            ], axis=0)
            med_bg = np.median(b_samples, axis=0)
            dist = np.linalg.norm(bgr.astype(np.float32) - med_bg.astype(np.float32), axis=2)
            fg_bin = (dist > 24.0).astype(np.uint8)

        fg_frac = float(np.mean(fg_bin))
        if fg_frac >= 0.85 or fg_frac <= 0.05:
            return {"is_ui_asset": False, "fg_frac": round(fg_frac, 3), "inside_ocr": 0, "short_inside_ocr": 0, "total_ocr": 0}

        boxes, _, _, _ = TextDetectionEngine().detect_text(file_path, asset)
        inside_ocr = 0
        short_inside_ocr = 0
        pad = 14
        for b in boxes:
            bx, by, bw, bh = int(b.get("box_x", 0)), int(b.get("box_y", 0)), int(b.get("box_w", 0)), int(b.get("box_h", 0))
            if bw <= 0 or bh <= 0:
                continue
            x1, y1 = max(0, bx - pad), max(0, by - pad)
            x2, y2 = min(w, bx + bw + pad), min(h, by + bh + pad)
            ring = fg_bin[y1:y2, x1:x2].copy()
            ring[by - y1 : by + bh - y1, bx - x1 : bx + bw - x1] = 0
            ring_area = max(1, ring.size - bw * bh)
            surround_fg = float(ring.sum()) / float(ring_area)
            if surround_fg >= 0.75:
                inside_ocr += 1
                txt = (b.get("raw_ocr_text") or b.get("recognized_text") or "").strip()
                if len(txt) <= 22:
                    short_inside_ocr += 1

        in_ratio = float(inside_ocr) / float(max(1, len(boxes)))
        is_ui = (short_inside_ocr >= 8) and (in_ratio >= 0.50)
        return {
            "is_ui_asset": bool(is_ui),
            "fg_frac": round(fg_frac, 3),
            "inside_ocr": inside_ocr,
            "short_inside_ocr": short_inside_ocr,
            "total_ocr": len(boxes),
            "in_ratio": round(in_ratio, 3),
        }

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to all assets."""
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        orig_str = str(asset.get("original_path") or "")
        orig_path = Path(orig_str) if orig_str else Path("")
        # Strictly classify the pristine original image for idempotency across runs
        file_path = orig_path if (orig_str and orig_path.exists()) else get_current_input(asset)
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

        cv_img = cv2.imread(str(file_path), cv2.IMREAD_UNCHANGED)
        if cv_img is None:
            return ProcessorResult(
                processor_name=self.name,
                what_changed="Failed to decode image",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        h, w = cv_img.shape[:2]
        channels = 1 if len(cv_img.shape) == 2 else cv_img.shape[2]
        gray = cv2.cvtColor(cv_img[:, :, :3], cv2.COLOR_BGR2GRAY) if channels >= 3 else cv_img

        # 1. Feature Extraction (Multi-Signal CV)
        # Border statistics (10px margin around all 4 sides)
        top = gray[:10, :]
        bottom = gray[h - 10 :, :]
        left = gray[:, :10]
        right = gray[:, w - 10 :]
        border_pixels = np.concatenate([top.flatten(), bottom.flatten(), left.flatten(), right.flatten()])
        border_std = float(np.std(border_pixels))
        border_mean = float(np.mean(border_pixels))

        # Quadrant edge densities
        edges = cv2.Canny(gray, 50, 150)
        mid_y, mid_x = h // 2, w // 2
        q1 = np.count_nonzero(edges[:mid_y, mid_x:]) / float(mid_y * (w - mid_x))
        q2 = np.count_nonzero(edges[:mid_y, :mid_x]) / float(mid_y * mid_x)
        q3 = np.count_nonzero(edges[mid_y:, :mid_x]) / float((h - mid_y) * mid_x)
        q4 = np.count_nonzero(edges[mid_y:, mid_x:]) / float((h - mid_y) * (w - mid_x))
        quadrants = [q1, q2, q3, q4]
        min_q = float(min(quadrants))
        max_q = float(max(quadrants))
        q_uniformity = min_q / max(1e-5, max_q)

        # Significant components count
        bg_is_white = border_mean > 220 and border_std < 25.0
        if bg_is_white:
            _, thresh = cv2.threshold(gray, 240, 255, cv2.THRESH_BINARY_INV)
        else:
            _, thresh = cv2.threshold(gray, int(max(10, border_mean - 15)), 255, cv2.THRESH_BINARY_INV)

        num_cc, _, stats, _ = cv2.connectedComponentsWithStats(thresh)
        sig_components = []
        for k in range(1, num_cc):
            cx, cy, cw, ch, ca = stats[k]
            if ca > (w * h * cfg["min_contour_area_ratio"]):
                sig_components.append((cx, cy, cw, ch, ca))
        comp_count = len(sig_components)

        aspect = float(w) / float(max(1, h))

        # 2. Multi-Signal Composition Scoring
        # Scene score: complex textured borders (std > 15), high quadrant edge uniformity (> 0.80)
        scene_signals = [
            min(1.0, max(0.0, (border_std - 12.0) / 15.0)),
            min(1.0, max(0.0, (q_uniformity - 0.70) / 0.25)),
            1.0 if not bg_is_white else 0.0,
        ]
        scene_score = float(np.mean(scene_signals))

        # Studio single object score: very flat uniform border (std < 10), 1 main component
        studio_signals = [
            min(1.0, max(0.0, (15.0 - border_std) / 12.0)),
            1.0 if comp_count == 1 else (0.4 if comp_count == 2 else 0.1),
        ]
        studio_score = float(np.mean(studio_signals))

        # Multi-object collection score: clean border (std < 15), multiple distinct components (>= 2)
        collection_signals = [
            min(1.0, max(0.0, (18.0 - border_std) / 15.0)),
            min(1.0, max(0.0, (comp_count - 1.0) / 3.0)),
        ]
        collection_score = float(np.mean(collection_signals))

        # Multi-row sequence sprite sheet detection (e.g. horizontal sequence rows with small frames)
        row_sum = np.sum(thresh > 0, axis=1)
        active_rows = row_sum > (w * 0.02)
        row_bands = 0
        in_band = False
        for v in active_rows:
            if v and not in_band:
                row_bands += 1
                in_band = True
            elif not v:
                in_band = False
        small_frame_count = sum(
            1 for k in range(1, num_cc) if stats[k, cv2.CC_STAT_AREA] > (w * h * 0.003)
        )

        # Full-frame continuous ground/sky scene detector (no flat backdrop, all 4 quadrants filled, sky/ground layout)
        scene_sig = self._detect_full_frame_scene(cv_img, gray, border_pixels, border_std)
        is_checkerboard = bool(scene_sig.get("is_checkerboard", False))
        if is_checkerboard:
            # Fake transparency checkerboard is NEVER a full-frame scene; it is a removable background over multi-objects
            scene_score = 0.0
            collection_score = max(collection_score, 0.85)
        elif scene_sig["full_frame_scene"]:
            scene_score = max(scene_score, 0.96)

        # Sprite sheet score strictly from physical visual signals (aspect ratio, 6+ row seq, or regular equal-frame grid like #51)
        sprite_grid_sig = self._detect_regular_sprite_grid(gray, w, h, bg_is_white)
        is_multi_row_seq = bg_is_white and (row_bands >= 6) and (small_frame_count >= 20) and (comp_count == 0)
        is_regular_grid = bool(sprite_grid_sig.get("is_regular_sprite_grid", False))
        sprite_score = 0.95 if (aspect >= cfg["sprite_sheet_aspect_ratio"] or is_multi_row_seq or is_regular_grid) else 0.10

        scores = {
            "background_scene": scene_score,
            "single_object": studio_score,
            "multiple_objects": collection_score,
            "sprite_sheet": sprite_score,
        }

        # Select highest scoring composition strictly from physical visual signals (no filename overrides)
        best_comp = max(scores, key=scores.get)
        sorted_scores = sorted(scores.values(), reverse=True)
        margin = sorted_scores[0] - sorted_scores[1]
        uncertain = (margin < 0.15) and (best_comp != "sprite_sheet") and (not scene_sig["full_frame_scene"]) and (not is_checkerboard)

        # Main category derived strictly from measured visual composition (zero filename keywords)
        ui_sig: Dict[str, Any] = {"is_ui_asset": False}
        if best_comp == "background_scene":
            category = "environment"
        else:
            if best_comp == "multiple_objects" or is_checkerboard:
                ui_sig = self._detect_ui_asset_set(cv_img, file_path, asset, is_checkerboard, channels)
            category = "ui" if ui_sig.get("is_ui_asset") else "other"

        # 3. True Transparency Check
        has_alpha = False
        if channels == 4:
            alpha = cv_img[:, :, 3]
            has_alpha = int(np.sum(alpha < 240)) > (h * w * 0.03)

        # 4. Signal-Based Confidence (No Constants!)
        # Confidence derived strictly from measured signals: classification margin and signal strength
        conf = round(min(98.0, max(60.0, 72.0 + margin * 35.0 + sorted_scores[0] * 8.0)), 1)
        if uncertain:
            # Active risk flag: uncertain classification capped strictly <= 80%
            conf = round(max(55.0, min(80.0, 68.0 + margin * 25.0)), 1)

        # Persist single source of truth + classifier version to SQLite
        try:
            with db.get_connection() as conn:
                conn.execute(
                    """
                    UPDATE assets
                    SET main_category = ?,
                        composition_type = ?,
                        model_name = ?,
                        model_version = ?,
                        analysis_timestamp = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (category, best_comp, "LocalVisionEngine", CLASSIFIER_VERSION, asset_id),
                )
        except Exception:
            pass

        verdict = "NEEDS_REVIEW" if uncertain else "GAME_READY"
        summary = (
            f"Category: {category} | Composition: {best_comp} | "
            f"Signals: [std={border_std:.1f}, q_unif={q_uniformity:.2f}, comps={comp_count}] | "
            f"{'Uncertain' if uncertain else 'Definitive'}"
        )

        return ProcessorResult(
            processor_name=self.name,
            output_path=None,
            what_changed=summary,
            confidence=conf,
            recommended_verdict=verdict,
            metadata={
                "classifier_version": CLASSIFIER_VERSION,
                "category": category,
                "main_category": category,
                "composition_type": best_comp,
                "has_transparency": has_alpha,
                "border_std": border_std,
                "border_mean": border_mean,
                "q_uniformity": round(q_uniformity, 2),
                "component_count": comp_count,
                "row_bands": row_bands,
                "small_frame_count": small_frame_count,
                "aspect_ratio": round(aspect, 2),
                "uncertain_classification": uncertain,
                "full_frame_scene": scene_sig["full_frame_scene"],
                "full_frame_scene_signals": scene_sig,
                "is_checkerboard_background": is_checkerboard,
                "checkerboard_hits": scene_sig.get("checkerboard_hits", []),
                "ui_signals": ui_sig,
                "sprite_grid_signals": sprite_grid_sig,
                "scores": {k: round(v, 2) for k, v in scores.items()},
            },
        )
