"""
Watermark Cleanup Processor (Step 1 Processor Architecture)
Detects watermark / attribution signatures in corners and removes them with non-destructive inpainting.
Includes check-only mode on protected categories, cluster rejection review routing,
and inpaint safety guards to protect machinery structure.
"""

from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np
from app.config import OUTPUT_DIR
from core.processors.base import BaseProcessor, ProcessorResult, get_current_input, resolve_non_destructive_path
from core.watermark_engine import WatermarkDetectionEngine


class WatermarkProcessor(BaseProcessor):
    """Detects attribution / logo candidates and removes them via inpainting."""

    name = "watermark_cleanup"
    display_name = "Watermark Detection & Inpaint"
    description = "Removes watermarks, stock signatures, and attribution stamps on a copy."
    default_settings = {
        "max_total_area_ratio": 0.05,
        "inpaint_radius": 3,
        "mask_dilation": 2,
    }

    def __init__(self):
        self.detector = WatermarkDetectionEngine()

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to all cataloged assets for detection."""
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        file_path = get_current_input(asset)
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
        detect_out = self.detector.detect_watermarks(file_path)
        if len(detect_out) == 4:
            candidates, ver, method, meta = detect_out
        else:
            candidates = detect_out[0]
            meta = {}

        # Check category protection (environment, background scenes, sprite sheets, ui)
        cat = str(asset.get("main_category") or asset.get("category") or "").lower()
        comp = str(asset.get("composition_type") or "").lower()
        is_protected = cat in ("environment", "background_scene", "sprite_sheet", "ui") or comp in ("background_scene", "sprite_sheet")

        # Handle cluster rejection (Task 7): Route to review with lowered confidence
        if meta.get("cluster_rejected"):
            count = meta.get("cluster_count", 0)
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Corner cluster rejected ({count} candidates); natural texture detected in corners",
                confidence=72.0,
                warnings=[f"Corner cluster rejected ({count} candidates); natural texture detected; routed to review"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"cluster_rejected": True, "cluster_count": count},
            )

        # If no candidates detected
        if not candidates:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Detection complete: 0 watermark marks detected ({'protected category; clean' if is_protected else 'clean asset'})",
                confidence=100.0,
                recommended_verdict="GAME_READY",
            )

        # If protected category: CHECK-ONLY (Task 2)
        if is_protected:
            # Save inspection crops without inpainting
            val_dir = Path("reports") / "validation"
            val_dir.mkdir(parents=True, exist_ok=True)
            stem = Path(filename).stem
            img_bgr = cv2.imread(str(file_path))
            if img_bgr is not None:
                h, w = img_bgr.shape[:2]
                for idx, c in enumerate(candidates, start=1):
                    bx, by = int(c.get("x", 0)), int(c.get("y", 0))
                    bw, bh = int(c.get("width", 0)), int(c.get("height", 0))
                    pad = 20
                    cx1, cy1 = max(0, bx - pad), max(0, by - pad)
                    cx2, cy2 = min(w, bx + bw + pad), min(h, by + bh + pad)
                    if cx2 > cx1 and cy2 > cy1:
                        crop = img_bgr[cy1:cy2, cx1:cx2]
                        cv2.imwrite(str(val_dir / f"{stem}_wm_flag_{idx}.png"), crop)

            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Check-only: flagged {len(candidates)} candidate mark(s) on protected {cat}/{comp}; preserved without edits",
                confidence=74.0,
                warnings=[f"Watermark candidate detected on protected {cat} asset; flagged for review without editing"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"wm_candidates_count": len(candidates), "is_protected": True},
            )

        # HARD RULE (User Step 2): If more than 2 candidates are detected on one image,
        # treat all detections as false positives. Do not inpaint. Keep original, route to NEEDS_REVIEW, attach crops.
        if len(candidates) > 2:
            val_dir = Path("reports") / "validation" / "false_positive_caps"
            val_dir.mkdir(parents=True, exist_ok=True)
            stem = Path(filename).stem
            img_bgr = cv2.imread(str(file_path))
            if img_bgr is not None:
                h, w = img_bgr.shape[:2]
                for idx, c in enumerate(candidates, start=1):
                    bx = int(c.get("x", c.get("box_x", 0)))
                    by = int(c.get("y", c.get("box_y", 0)))
                    bw = int(c.get("width", c.get("box_w", 0)))
                    bh = int(c.get("height", c.get("box_h", 0)))
                    pad = 15
                    cx1, cy1 = max(0, bx - pad), max(0, by - pad)
                    cx2, cy2 = min(w, bx + bw + pad), min(h, by + bh + pad)
                    if cx2 > cx1 and cy2 > cy1:
                        crop = img_bgr[cy1:cy2, cx1:cx2]
                        cv2.imwrite(str(val_dir / f"{stem}_wm_fp_{idx}.png"), crop)

            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Hard rule triggered: {len(candidates)} watermark candidates detected (> 2 cap); treated as false positive cluster. Kept original copy without inpainting.",
                confidence=72.0,
                warnings=[f"Detected {len(candidates)} watermark candidates (> 2 cap); treated as false positive cluster and preserved for review"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"detected_candidates": len(candidates), "candidate_crops_dir": str(val_dir), "false_positive_cluster": True},
            )

        # HARD RULE (Task 3): When on, it is check-only unless compact (<= 6% width) AND high contrast (>= 35)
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
        gray = cv2.cvtColor(cv_img[:, :, :3], cv2.COLOR_BGR2GRAY) if len(cv_img.shape) >= 3 else cv_img

        non_qualifying = []
        qualifying = []
        for c in candidates:
            bx = int(c.get("x", c.get("box_x", 0)))
            by = int(c.get("y", c.get("box_y", 0)))
            bw = int(c.get("width", c.get("box_w", 0)))
            bh = int(c.get("height", c.get("box_h", 0)))
            roi = gray[by : by + bh, bx : bx + bw]
            contrast = float(np.max(roi) - np.min(roi)) if roi.size > 0 else float(c.get("contrast", 0.0))
            is_compact = (bw <= int(w * 0.06)) and (bh <= int(h * 0.06))
            is_high_contrast = (contrast >= 35.0)

            c["measured_contrast"] = contrast
            c["is_compact"] = is_compact

            if is_compact and is_high_contrast:
                qualifying.append(c)
            else:
                non_qualifying.append(c)

        # If any candidate does NOT meet compact + high contrast: CHECK-ONLY (no inpaint, route to review)
        if non_qualifying:
            val_dir = Path("reports") / "validation" / "wm_check_only"
            val_dir.mkdir(parents=True, exist_ok=True)
            stem = Path(filename).stem
            check_crops = []
            for idx, c in enumerate(non_qualifying, start=1):
                bx, by = int(c.get("x", c.get("box_x", 0))), int(c.get("y", c.get("box_y", 0)))
                bw, bh = int(c.get("width", c.get("box_w", 0))), int(c.get("height", c.get("box_h", 0)))
                pad = 15
                cx1, cy1 = max(0, bx - pad), max(0, by - pad)
                cx2, cy2 = min(w, bx + bw + pad), min(h, by + bh + pad)
                if cx2 > cx1 and cy2 > cy1:
                    crop = cv_img[cy1:cy2, cx1:cx2]
                    cpath = val_dir / f"{stem}_wm_nonqualifying_{idx}.png"
                    cv2.imwrite(str(cpath), crop)
                    check_crops.append(str(cpath))

            conf_val = round(max(55.0, min(80.0, 78.0 - len(non_qualifying) * 4.0)), 1)
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Check-only rule triggered: candidate watermark not qualifying (width > 6% or contrast < 35); preserved for review without inpainting",
                confidence=conf_val,
                warnings=["Candidate watermark does not meet compact (<=6% width) and high contrast (>=35) criteria; preserved for review"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"non_qualifying_candidates": len(non_qualifying), "crops": check_crops, "active_risk_flag": "watermark_non_qualifying"},
            )

        # Qualifying candidates: Inpaint with Safety Guard
        total_pixels = h * w
        mask = np.zeros((h, w), dtype=np.uint8)
        wm_pixel_count = 0

        for c in qualifying:
            bx = int(c.get("x", c.get("box_x", 0)))
            by = int(c.get("y", c.get("box_y", 0)))
            bw = int(c.get("width", c.get("box_w", 0)))
            bh = int(c.get("height", c.get("box_h", 0)))

            x1, y1 = max(0, bx), max(0, by)
            x2, y2 = min(w, bx + bw), min(h, by + bh)
            if x2 > x1 and y2 > y1:
                mask[y1:y2, x1:x2] = 255
                wm_pixel_count += (x2 - x1) * (y2 - y1)

        area_ratio = wm_pixel_count / float(max(1, total_pixels))
        if area_ratio > cfg["max_total_area_ratio"]:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Watermark signature covers {area_ratio*100:.1f}% of image; preserved without inpaint",
                confidence=70.0,
                warnings=["Watermark area too large for safe inpainting; routed to review"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"wm_candidates_count": len(candidates)},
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
                warnings=["Candidate overlaps machinery edges; preserved without inpaint for review"],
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

        # Save before/after inspection crops
        val_dir = Path("reports") / "validation"
        val_dir.mkdir(parents=True, exist_ok=True)
        stem = Path(filename).stem
        for idx, c in enumerate(candidates, start=1):
            bx = int(c.get("x", c.get("box_x", 0)))
            by = int(c.get("y", c.get("box_y", 0)))
            bw = int(c.get("width", c.get("box_w", 0)))
            bh = int(c.get("height", c.get("box_h", 0)))
            pad = 20
            cx1, cy1 = max(0, bx - pad), max(0, by - pad)
            cx2, cy2 = min(w, bx + bw + pad), min(h, by + bh + pad)
            if cx2 > cx1 and cy2 > cy1:
                crop_before = bgr[cy1:cy2, cx1:cx2]
                crop_after = inpainted_bgr[cy1:cy2, cx1:cx2]
                sep = np.zeros((crop_before.shape[0], 3, 3), dtype=np.uint8)
                sep[:, :] = [0, 165, 255]
                combined = np.hstack([crop_before, sep, crop_after])
                crop_file = val_dir / f"{stem}_wm_candidate_{idx}.png"
                cv2.imwrite(str(crop_file), combined)

        inpainted = np.dstack([inpainted_bgr, cv_img[:, :, 3]]) if has_alpha else inpainted_bgr

        out_dir = Path(OUTPUT_DIR) / "pipeline" / "watermark_cleanup"
        out_path = resolve_non_destructive_path(out_dir, filename, "wm_cleaned")
        cv2.imwrite(str(out_path), inpainted)

        return ProcessorResult(
            processor_name=self.name,
            output_path=str(out_path),
            what_changed=f"Inpainted {len(candidates)} watermark region(s) on non-destructive copy",
            confidence=88.0,
            warnings=["Inpainted watermark copy saved for review"],
            recommended_verdict="GAME_READY",
            metadata={"wm_candidates_count": len(candidates), "inpaint_path": str(out_path), "candidates": candidates},
        )
