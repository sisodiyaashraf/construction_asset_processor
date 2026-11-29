"""
Text Cleanup Processor (Step 1 Processor Architecture)
Detects embedded text/labels and removes them via non-destructive OpenCV inpainting.
"""

from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np
from app.config import OUTPUT_DIR
from core.processors.base import BaseProcessor, ProcessorResult, resolve_non_destructive_path
from core.text_engine import TextDetectionEngine


class TextProcessor(BaseProcessor):
    """Detects text/numbers and removes them with OpenCV inpainting on a copy."""

    name = "text_cleanup"
    display_name = "Text Detection & Inpaint"
    description = "Detects unwanted letters/numbers and inpaints them on a copy. Skips intentional UI text."
    default_settings = {
        "skip_ui": True,
        "max_inpaint_area_ratio": 0.10,    # If text covers > 10% of image area, flag for regeneration
        "inpaint_radius": 3,
        "mask_dilation": 3,
    }

    def __init__(self):
        self.detector = TextDetectionEngine()

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Skip intentional UI elements like buttons or badge text."""
        cat = str(asset.get("main_category", "")).lower()
        if cat in ("ui", "game_interface"):
            return False
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        file_path = Path(asset.get("current_path") or asset.get("original_path") or "")
        filename = asset.get("filename", "")

        if not file_path.exists():
            return ProcessorResult(
                processor_name=self.name,
                what_changed="File not found on disk",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        # 1. Detect text regions
        regions = self.detector.detect_text(file_path)
        if not regions:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed="No text or numbers detected (clean asset)",
                confidence=100.0,
                recommended_verdict="GAME_READY",
            )

        cv_img = cv2.imread(str(file_path), cv2.IMREAD_UNCHANGED)
        if cv_img is None:
            return ProcessorResult(
                processor_name=self.name,
                what_changed="Unable to decode image for text inpainting",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        h, w = cv_img.shape[:2]
        total_pixels = h * w

        # Build inpaint mask
        mask = np.zeros((h, w), dtype=np.uint8)
        text_pixel_count = 0

        for r in regions:
            if isinstance(r, dict):
                bx = int(r.get("box_x", r.get("x", 0)))
                by = int(r.get("box_y", r.get("y", 0)))
                bw = int(r.get("box_w", r.get("width", 0)))
                bh = int(r.get("box_h", r.get("height", 0)))
            elif isinstance(r, (list, tuple)) and len(r) >= 4:
                bx, by, bw, bh = int(r[0]), int(r[1]), int(r[2]), int(r[3])
            else:
                bx = getattr(r, "x", getattr(r, "box_x", 0))
                by = getattr(r, "y", getattr(r, "box_y", 0))
                bw = getattr(r, "width", getattr(r, "box_w", 0))
                bh = getattr(r, "height", getattr(r, "box_h", 0))

            x1, y1 = max(0, bx), max(0, by)
            x2, y2 = min(w, bx + bw), min(h, by + bh)
            if x2 > x1 and y2 > y1:
                mask[y1:y2, x1:x2] = 255
                text_pixel_count += (x2 - x1) * (y2 - y1)

        # Dilate mask slightly for complete character coverage
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (cfg["mask_dilation"] * 2 + 1, cfg["mask_dilation"] * 2 + 1))
        mask = cv2.dilate(mask, kernel)

        # Check if text is too large to inpaint cleanly
        area_ratio = text_pixel_count / float(max(1, total_pixels))
        if area_ratio > cfg["max_inpaint_area_ratio"]:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Text occupies {area_ratio*100:.1f}% of image (too large for clean inpainting)",
                confidence=60.0,
                warnings=["Text region is too large for artifact-free inpainting"],
                recommended_verdict="NEEDS_REGENERATE",
                metadata={"detected_regions": len(regions), "area_ratio": area_ratio},
            )

        # Perform inpainting on BGR channels
        has_alpha = len(cv_img.shape) == 3 and cv_img.shape[2] == 4
        bgr = cv_img[:, :, :3] if has_alpha else cv_img

        inpainted_bgr = cv2.inpaint(bgr, mask, cfg["inpaint_radius"], cv2.INPAINT_TELEA)

        if has_alpha:
            inpainted = np.dstack([inpainted_bgr, cv_img[:, :, 3]])
        else:
            inpainted = inpainted_bgr

        # Non-destructive copy output
        out_dir = Path(OUTPUT_DIR) / "pipeline" / "text_cleanup"
        out_path = resolve_non_destructive_path(out_dir, filename, "text_cleaned")
        cv2.imwrite(str(out_path), inpainted)

        return ProcessorResult(
            processor_name=self.name,
            output_path=str(out_path),
            what_changed=f"Removed {len(regions)} text region(s) via OpenCV inpainting ({area_ratio*100:.1f}% area)",
            confidence=85.0,
            warnings=["Inpainted copy saved for review"],
            recommended_verdict="NEEDS_REVIEW",
            metadata={"text_regions_count": len(regions), "inpaint_path": str(out_path)},
        )
