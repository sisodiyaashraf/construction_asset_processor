"""
Validation & Re-Check Processor (Step 1 Processor Architecture)
Re-evaluates the output result to verify quality, true transparency, and absence of text/watermarks.
Uses baseline comparison for inpaint verification rather than absolute re-detection.
"""

from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np
from core.processors.base import BaseProcessor, ProcessorResult, get_current_input


class ValidationProcessor(BaseProcessor):
    """Quality gate verifying mobile runtime readiness and confirming defects are gone."""

    name = "validate"
    display_name = "Quality Validation & Re-Check"
    description = "Checks dimensions, blur, true alpha, and verifies that flagged defects disappeared."
    default_settings = {
        "min_dimension": 48,
        "min_blur_score": 20.0,
        "require_transparency": True,
    }

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to all final and intermediate assets."""
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        file_path = get_current_input(asset)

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
                what_changed="Corrupted file header on result",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        h, w = cv_img.shape[:2]
        channels = 1 if len(cv_img.shape) == 2 else cv_img.shape[2]
        warnings = []
        verdict = "GAME_READY"
        confidence = 96.0

        # 1. Dimension bounds
        if w < cfg["min_dimension"] or h < cfg["min_dimension"]:
            warnings.append(f"Image resolution too small ({w}×{h} < {cfg['min_dimension']}px)")
            verdict = "REJECTED"
            confidence = 35.0

        # 2. Blur score
        gray = cv2.cvtColor(cv_img[:, :, :3], cv2.COLOR_BGR2GRAY) if channels >= 3 else cv_img
        blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        if blur_score < cfg["min_blur_score"] and (w >= 100 and h >= 100):
            warnings.append(f"Image is blurry (sharpness score {blur_score:.1f} < {cfg['min_blur_score']})")
            # Blurry image warrants NEEDS_REGENERATE
            verdict = "NEEDS_REGENERATE"
            confidence = 45.0

        # 3. True transparency check (for non-scenes)
        # Rule (Task 5): scenes and backgrounds are never downgraded for lacking alpha
        comp_t = str(asset.get("composition_type", "")).lower()
        cat_t = str(asset.get("main_category", "")).lower()
        is_scene = comp_t in ("background_scene", "scene") or cat_t in ("environment", "background_scene")
        is_collection = comp_t in ("multiple_objects", "overlapping_objects") or bool(asset.get("is_split"))
        has_alpha = False
        if channels == 4:
            alpha = cv_img[:, :, 3]
            has_alpha = int(np.sum(alpha < 240)) > (h * w * 0.03)

        if cfg["require_transparency"] and not is_scene and not is_collection and not has_alpha:
            warnings.append("Asset lacks transparent background (requires manual cutoff or review)")
            if verdict == "GAME_READY":
                verdict = "NEEDS_REVIEW"

        # Signal-based confidence measurement (Step 5)
        sharpness_comp = min(100.0, max(40.0, blur_score / 2.5))
        alpha_comp = 100.0 if (has_alpha or is_scene or is_collection) else 75.0
        confidence = round(0.6 * sharpness_comp + 0.4 * alpha_comp, 1)

        # 4. Baseline Re-Check Logic (Step 3):
        # Compare before vs after ROI gradient energy. NEEDS_REGENERATE only if
        # the SAME verified region still shows the mark after cleanup (energy_after >= 0.75 * energy_before).
        before_path = asset.get("pipeline_before_path") or asset.get("original_path")
        before_gray = None
        if before_path and Path(before_path).exists():
            b_img = cv2.imread(str(before_path), cv2.IMREAD_UNCHANGED)
            if b_img is not None:
                before_gray = cv2.cvtColor(b_img[:, :, :3], cv2.COLOR_BGR2GRAY) if len(b_img.shape) >= 3 else b_img

        residual_rois = []
        text_regions = asset.get("text_regions_inpainted") or []
        t_path = asset.get("text_inpaint_path")
        t_gray = gray
        if t_path and Path(t_path).exists():
            t_img = cv2.imread(str(t_path), cv2.IMREAD_UNCHANGED)
            if t_img is not None:
                t_gray = cv2.cvtColor(t_img[:, :, :3], cv2.COLOR_BGR2GRAY) if len(t_img.shape) >= 3 else t_img

        for r in text_regions:
            bx = int(r.get("box_x", r.get("x", 0)))
            by = int(r.get("box_y", r.get("y", 0)))
            bw = int(r.get("box_w", r.get("width", 0)))
            bh = int(r.get("box_h", r.get("height", 0)))
            roi_after = t_gray[by : by + bh, bx : bx + bw]
            if roi_after.size > 0:
                energy_after = float(np.mean(np.abs(cv2.Sobel(roi_after, cv2.CV_32F, 1, 0, ksize=3))))
                energy_before = energy_after
                if before_gray is not None and by + bh <= before_gray.shape[0] and bx + bw <= before_gray.shape[1]:
                    roi_before = before_gray[by : by + bh, bx : bx + bw]
                    if roi_before.size > 0:
                        energy_before = float(np.mean(np.abs(cv2.Sobel(roi_before, cv2.CV_32F, 1, 0, ksize=3))))

                reduc_pct = ((energy_before - energy_after) / max(1e-5, energy_before)) * 100.0
                residual_rois.append({
                    "type": "text", "box": (bx, by, bw, bh),
                    "energy_before": round(energy_before, 2), "energy_after": round(energy_after, 2),
                    "reduction_pct": round(reduc_pct, 1),
                })
                # Residual verified mark check: energy did not drop significantly (< 25% reduction) and remains high
                if energy_after > 35.0 and energy_after >= 0.75 * energy_before:
                    warnings.append(f"Verified text remains after cleanup at ({bx}, {by}) [before: {energy_before:.1f}, after: {energy_after:.1f}]")
                    verdict = "NEEDS_REGENERATE"
                    confidence = min(confidence, 55.0)

        wm_candidates = asset.get("watermark_candidates_inpainted") or []
        w_path = asset.get("wm_inpaint_path")
        w_img_full = None
        w_gray = gray
        if w_path and Path(w_path).exists():
            w_img_full = cv2.imread(str(w_path), cv2.IMREAD_UNCHANGED)
            if w_img_full is not None:
                w_gray = cv2.cvtColor(w_img_full[:, :, :3], cv2.COLOR_BGR2GRAY) if len(w_img_full.shape) >= 3 else w_img_full

        for c in wm_candidates:
            bx = int(c.get("x", c.get("box_x", 0)))
            by = int(c.get("y", c.get("box_y", 0)))
            bw = int(c.get("width", c.get("box_w", 0)))
            bh = int(c.get("height", c.get("box_h", 0)))

            if c.get("is_sparkle") or c.get("detection_method") == "gemini_sparkle_ncc" or c.get("detector") == "gemini_sparkle_ncc":
                from core.watermark_engine import WatermarkDetectionEngine
                wm_eng = WatermarkDetectionEngine()
                s_before = float(c.get("residual_score_before", c.get("ncc_score", c.get("candidate_score", c.get("score", 0.0)))))
                if w_img_full is not None:
                    s_after = float(wm_eng.score_sparkle_box(w_img_full, bx, by, bw, bh))
                else:
                    s_after = float(c.get("residual_score_after", 0.0))
                reduc_pct = ((s_before - max(0.0, s_after)) / max(1e-5, s_before)) * 100.0 if s_before > 0 else 100.0
                residual_rois.append({
                    "type": "gemini_sparkle_ncc", "box": (bx, by, bw, bh),
                    "score_before": round(s_before, 4), "score_after": round(s_after, 4),
                    "reduction_pct": round(reduc_pct, 1),
                })
                if s_before > 0 and reduc_pct < 50.0:
                    warnings.append(f"Verified sparkle remains after cleanup at ({bx}, {by}) [NCC: {s_before:.3f} -> {s_after:.3f}, drop {reduc_pct:.1f}% < 50%]")
                    verdict = "NEEDS_REGENERATE"
                    confidence = min(confidence, 55.0)
                continue

            roi_after = w_gray[by : by + bh, bx : bx + bw]
            if roi_after.size > 0:
                energy_after = float(np.mean(np.abs(cv2.Sobel(roi_after, cv2.CV_32F, 1, 0, ksize=3))))
                energy_before = energy_after
                if before_gray is not None and by + bh <= before_gray.shape[0] and bx + bw <= before_gray.shape[1]:
                    roi_before = before_gray[by : by + bh, bx : bx + bw]
                    if roi_before.size > 0:
                        energy_before = float(np.mean(np.abs(cv2.Sobel(roi_before, cv2.CV_32F, 1, 0, ksize=3))))

                reduc_pct = ((energy_before - energy_after) / max(1e-5, energy_before)) * 100.0
                residual_rois.append({
                    "type": "watermark", "box": (bx, by, bw, bh),
                    "energy_before": round(energy_before, 2), "energy_after": round(energy_after, 2),
                    "reduction_pct": round(reduc_pct, 1),
                })
                if energy_after > 35.0 and energy_after >= 0.75 * energy_before:
                    warnings.append(f"Verified watermark remains after cleanup at ({bx}, {by}) [before: {energy_before:.1f}, after: {energy_after:.1f}]")
                    verdict = "NEEDS_REGENERATE"
                    confidence = min(confidence, 55.0)

        summary = "All quality checks passed: clean, sharp, valid RGBA" if not warnings else "; ".join(warnings)

        return ProcessorResult(
            processor_name=self.name,
            output_path=str(file_path),
            what_changed=summary,
            confidence=confidence,
            warnings=warnings,
            recommended_verdict=verdict,
            metadata={
                "width": w, "height": h, "blur_score": round(blur_score, 1),
                "has_transparency": has_alpha, "residual_evaluations": residual_rois
            },
        )
