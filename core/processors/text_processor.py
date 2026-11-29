"""
Text Cleanup Processor (Step 1 Processor Architecture)
Detects embedded text/labels and removes them via non-destructive OpenCV inpainting.
Includes check-only mode on protected categories and inpaint safety guards to protect machinery structure.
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
    description = "Detects unwanted letters/numbers and inpaints them on a copy. Skips edits on protected categories."
    default_settings = {
        "max_total_area_ratio": 0.05,     # Max 5% of total image area
        "max_region_area_ratio": 0.015,   # Max 1.5% of image area per single region
        "inpaint_radius": 3,
        "mask_dilation": 2,
    }

    def __init__(self):
        self.detector = TextDetectionEngine()

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to all cataloged assets for detection."""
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

        # 1. Run detection on all assets
        detect_res = self.detector.detect_text(file_path, asset)
        regions = detect_res[0] if isinstance(detect_res, tuple) else detect_res

        # Check category protection (environment, background scenes, sprite sheets, ui)
        cat = str(asset.get("main_category") or asset.get("category") or "").lower()
        comp = str(asset.get("composition_type") or "").lower()
        is_protected = cat in ("environment", "background_scene", "sprite_sheet", "ui") or comp in ("background_scene", "sprite_sheet")

        if not regions:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Detection complete: 0 text regions detected ({'protected category; clean' if is_protected else 'clean asset'})",
                confidence=100.0,
                recommended_verdict="GAME_READY",
            )

        # If protected category: CHECK-ONLY (Task 2)
        if is_protected:
            val_dir = Path("reports") / "validation"
            val_dir.mkdir(parents=True, exist_ok=True)
            stem = Path(filename).stem
            img_bgr = cv2.imread(str(file_path))
            if img_bgr is not None:
                h, w = img_bgr.shape[:2]
                for idx, r in enumerate(regions, start=1):
                    bx = int(r.get("box_x", r.get("x", 0)))
                    by = int(r.get("box_y", r.get("y", 0)))
                    bw = int(r.get("box_w", r.get("width", 0)))
                    bh = int(r.get("box_h", r.get("height", 0)))
                    pad = 20
                    cx1, cy1 = max(0, bx - pad), max(0, by - pad)
                    cx2, cy2 = min(w, bx + bw + pad), min(h, by + bh + pad)
                    if cx2 > cx1 and cy2 > cy1:
                        crop = img_bgr[cy1:cy2, cx1:cx2]
                        cv2.imwrite(str(val_dir / f"{stem}_text_flag_{idx}.png"), crop)

            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Check-only: flagged {len(regions)} text region(s) on protected {cat}/{comp}; preserved without edits",
                confidence=74.0,
                warnings=[f"Text region detected on protected {cat} asset; flagged for review without editing"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"text_regions_count": len(regions), "is_protected": True},
            )

        # HARD RULE (User Step 2): If more than 2 regions are detected on one image,
        # treat all detections as false positives. Do not inpaint. Keep original, route to NEEDS_REVIEW, attach crops.
        if len(regions) > 2:
            val_dir = Path("reports") / "validation" / "false_positive_caps"
            val_dir.mkdir(parents=True, exist_ok=True)
            stem = Path(filename).stem
            img_bgr = cv2.imread(str(file_path))
            if img_bgr is not None:
                h, w = img_bgr.shape[:2]
                for idx, r in enumerate(regions, start=1):
                    bx = int(r.get("box_x", r.get("x", 0)))
                    by = int(r.get("box_y", r.get("y", 0)))
                    bw = int(r.get("box_w", r.get("width", 0)))
                    bh = int(r.get("box_h", r.get("height", 0)))
                    pad = 15
                    cx1, cy1 = max(0, bx - pad), max(0, by - pad)
                    cx2, cy2 = min(w, bx + bw + pad), min(h, by + bh + pad)
                    if cx2 > cx1 and cy2 > cy1:
                        crop = img_bgr[cy1:cy2, cx1:cx2]
                        cv2.imwrite(str(val_dir / f"{stem}_text_fp_{idx}.png"), crop)

            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Hard rule triggered: {len(regions)} candidate text regions detected (> 2 cap); treated as false positive cluster. Kept original copy without inpainting.",
                confidence=72.0,
                warnings=[f"Detected {len(regions)} candidate text regions (> 2 cap); treated as false positive cluster and preserved for review"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"detected_regions": len(regions), "candidate_crops_dir": str(val_dir), "false_positive_cluster": True},
            )

        # Non-protected category: Inpaint with Safety Guard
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
        mask = np.zeros((h, w), dtype=np.uint8)
        text_pixel_count = 0
        exceeds_region_cap = False

        for r in regions:
            bx = int(r.get("box_x", r.get("x", 0)))
            by = int(r.get("box_y", r.get("y", 0)))
            bw = int(r.get("box_w", r.get("width", 0)))
            bh = int(r.get("box_h", r.get("height", 0)))

            reg_area_ratio = (bw * bh) / float(max(1, total_pixels))
            if reg_area_ratio > cfg["max_region_area_ratio"]:
                exceeds_region_cap = True

            x1, y1 = max(0, bx), max(0, by)
            x2, y2 = min(w, bx + bw), min(h, by + bh)
            if x2 > x1 and y2 > y1:
                mask[y1:y2, x1:x2] = 255
                text_pixel_count += (x2 - x1) * (y2 - y1)

        total_area_ratio = text_pixel_count / float(max(1, total_pixels))
        if total_area_ratio > cfg["max_total_area_ratio"] or exceeds_region_cap:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Candidate text exceeds safety area cap ({total_area_ratio*100:.1f}% total); preserved without inpainting",
                confidence=72.0,
                warnings=["Text area exceeds 5% cap or single region cap; preserved for manual review"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"detected_regions": len(regions), "area_ratio": total_area_ratio},
            )

        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (cfg["mask_dilation"] * 2 + 1, cfg["mask_dilation"] * 2 + 1))
        dilated_mask = cv2.dilate(mask, kernel)

        # INPAINT SAFETY GUARD: Structural Edge Check
        # Detect if machinery structure (hydraulic lines, boom, bucket teeth) enters/crosses the inpaint mask
        gray = cv2.cvtColor(cv_img[:, :, :3], cv2.COLOR_BGR2GRAY) if len(cv_img.shape) >= 3 else cv_img
        smooth = cv2.bilateralFilter(gray, 7, 50, 50)
        structural_edges = cv2.Canny(smooth, 50, 150)
        mask_boundary = cv2.morphologyEx(dilated_mask, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
        boundary_crossings = np.count_nonzero((structural_edges > 0) & (mask_boundary > 0))

        if boundary_crossings > 25:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed="Inpaint safety guard triggered: candidate overlaps machinery structure; inpaint aborted to protect machine edges",
                confidence=72.0,
                warnings=["Candidate overlaps fine machine edges (hydraulics/tracks/boom); preserved for review"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"structural_overlap_pixels": int(boundary_crossings)},
            )

        has_alpha = len(cv_img.shape) == 3 and cv_img.shape[2] == 4
        bgr = cv_img[:, :, :3] if has_alpha else cv_img

        inpainted_bgr = cv2.inpaint(bgr, dilated_mask, cfg["inpaint_radius"], cv2.INPAINT_TELEA)

        # INPAINT SAFETY GUARD: Outside-mask pixel diff check
        diff_outside = np.abs(inpainted_bgr.astype(np.int16) - bgr.astype(np.int16))
        max_diff_outside = np.max(diff_outside[dilated_mask == 0]) if np.any(dilated_mask == 0) else 0

        if max_diff_outside > 1:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed="Inpaint safety guard failed: pixels outside mask were altered; reverted to original copy",
                confidence=60.0,
                warnings=["Pixels outside inpaint mask were modified; reverted for safety"],
                recommended_verdict="NEEDS_REVIEW",
            )

        val_dir = Path("reports") / "validation"
        val_dir.mkdir(parents=True, exist_ok=True)
        stem = Path(filename).stem
        for idx, r in enumerate(regions, start=1):
            bx = int(r.get("box_x", r.get("x", 0)))
            by = int(r.get("box_y", r.get("y", 0)))
            bw = int(r.get("box_w", r.get("width", 0)))
            bh = int(r.get("box_h", r.get("height", 0)))
            pad = 20
            cx1, cy1 = max(0, bx - pad), max(0, by - pad)
            cx2, cy2 = min(w, bx + bw + pad), min(h, by + bh + pad)
            if cx2 > cx1 and cy2 > cy1:
                crop_before = bgr[cy1:cy2, cx1:cx2]
                crop_after = inpainted_bgr[cy1:cy2, cx1:cx2]
                sep = np.zeros((crop_before.shape[0], 3, 3), dtype=np.uint8)
                sep[:, :] = [0, 165, 255]
                combined = np.hstack([crop_before, sep, crop_after])
                crop_file = val_dir / f"{stem}_text_region_{idx}.png"
                cv2.imwrite(str(crop_file), combined)

        inpainted = np.dstack([inpainted_bgr, cv_img[:, :, 3]]) if has_alpha else inpainted_bgr

        out_dir = Path(OUTPUT_DIR) / "pipeline" / "text_cleanup"
        out_path = resolve_non_destructive_path(out_dir, filename, "text_cleaned")
        cv2.imwrite(str(out_path), inpainted)

        return ProcessorResult(
            processor_name=self.name,
            output_path=str(out_path),
            what_changed=f"Removed {len(regions)} text region(s) via OpenCV inpainting ({total_area_ratio*100:.1f}% area)",
            confidence=88.0,
            warnings=["Inpainted text copy saved for review"],
            recommended_verdict="GAME_READY",
            metadata={"text_regions_count": len(regions), "inpaint_path": str(out_path), "regions": regions},
        )
