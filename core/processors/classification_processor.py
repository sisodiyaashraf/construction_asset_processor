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

CLASSIFIER_VERSION = "3.1.0"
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

        # Periodic 2-tone neutral checkerboard test across corners
        chk_patches = [
            (g_f[8:136, 8:136], hsv[8:136, 8:136, 1]),
            (g_f[8:136, max(8, w - 136):w - 8], hsv[8:136, max(8, w - 136):w - 8, 1]),
            (g_f[max(8, h - 136):h - 8, 8:136], hsv[max(8, h - 136):h - 8, 8:136, 1]),
        ]
        checker_hits = 0
        for cg, cs in chk_patches:
            if cg.shape[0] < 80 or cg.shape[1] < 80:
                continue
            neutral_frac = float(np.mean(cs < 18.0))
            cg_z = cg - np.mean(cg)
            den = float(np.sum(cg_z ** 2))
            max_ac = 0.0
            if den > 1e-2:
                for d in range(14, 52, 2):
                    if d < cg.shape[0] - 4 and d < cg.shape[1] - 4:
                        ac_y = float(np.sum(cg_z[:-d, :] * cg_z[d:, :]) / den)
                        ac_x = float(np.sum(cg_z[:, :-d] * cg_z[:, d:]) / den)
                        max_ac = max(max_ac, min(ac_y, ac_x))
            if neutral_frac > 0.80 and max_ac > 0.55 and float(np.std(cg)) > 10.0:
                checker_hits += 1
        is_checkerboard = checker_hits >= 2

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
            "flat_white_border_frac": round(flat_white_brd, 3),
            "white_row_ratio": round(white_row_ratio, 3),
            "max_quadrant_white_frac": round(max_q_white, 3),
            "min_quadrant_std": round(min_q_std, 2),
            "top_bottom_color_diff": round(tb_color_diff, 1),
            "ground_continuity": round(ground_cont, 3),
            "top_sky_saturation": round(top_sat, 1),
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
        if scene_sig["full_frame_scene"]:
            scene_score = max(scene_score, 0.96)

        # Sprite sheet score strictly from physical visual signals (aspect ratio or multi-row sequence grid)
        is_multi_row_seq = bg_is_white and (row_bands >= 6) and (small_frame_count >= 20) and (comp_count == 0)
        sprite_score = 0.95 if (aspect >= cfg["sprite_sheet_aspect_ratio"] or is_multi_row_seq) else 0.10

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
        uncertain = (margin < 0.15) and (best_comp != "sprite_sheet") and (not scene_sig["full_frame_scene"])

        # Main category derived strictly from measured visual composition (zero filename keywords)
        if best_comp == "background_scene":
            category = "environment"
        else:
            category = "other"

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
                "scores": {k: round(v, 2) for k, v in scores.items()},
            },
        )
