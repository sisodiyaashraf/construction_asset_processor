"""
Validation & Re-Check Processor (Step 1 Processor Architecture)
Re-evaluates the output result to verify quality, true transparency, and absence of text/watermarks.
"""

from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np
from core.processors.base import BaseProcessor, ProcessorResult
from core.text_engine import TextDetectionEngine
from core.watermark_engine import WatermarkDetectionEngine


class ValidationProcessor(BaseProcessor):
    """Quality gate verifying mobile runtime readiness and confirming defects are gone."""

    name = "validate"
    display_name = "Quality Validation & Re-Check"
    description = "Checks dimensions, blur, true alpha, and re-checks that text/watermarks are completely gone."
    default_settings = {
        "min_dimension": 48,
        "min_blur_score": 20.0,
        "require_transparency": True,
    }

    def __init__(self):
        self.text_detector = TextDetectionEngine()
        self.wm_detector = WatermarkDetectionEngine()

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to all final and intermediate assets."""
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        file_path = Path(asset.get("processed_path") or asset.get("current_path") or asset.get("original_path") or "")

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
        confidence = 98.0

        # 1. Dimension bounds
        if w < cfg["min_dimension"] or h < cfg["min_dimension"]:
            warnings.append(f"Image resolution too small ({w}×{h} < {cfg['min_dimension']}px)")
            verdict = "REJECTED"
            confidence = 40.0

        # 2. Blur score
        gray = cv2.cvtColor(cv_img[:, :, :3], cv2.COLOR_BGR2GRAY) if channels >= 3 else cv_img
        blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        if blur_score < cfg["min_blur_score"] and (w >= 100 and h >= 100):
            warnings.append(f"Image is blurry (sharpness score {blur_score:.1f})")
            if verdict != "REJECTED":
                verdict = "REJECTED"
                confidence = 50.0

        # 3. True transparency check (for non-scenes)
        is_scene = str(asset.get("composition_type", "")).lower() in ("background_scene", "scene")
        has_alpha = False
        if channels == 4:
            alpha = cv_img[:, :, 3]
            has_alpha = int(np.sum(alpha < 240)) > (h * w * 0.05)

        if cfg["require_transparency"] and not is_scene and not has_alpha:
            warnings.append("Asset lacks transparent background")
            if verdict == "GAME_READY":
                verdict = "NEEDS_REVIEW"
                confidence = 70.0

        # 4. Re-check for leftover text and watermarks on the RESULT
        text_res = self.text_detector.detect_text(file_path)
        text_regions = text_res[0] if isinstance(text_res, tuple) else text_res
        if text_regions:
            warnings.append(f"Leftover text detected on result ({len(text_regions)} region(s))")
            verdict = "NEEDS_REGENERATE"
            confidence = 45.0

        wm_res = self.wm_detector.detect_watermarks(file_path)
        wm_candidates = wm_res[0] if isinstance(wm_res, tuple) else wm_res
        if wm_candidates:
            warnings.append(f"Leftover watermark signature detected ({len(wm_candidates)} candidate(s))")
            verdict = "NEEDS_REGENERATE"
            confidence = 45.0

        summary = "All quality checks passed: clean, sharp, valid RGBA" if not warnings else "; ".join(warnings)

        return ProcessorResult(
            processor_name=self.name,
            output_path=str(file_path),
            what_changed=summary,
            confidence=confidence,
            warnings=warnings,
            recommended_verdict=verdict,
            metadata={"width": w, "height": h, "blur_score": blur_score, "has_transparency": has_alpha},
        )
