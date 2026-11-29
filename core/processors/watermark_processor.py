"""
Watermark Cleanup Processor (Step 1 Processor Architecture)
Detects watermark / attribution signatures and removes them with non-destructive inpainting.
"""

from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np
from app.config import OUTPUT_DIR
from core.processors.base import BaseProcessor, ProcessorResult, resolve_non_destructive_path
from core.watermark_engine import WatermarkDetectionEngine


class WatermarkProcessor(BaseProcessor):
    """Detects attribution / logo candidates and removes them via inpainting."""

    name = "watermark_cleanup"
    display_name = "Watermark Detection & Inpaint"
    description = "Removes watermarks, stock signatures, and attribution stamps on a copy."
    default_settings = {
        "corner_margin_ratio": 0.15,
        "max_inpaint_area_ratio": 0.08,
        "inpaint_radius": 3,
    }

    def __init__(self):
        self.detector = WatermarkDetectionEngine()

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to all cataloged assets."""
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

        # 1. Detect watermark candidates
        wm_res = self.detector.detect_watermarks(file_path)
        candidates = wm_res[0] if isinstance(wm_res, tuple) else wm_res
        if not candidates:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed="No watermark or attribution signatures detected",
                confidence=100.0,
                recommended_verdict="GAME_READY",
            )

        cv_img = cv2.imread(str(file_path), cv2.IMREAD_UNCHANGED)
        if cv_img is None:
            return ProcessorResult(
                processor_name=self.name,
                what_changed="Failed to decode image for watermark inpainting",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        h, w = cv_img.shape[:2]
        total_pixels = h * w
        mask = np.zeros((h, w), dtype=np.uint8)
        wm_pixel_count = 0

        for c in candidates:
            if isinstance(c, dict):
                bx = int(c.get("x", c.get("box_x", 0)))
                by = int(c.get("y", c.get("box_y", 0)))
                bw = int(c.get("width", c.get("box_w", 0)))
                bh = int(c.get("height", c.get("box_h", 0)))
            elif isinstance(c, (list, tuple)) and len(c) >= 4:
                bx, by, bw, bh = int(c[0]), int(c[1]), int(c[2]), int(c[3])
            else:
                bx = getattr(c, "x", getattr(c, "box_x", 0))
                by = getattr(c, "y", getattr(c, "box_y", 0))
                bw = getattr(c, "width", getattr(c, "box_w", 0))
                bh = getattr(c, "height", getattr(c, "box_h", 0))

            x1, y1 = max(0, bx - 2), max(0, by - 2)
            x2, y2 = min(w, bx + bw + 2), min(h, by + bh + 2)
            if x2 > x1 and y2 > y1:
                mask[y1:y2, x1:x2] = 255
                wm_pixel_count += (x2 - x1) * (y2 - y1)

        area_ratio = wm_pixel_count / float(max(1, total_pixels))
        if area_ratio > cfg["max_inpaint_area_ratio"]:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Watermark signature covers {area_ratio*100:.1f}% of image (too large to inpaint)",
                confidence=50.0,
                warnings=["Watermark area too large for artifact-free inpainting"],
                recommended_verdict="NEEDS_REGENERATE",
                metadata={"wm_candidates_count": len(candidates)},
            )

        has_alpha = len(cv_img.shape) == 3 and cv_img.shape[2] == 4
        bgr = cv_img[:, :, :3] if has_alpha else cv_img

        inpainted_bgr = cv2.inpaint(bgr, mask, cfg["inpaint_radius"], cv2.INPAINT_TELEA)
        inpainted = np.dstack([inpainted_bgr, cv_img[:, :, 3]]) if has_alpha else inpainted_bgr

        out_dir = Path(OUTPUT_DIR) / "pipeline" / "watermark_cleanup"
        out_path = resolve_non_destructive_path(out_dir, filename, "wm_cleaned")
        cv2.imwrite(str(out_path), inpainted)

        return ProcessorResult(
            processor_name=self.name,
            output_path=str(out_path),
            what_changed=f"Inpainted {len(candidates)} watermark region(s) on non-destructive copy",
            confidence=80.0,
            warnings=["Inpainted watermark copy saved for review"],
            recommended_verdict="NEEDS_REVIEW",
            metadata={"wm_candidates_count": len(candidates), "inpaint_path": str(out_path)},
        )
