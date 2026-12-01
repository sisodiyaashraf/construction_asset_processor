"""
Text Cleanup Processor (Step 1 Processor Architecture)
Detects embedded text/labels and removes them via non-destructive OpenCV inpainting.
Includes check-only mode on protected categories and inpaint safety guards to protect machinery structure.
"""

import re
import time
from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np
from app.config import OUTPUT_DIR
from core.processors.base import BaseProcessor, ProcessorResult, get_current_input, resolve_non_destructive_path
from core.text_engine import TextDetectionEngine, check_ocr_plausibility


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
        "scene_text_policy": "needs_review",  # "needs_review" (default) or "log_only"
    }

    @staticmethod
    def is_short_signage(text: str, bw: int = 0, bh: int = 0, img_w: int = 0, img_h: int = 0) -> bool:
        """
        True if OCR text in an environment/scene image looks like short environmental signage
        (1-3 words, <= 22 chars) rather than a title, caption, numbered section heading, or watermark phrase.
        """
        t = (text or "").strip()
        if not t or len(t) > 22:
            return False
        words = [w for w in re.split(r"\s+", t) if w]
        if len(words) > 3:
            return False
        # Reject numbered section headings / captions ("A. Bridges", "1. Crane")
        if re.match(r"^[A-Za-z0-9]{1,2}[\.\)]\s", t):
            return False
        tl = t.lower()
        non_signage_kw = (
            "sprite", "sequence", "sheet", "frame", "states", "effects",
            "gemini", "watermark", "generated", "assets", "collection",
            "overview", "bridges", "tunnels", "drainage", "structures",
        )
        if any(k in tl for k in non_signage_kw):
            return False
        return True

    def __init__(self):
        self.detector = TextDetectionEngine()

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to all cataloged assets for detection."""
        return True

    def _check_overlaps_machine_edge(self, cv_img: np.ndarray, bx: int, by: int, bw: int, bh: int) -> bool:
        """
        Determines whether an OCR-confirmed text box overlaps machine structural edges
        or sits cleanly on a flat/plain area (backdrop or uniform region).
        """
        h, w = cv_img.shape[:2]
        gray = cv2.cvtColor(cv_img[:, :, :3], cv2.COLOR_BGR2GRAY) if len(cv_img.shape) >= 3 else cv_img

        # Machine structural edges via bilateral filter + Canny
        smooth = cv2.bilateralFilter(gray, 7, 50, 50)
        structural_edges = cv2.Canny(smooth, 50, 150)

        # Expand box by 6px to test if machinery contours intersect or enter the region boundary
        pad = 6
        x1, y1 = max(0, bx - pad), max(0, by - pad)
        x2, y2 = min(w, bx + bw + pad), min(h, by + bh + pad)

        roi_edges = structural_edges[y1:y2, x1:x2]

        # Test 1: Perimeter crossing test (edges entering through perimeter of candidate bounding box)
        perimeter_mask = np.zeros((y2 - y1, x2 - x1), dtype=np.uint8)
        cv2.rectangle(perimeter_mask, (0, 0), (x2 - x1 - 1, y2 - y1 - 1), 255, 2)
        edge_crossings = np.count_nonzero((roi_edges > 0) & (perimeter_mask > 0))

        # Test 2: Surrounding margin background variance (flat/plain backdrop has std < 15.0)
        top_m = gray[max(0, by - 12):by, x1:x2]
        bot_m = gray[by + bh:min(h, by + bh + 12), x1:x2]
        left_m = gray[y1:y2, max(0, bx - 12):bx]
        right_m = gray[y1:y2, bx + bw:min(w, bx + bw + 12)]

        margin_samples = [m.flatten() for m in (top_m, bot_m, left_m, right_m) if m.size > 0]
        margin_std = float(np.std(np.concatenate(margin_samples))) if margin_samples else 0.0

        if edge_crossings > 14:
            return True
        if margin_std > 28.0 and edge_crossings > 6:
            return True

        return False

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

        # 1. Run detection
        t_ocr_start = time.perf_counter()
        detect_res = self.detector.detect_text(file_path, asset)
        ocr_elapsed = round(time.perf_counter() - t_ocr_start, 4)
        self._last_ocr_sec = ocr_elapsed
        self._last_inpaint_sec = 0.0
        if len(detect_res) == 4:
            regions, suppressed, model_name, model_ver = detect_res
        elif len(detect_res) == 3:
            regions, model_name, model_ver = detect_res
            suppressed = []
        else:
            regions, suppressed = detect_res[0], []

        # Check category protection (environment, background scenes, sprite sheets, ui)
        cat = str(asset.get("main_category") or asset.get("category") or "").lower()
        comp = str(asset.get("composition_type") or "").lower()
        is_protected = cat in ("environment", "background_scene", "sprite_sheet", "ui") or comp in ("background_scene", "sprite_sheet")

        # Separate OCR-confirmed candidates from glyph-only candidates
        ocr_confirmed = [r for r in regions if r.get("ocr_verified", False)]
        glyph_only = [r for r in regions if not r.get("ocr_verified", False)]

        stem = Path(filename).stem
        cv_img = cv2.imread(str(file_path), cv2.IMREAD_UNCHANGED)
        h, w = (cv_img.shape[:2]) if cv_img is not None else (0, 0)

        # Edge-aware OCR plausibility check (require conf >= 0.80 near machine edges; demote failing to glyph_only)
        if cv_img is not None and ocr_confirmed:
            verified_after_edge = []
            for r in ocr_confirmed:
                bx, by, bw, bh = int(r["box_x"]), int(r["box_y"]), int(r["box_w"]), int(r["box_h"])
                on_edge = self._check_overlaps_machine_edge(cv_img, bx, by, bw, bh)
                r["_on_edge"] = on_edge
                ok_edge, reason_edge = check_ocr_plausibility(
                    r.get("raw_ocr_text") or r.get("recognized_text", ""),
                    float(r.get("confidence", 0.0)),
                    bw,
                    bh,
                    near_machine_edge=on_edge,
                )
                if ok_edge:
                    verified_after_edge.append(r)
                else:
                    r["ocr_verified"] = False
                    r["is_glyph_only"] = True
                    r["plausibility_reason"] = reason_edge
                    glyph_only.append(r)
            ocr_confirmed = verified_after_edge

        # Log glyph-only candidates and save crops (does NOT block GAME_READY)
        glyph_crops = []
        if glyph_only and cv_img is not None:
            glyph_dir = Path("reports") / "validation" / "glyph_only"
            glyph_dir.mkdir(parents=True, exist_ok=True)
            for idx, gc in enumerate(glyph_only, start=1):
                bx, by = int(gc.get("box_x", 0)), int(gc.get("box_y", 0))
                bw, bh = int(gc.get("box_w", 0)), int(gc.get("box_h", 0))
                pad = 12
                cx1, cy1 = max(0, bx - pad), max(0, by - pad)
                cx2, cy2 = min(w, bx + bw + pad), min(h, by + bh + pad)
                if cx2 > cx1 and cy2 > cy1:
                    crop = cv_img[cy1:cy2, cx1:cx2]
                    cpath = glyph_dir / f"{stem}_glyph_{idx}.png"
                    cv2.imwrite(str(cpath), crop)
                    glyph_crops.append(str(cpath))

        # Dedicated UI Category Policy (Pass 13): OCR text inside UI elements is logged, non-blocking, and NOT inpainted
        if cat == "ui" and ocr_confirmed and cv_img is not None:
            has_real_alpha = (
                len(cv_img.shape) == 3
                and cv_img.shape[2] == 4
                and float(np.mean(cv_img[:, :, 3] < 127)) > 0.05
            )
            if has_real_alpha:
                ui_fg = (cv_img[:, :, 3] > 127).astype(np.uint8)
            else:
                bgr_ui = cv_img[:, :, :3] if len(cv_img.shape) == 3 else cv2.cvtColor(cv_img, cv2.COLOR_GRAY2BGR)
                b_samp = np.concatenate([
                    bgr_ui[:6, :].reshape(-1, 3),
                    bgr_ui[-6:, :].reshape(-1, 3),
                    bgr_ui[:, :6].reshape(-1, 3),
                    bgr_ui[:, -6:].reshape(-1, 3),
                ], axis=0)
                med_bg = np.median(b_samp, axis=0)
                ui_fg = (np.linalg.norm(bgr_ui.astype(np.float32) - med_bg.astype(np.float32), axis=2) > 24.0).astype(np.uint8)

            ui_inside = []
            ui_outside = []
            pad_ui = 14
            for r in ocr_confirmed:
                bx, by = int(r.get("box_x", 0)), int(r.get("box_y", 0))
                bw, bh = int(r.get("box_w", 0)), int(r.get("box_h", 0))
                x1, y1 = max(0, bx - pad_ui), max(0, by - pad_ui)
                x2, y2 = min(w, bx + bw + pad_ui), min(h, by + bh + pad_ui)
                ring = ui_fg[y1:y2, x1:x2].copy()
                ring[by - y1 : by + bh - y1, bx - x1 : bx + bw - x1] = 0
                ring_area = max(1, ring.size - bw * bh)
                s_fg = float(ring.sum()) / float(ring_area)
                if s_fg >= 0.60 or float(np.mean(ui_fg)) >= 0.90:
                    ui_inside.append(r)
                else:
                    ui_outside.append(r)

            ui_logged = [
                {
                    "text": r.get("raw_ocr_text") or r.get("recognized_text", ""),
                    "confidence": round(float(r.get("confidence", 0.0)), 3),
                    "box": [int(r.get("box_x", 0)), int(r.get("box_y", 0)), int(r.get("box_w", 0)), int(r.get("box_h", 0))],
                }
                for r in ui_inside
            ]
            if not ui_outside:
                return ProcessorResult(
                    processor_name=self.name,
                    output_path=None,
                    what_changed=f"UI policy: logged {len(ui_inside)} OCR text region(s) inside UI elements; non-blocking and preserved without inpainting",
                    confidence=94.0,
                    recommended_verdict="GAME_READY",
                    metadata={
                        "ocr_regions": len(ocr_confirmed),
                        "is_ui_category": True,
                        "ui_logged_text": ui_logged,
                        "text_regions_count": 0,
                        "glyph_only_count": len(glyph_only),
                        "glyph_crops": glyph_crops,
                    },
                )
            ocr_confirmed = ui_outside
            is_protected = False

        # Check if suppressed candidate has OCR reading
        ocr_suppressed = [sc for sc in suppressed if sc.get("ocr_verified", False)]

        # On sprite_sheet (e.g. #2 multi-section sequence sheet), allow removing pure-white header banners safely
        allow_sheet_flat_headers = False
        if comp == "sprite_sheet" and ocr_confirmed and cv_img is not None:
            gray_chk = cv2.cvtColor(cv_img[:, :, :3], cv2.COLOR_BGR2GRAY) if len(cv_img.shape) >= 3 else cv_img
            all_white_flat = True
            for r in ocr_confirmed:
                if r.get("_on_edge"):
                    all_white_flat = False
                    break
                bx, by, bw, bh = int(r["box_x"]), int(r["box_y"]), int(r["box_w"]), int(r["box_h"])
                top_m = gray_chk[max(0, by - 10):by, max(0, bx):min(w, bx + bw)]
                bot_m = gray_chk[by + bh:min(h, by + bh + 10), max(0, bx):min(w, bx + bw)]
                ms = [m.flatten() for m in (top_m, bot_m) if m.size > 0]
                if not ms or float(np.mean(np.concatenate(ms))) < 245.0 or float(np.std(np.concatenate(ms))) > 6.0:
                    all_white_flat = False
                    break
            allow_sheet_flat_headers = all_white_flat

        # If protected category: CHECK-ONLY on OCR-confirmed text (unless safe white header on sprite sheet)
        if is_protected and not allow_sheet_flat_headers:
            if ocr_confirmed:
                val_dir = Path("reports") / "validation" / "text_flags"
                val_dir.mkdir(parents=True, exist_ok=True)
                flag_crops = []
                if cv_img is not None:
                    for idx, r in enumerate(ocr_confirmed, start=1):
                        bx, by = int(r.get("box_x", 0)), int(r.get("box_y", 0))
                        bw, bh = int(r.get("box_w", 0)), int(r.get("box_h", 0))
                        pad = 15
                        cx1, cy1 = max(0, bx - pad), max(0, by - pad)
                        cx2, cy2 = min(w, bx + bw + pad), min(h, by + bh + pad)
                        if cx2 > cx1 and cy2 > cy1:
                            crop = cv_img[cy1:cy2, cx1:cx2]
                            cpath = val_dir / f"{stem}_protected_flag_{idx}.png"
                            cv2.imwrite(str(cpath), crop)
                            flag_crops.append(str(cpath))

                policy = str(cfg.get("scene_text_policy", "needs_review")).lower()
                is_scene_img = (cat in ("environment", "background_scene")) or (comp in ("background_scene",))
                all_signage = all(
                    self.is_short_signage(
                        r.get("raw_ocr_text") or r.get("recognized_text", ""),
                        int(r.get("box_w", 0)),
                        int(r.get("box_h", 0)),
                        w,
                        h,
                    )
                    for r in ocr_confirmed
                )
                if policy == "log_only" and is_scene_img and all_signage:
                    return ProcessorResult(
                        processor_name=self.name,
                        output_path=None,
                        what_changed=f"Log-only scene text policy: logged {len(ocr_confirmed)} short signage region(s) on {cat}/{comp}; non-blocking",
                        confidence=94.0,
                        recommended_verdict="GAME_READY",
                        metadata={
                            "ocr_regions": len(ocr_confirmed),
                            "is_protected": True,
                            "scene_text_policy": "log_only",
                            "logged_signage": [r.get("raw_ocr_text") or r.get("recognized_text", "") for r in ocr_confirmed],
                            "crops": flag_crops,
                        },
                    )

                return ProcessorResult(
                    processor_name=self.name,
                    output_path=None,
                    what_changed=f"Check-only: flagged {len(ocr_confirmed)} OCR-confirmed text region(s) on protected {cat}/{comp}; preserved without edits",
                    confidence=76.0,
                    warnings=[f"OCR-confirmed text detected on protected {cat}; flagged for review"],
                    recommended_verdict="NEEDS_REVIEW",
                    metadata={
                        "ocr_regions": len(ocr_confirmed),
                        "is_protected": True,
                        "scene_text_policy": policy,
                        "crops": flag_crops,
                    },
                )
            else:
                return ProcessorResult(
                    processor_name=self.name,
                    output_path=None,
                    what_changed=f"Detection complete: 0 confirmed text on protected {cat}/{comp} ({len(glyph_only)} glyph-only candidates non-blocking)",
                    confidence=96.0,
                    recommended_verdict="GAME_READY",
                    metadata={"glyph_only_count": len(glyph_only), "glyph_crops": glyph_crops},
                )

        # Unprotected category: If no OCR-confirmed text, clean asset (glyph candidates non-blocking)
        if not ocr_confirmed and not ocr_suppressed:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Detection complete: 0 confirmed text detected ({len(glyph_only)} glyph-only candidates logged; non-blocking)",
                confidence=95.0,
                recommended_verdict="GAME_READY",
                metadata={"glyph_only_count": len(glyph_only), "glyph_crops": glyph_crops},
            )

        if cv_img is None:
            return ProcessorResult(
                processor_name=self.name,
                what_changed="Failed to decode image for text processing",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        # Classify OCR-confirmed candidates into machine-edge vs flat/plain areas
        edge_overlapping = []
        flat_inpaintable = []

        for r in ocr_confirmed:
            bx, by = int(r["box_x"]), int(r["box_y"])
            bw, bh = int(r["box_w"]), int(r["box_h"])
            if self._check_overlaps_machine_edge(cv_img, bx, by, bw, bh):
                edge_overlapping.append(r)
            else:
                flat_inpaintable.append(r)

        # Rule: OCR-confirmed text overlapping a machine edge -> NEEDS_REVIEW (crop attached)
        if edge_overlapping:
            val_dir = Path("reports") / "validation" / "text_edge_review"
            val_dir.mkdir(parents=True, exist_ok=True)
            edge_crops = []
            for idx, er in enumerate(edge_overlapping, start=1):
                bx, by, bw, bh = int(er["box_x"]), int(er["box_y"]), int(er["box_w"]), int(er["box_h"])
                pad = 20
                cx1, cy1 = max(0, bx - pad), max(0, by - pad)
                cx2, cy2 = min(w, bx + bw + pad), min(h, by + bh + pad)
                if cx2 > cx1 and cy2 > cy1:
                    crop = cv_img[cy1:cy2, cx1:cx2]
                    cpath = val_dir / f"{stem}_edge_overlap_{idx}.png"
                    cv2.imwrite(str(cpath), crop)
                    edge_crops.append(str(cpath))

            # Active risk flag: confidence capped strictly <= 80.0%
            conf_val = round(max(55.0, min(80.0, 78.0 - len(edge_overlapping) * 4.0)), 1)
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"OCR-confirmed text overlapping machine edge ({len(edge_overlapping)} region(s)); inpaint aborted to protect machinery, routed to review",
                confidence=conf_val,
                warnings=[f"OCR-confirmed text '{edge_overlapping[0].get('recognized_text')}' overlaps machine structural edge; preserved for review"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"edge_overlapping_regions": len(edge_overlapping), "crops": edge_crops, "active_risk_flag": "text_machine_edge_overlap"},
            )

        # Rule: OCR-confirmed text on a flat or plain area -> inpaint (with safety guard)
        total_pixels = h * w
        mask = np.zeros((h, w), dtype=np.uint8)
        text_pixel_count = 0
        exceeds_region_cap = False

        for r in flat_inpaintable:
            bx, by = int(r["box_x"]), int(r["box_y"])
            bw, bh = int(r["box_w"]), int(r["box_h"])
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
                what_changed=f"OCR text exceeds area safety cap ({total_area_ratio*100:.1f}% total); preserved without inpainting",
                confidence=72.0,
                warnings=["Text area exceeds 5% cap or single region cap; preserved for review"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"detected_regions": len(flat_inpaintable), "area_ratio": total_area_ratio, "active_risk_flag": "text_area_cap_exceeded"},
            )

        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (cfg["mask_dilation"] * 2 + 1, cfg["mask_dilation"] * 2 + 1))
        dilated_mask = cv2.dilate(mask, kernel)

        has_alpha = len(cv_img.shape) == 3 and cv_img.shape[2] == 4
        bgr = cv_img[:, :, :3] if has_alpha else cv_img

        t_inp_start = time.perf_counter()
        inpainted_bgr = cv2.inpaint(bgr, dilated_mask, cfg["inpaint_radius"], cv2.INPAINT_TELEA)
        inpaint_elapsed = round(time.perf_counter() - t_inp_start, 4)
        self._last_inpaint_sec = inpaint_elapsed

        # Inpaint Safety Guard: Outside-mask pixel difference check
        diff_outside = np.abs(inpainted_bgr.astype(np.int16) - bgr.astype(np.int16))
        max_diff_outside = np.max(diff_outside[dilated_mask == 0]) if np.any(dilated_mask == 0) else 0

        if max_diff_outside > 1:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed="Inpaint safety guard failed: pixels outside mask were altered; reverted to original copy",
                confidence=65.0,
                warnings=["Pixels outside inpaint mask were modified; reverted for safety"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"active_risk_flag": "inpaint_outside_diff_exceeded"},
            )

        # Save before/after inspection crops
        val_dir = Path("reports") / "validation"
        val_dir.mkdir(parents=True, exist_ok=True)
        for idx, r in enumerate(flat_inpaintable, start=1):
            bx, by = int(r["box_x"]), int(r["box_y"])
            bw, bh = int(r["box_w"]), int(r["box_h"])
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

        # Dynamic confidence based on OCR match score and cleanly removed text
        avg_ocr_conf = float(np.mean([r.get("confidence", 0.90) for r in flat_inpaintable]))
        conf_val = round(min(97.0, max(88.0, 92.0 + avg_ocr_conf * 4.0)), 1)

        return ProcessorResult(
            processor_name=self.name,
            output_path=str(out_path),
            what_changed=f"Inpainted {len(flat_inpaintable)} flat-area text region(s) via OpenCV Telea ({total_area_ratio*100:.2f}% area)",
            confidence=conf_val,
            warnings=["Inpainted text copy saved for review"],
            recommended_verdict="GAME_READY",
            metadata={
                "text_regions_count": len(flat_inpaintable),
                "inpaint_path": str(out_path),
                "regions": flat_inpaintable,
                "ocr_sec": self._last_ocr_sec,
                "text_inpaint_sec": self._last_inpaint_sec,
            },
        )
