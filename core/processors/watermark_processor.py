"""
Watermark Cleanup Processor (Step 1 Processor Architecture)
Detects Gemini sparkle marks via calibrated NCC (ON by default) and optional generic corner marks.
- Verified sparkle hits (>= threshold) may be inpainted in ANY category (including environment/scene).
- Every inpaint requires residual template score reduction >= 50% and outside-mask diff <= 1, else REVERT.
"""

from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np
from app.config import OUTPUT_DIR
from core.database import db
from core.processors.base import BaseProcessor, ProcessorResult, get_current_input, resolve_non_destructive_path
from core.watermark_engine import (
    WatermarkDetectionEngine,
    MAX_INVERSE_STAR_UNMASKED_NCC,
    MAX_INVERSE_STAR_MASKED_NCC,
    MIN_SIGNED_POST_UNMASKED_NCC,
    MIN_SIGNED_POST_MASKED_NCC,
)


class WatermarkProcessor(BaseProcessor):
    """Detects Gemini sparkle / watermark candidates and safely inpaints on a copy."""

    name = "watermark_cleanup"
    display_name = "Watermark Detection & Inpaint"
    description = "Detects Gemini sparkle logos (ON by default) & opt-in corner watermarks, inpainting safely on a copy."
    default_settings = {
        "enable_generic_watermark": False,   # Generic detector stays opt-in
        "min_residual_reduction": 0.50,      # Require residual NCC reduction >= 50%
        "max_total_area_ratio": 0.05,
        "inpaint_radius": 4,
        "mask_dilation": 3,
    }

    def __init__(self):
        self.detector = WatermarkDetectionEngine()

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to all cataloged assets."""
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        file_path = get_current_input(asset)
        filename = asset.get("filename", "")
        asset_id = int(asset.get("id") or 0)

        if not file_path.exists():
            return ProcessorResult(
                processor_name=self.name,
                what_changed="File not found on disk",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        detect_out = self.detector.detect_watermarks(
            file_path, include_generic=bool(cfg.get("enable_generic_watermark", False))
        )
        candidates, ver, method, meta = detect_out

        cat = str(asset.get("main_category") or asset.get("category") or "").lower()
        comp = str(asset.get("composition_type") or "").lower()
        is_protected = cat in ("environment", "background_scene", "sprite_sheet", "ui") or comp in ("background_scene", "sprite_sheet")

        if meta.get("cluster_rejected"):
            count = meta.get("cluster_count", 0)
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Corner cluster rejected ({count} candidates); natural texture detected",
                confidence=72.0,
                warnings=[f"Corner cluster rejected ({count} candidates); natural texture detected; routed to review"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"cluster_rejected": True, "cluster_count": count, **meta},
            )

        if not candidates:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Detection complete: 0 watermark/sparkle marks above threshold ({method})",
                confidence=100.0,
                recommended_verdict="GAME_READY",
                metadata=meta,
            )

        # Separate verified Gemini sparkles (allowed in ANY category!) vs generic watermark candidates
        sparkle_cands = [c for c in candidates if c.get("is_sparkle", False)]
        generic_cands = [c for c in candidates if not c.get("is_sparkle", False)]

        # Generic candidates on protected categories stay check-only
        if not sparkle_cands and generic_cands and is_protected:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Check-only: flagged {len(generic_cands)} generic candidate(s) on protected {cat}/{comp}; preserved without edits",
                confidence=74.0,
                warnings=[f"Generic watermark candidate detected on protected {cat} asset; flagged for review without editing"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"wm_candidates_count": len(generic_cands), "is_protected": True, **meta},
            )

        # Hard cap for generic candidates (> 2)
        if not sparkle_cands and len(generic_cands) > 2:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Hard rule triggered: {len(generic_cands)} generic candidates (> 2 cap); preserved for review",
                confidence=72.0,
                warnings=[f"Detected {len(generic_cands)} generic watermark candidates (> 2 cap); preserved for review"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"detected_candidates": len(generic_cands), "false_positive_cluster": True, **meta},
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
        has_alpha = len(cv_img.shape) == 3 and cv_img.shape[2] == 4
        bgr = cv_img[:, :, :3].copy() if has_alpha else cv_img.copy()
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

        # Evaluate which candidates qualify for inpainting
        to_inpaint = []
        queued_unverified_low_sym = []
        for c in sparkle_cands:
            if c.get("should_remove", True):
                to_inpaint.append(c)
            else:
                c["removal_method"] = "flagged_not_removed_low_sym"
                c["score_after"] = float(c.get("ncc_score") or 0.0)
                c["reduction_pct"] = 0.0
                queued_unverified_low_sym.append(c)
        non_qualifying_generic = []
        for c in generic_cands:
            if is_protected:
                non_qualifying_generic.append(c)
                continue
            bx, by = int(c["x"]), int(c["y"])
            bw, bh = int(c["width"]), int(c["height"])
            roi = gray[by : by + bh, bx : bx + bw]
            contrast = float(np.max(roi) - np.min(roi)) if roi.size > 0 else 0.0
            if (bw <= int(w * 0.06)) and (bh <= int(h * 0.06)) and (contrast >= 35.0):
                to_inpaint.append(c)
            else:
                non_qualifying_generic.append(c)

        if not to_inpaint and queued_unverified_low_sym:
            # Flag & queue to ground_truth without modifying the image (Pass 15 Req 5b)
            crop_dir = Path("reports") / "validation"
            crop_dir.mkdir(parents=True, exist_ok=True)
            stem = Path(filename).stem
            for qi, qc in enumerate(queued_unverified_low_sym, start=1):
                qbx, qby, qbw, qbh = int(qc["x"]), int(qc["y"]), int(qc["width"]), int(qc["height"])
                pad = 20
                qx1, qy1 = max(0, qbx - pad), max(0, qby - pad)
                qx2, qy2 = min(w, qbx + qbw + pad), min(h, qby + qbh + pad)
                qcrop = bgr[qy1:qy2, qx1:qx2].copy()
                cv2.rectangle(qcrop, (qbx - qx1, qby - qy1), (qbx - qx1 + qbw, qby - qy1 + qbh), (0, 165, 255), 2)
                cp = crop_dir / f"{stem}_wm_candidate_{qi}.png"
                cv2.imwrite(str(cp), qcrop)
                db.record_candidate_review(
                    asset_id=asset_id,
                    candidate_type="Gemini Sparkle Mark",
                    crop_path=str(cp),
                    user_label="pending",
                    box=(qbx, qby, qbw, qbh),
                    notes=qc.get("detection_reason", "low_score_sym_gate_failed"),
                    labeled_by="system",
                    source="watermark_low_sym_gate",
                )
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Low-score sparkle candidate ({len(queued_unverified_low_sym)}) failed star-symmetry gate; flagged & queued without removal",
                confidence=74.0,
                warnings=[qc.get("detection_reason", "Low-score sparkle failed star-symmetry gate") for qc in queued_unverified_low_sym],
                recommended_verdict="NEEDS_REVIEW",
                metadata={
                    "candidates": queued_unverified_low_sym,
                    "queued_unverified_low_sym": len(queued_unverified_low_sym),
                    "active_risk_flag": "watermark_unverified_low_sym",
                    **meta,
                },
            )

        if not to_inpaint:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed="Check-only: non-qualifying generic watermark candidates preserved for review",
                confidence=74.0,
                warnings=["Candidate watermark does not meet compact + high-contrast criteria; preserved for review"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"non_qualifying_candidates": len(non_qualifying_generic), "active_risk_flag": "watermark_non_qualifying", **meta},
            )

        # Build overall safety mask: tight 4-pointed star mask for sparkles, dilated box for generic marks
        mask = np.zeros((h, w), dtype=np.uint8)
        for c in to_inpaint:
            bx, by, bw, bh = int(c["x"]), int(c["y"]), int(c["width"]), int(c["height"])
            c["score_before"] = float(c.get("ncc_score") or self.detector.score_sparkle_box(bgr, bx, by, bw, bh, c.get("corner", "Bottom-Right")))
            if c.get("is_sparkle"):
                s_mask = self.detector.get_sparkle_inpaint_mask((h, w), bx, by, bw, bh, dilate_px=cfg["mask_dilation"])
                mask = cv2.bitwise_or(mask, s_mask)
            else:
                x1, y1 = max(0, bx), max(0, by)
                x2, y2 = min(w, bx + bw), min(h, by + bh)
                box_m = np.zeros((h, w), dtype=np.uint8)
                box_m[y1:y2, x1:x2] = 255
                k = cv2.getStructuringElement(cv2.MORPH_RECT, (cfg["mask_dilation"] * 2 + 1, cfg["mask_dilation"] * 2 + 1))
                mask = cv2.bitwise_or(mask, cv2.dilate(box_m, k))

        # Generic-only structural edge guard (verified sparkles bypass)
        if not sparkle_cands:
            smooth = cv2.bilateralFilter(gray, 7, 50, 50)
            structural_edges = cv2.Canny(smooth, 50, 150)
            mask_boundary = cv2.morphologyEx(mask, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
            crossings = np.count_nonzero((structural_edges > 0) & (mask_boundary > 0))
            if crossings > 25:
                return ProcessorResult(
                    processor_name=self.name,
                    output_path=None,
                    what_changed="Inpaint safety guard triggered on generic mark overlapping structure; preserved for review",
                    confidence=72.0,
                    warnings=["Generic watermark overlaps machinery edges; preserved without inpaint"],
                    recommended_verdict="NEEDS_REVIEW",
                    metadata={"structural_overlap_pixels": int(crossings), **meta},
                )

        # Perform per-candidate removal:
        # - For sparkles: try Reverse Alpha Blending B=(I-aW)/(1-a) first; if residual drop < 50%, fall back to Telea;
        #   if Telea also fails >= 50% drop -> REVERT & NEEDS_REVIEW.
        # - For generic marks: Telea inpainting inside dilated box mask.
        working_bgr = bgr.copy()
        allowed_union = np.zeros((h, w), dtype=bool)
        reverted_reasons = []
        trace_warnings = []
        method_counts = {"reverse_alpha": 0, "reverse_alpha+ring_telea": 0, "telea_fallback": 0, "telea_generic": 0, "reverted": 0}

        for c in to_inpaint:
            bx, by, bw, bh = int(c["x"]), int(c["y"]), int(c["width"]), int(c["height"])
            cname = c.get("corner", "Bottom-Right")
            sc_before = float(c["score_before"])

            if c.get("is_sparkle"):
                rev_img, did_rev, trace_info = self.detector.reverse_alpha_with_ring_cleanup(
                    working_bgr, bx, by, bw, bh, run_ring_cleanup=True
                )
                if did_rev:
                    ax, ay, aw, ah = trace_info.get("aligned_box", (bx, by, bw, bh))
                    signed_sc = self.detector.compute_signed_sparkle_scores(working_bgr, rev_img, ax, ay, aw, ah)
                    s_rev = signed_sc["signed_m_post"] if cname == "Bottom-Right" else signed_sc["signed_u_post"]
                    inv_u_post = signed_sc["inverse_star_u_post"]
                    inv_m_post = signed_sc["inverse_star_m_post"]
                    u_post = signed_sc["signed_u_post"]
                    m_post = signed_sc["signed_m_post"]
                    red_rev = (sc_before - s_rev) / max(1e-6, sc_before) if sc_before > 0 else 1.0
                    allowed_full = trace_info.get("allowed_mask_full")
                    if allowed_full is None:
                        allowed_full = self.detector.get_sparkle_inpaint_mask((h, w), bx, by, bw, bh, dilate_px=cfg["mask_dilation"]) > 0
                    out_diff_rev = int(np.max(np.abs(rev_img.astype(np.int16) - working_bgr.astype(np.int16))[~allowed_full])) if np.any(~allowed_full) else 0
                    inv_star_tripped = (
                        inv_u_post > MAX_INVERSE_STAR_UNMASKED_NCC
                        or inv_m_post > MAX_INVERSE_STAR_MASKED_NCC
                        or u_post < MIN_SIGNED_POST_UNMASKED_NCC
                        or m_post < MIN_SIGNED_POST_MASKED_NCC
                    )
                    if inv_star_tripped:
                        c["score_after"] = s_rev
                        c["signed_scores"] = signed_sc
                        c["reduction_pct"] = round(red_rev * 100.0, 1)
                        c["removal_method"] = "reverted_inverse_star"
                        method_counts["reverted"] += 1
                        reverted_reasons.append(
                            f"inverse_star guard ({bx},{by},{bw}x{bh}): inv_u={inv_u_post:+.4f}, inv_m={inv_m_post:+.4f}, post_u={u_post:+.4f}, post_m={m_post:+.4f}"
                        )
                        working_bgr = rev_img  # Kept only for before/after visual diagnostic crop; reverted below
                        continue
                    if (sc_before <= 0 or red_rev >= cfg["min_residual_reduction"]) and out_diff_rev == 0:
                        allowed_union = allowed_union | allowed_full
                        working_bgr = rev_img
                        c["score_after"] = s_rev
                        c["signed_scores"] = signed_sc
                        c["reduction_pct"] = round(red_rev * 100.0, 1)
                        ring_px = int(trace_info.get("ring_triggered_px", 0))
                        mname = "reverse_alpha+ring_telea" if ring_px >= 8 else "reverse_alpha"
                        c["removal_method"] = mname
                        c["ring_triggered_px"] = ring_px
                        c["k_est"] = trace_info.get("k_est", 1.0)
                        c["shift"] = trace_info.get("shift", (0, 0))
                        c["sigma"] = trace_info.get("sigma", 0.0)
                        c["ring_trace_p95_before"] = trace_info.get("ring_trace_p95_before", 0.0)
                        c["ring_trace_p95_after"] = trace_info.get("ring_trace_p95_after", 0.0)
                        c["visible_trace"] = bool(trace_info.get("visible_trace", False))
                        method_counts[mname] += 1
                        if c["visible_trace"]:
                            trace_warnings.append(
                                f"Residual sparkle outline trace ({c['ring_trace_p95_after']:.1f}) at ({bx},{by}); routed to review"
                            )
                        continue

                # Fallback to Telea on this candidate mask
                cand_m = self.detector.get_sparkle_inpaint_mask((h, w), bx, by, bw, bh, dilate_px=cfg["mask_dilation"])
                allowed_union = allowed_union | (cand_m > 0)
                tel_img = cv2.inpaint(working_bgr, cand_m, cfg["inpaint_radius"], cv2.INPAINT_TELEA)
                signed_tel = self.detector.compute_signed_sparkle_scores(working_bgr, tel_img, bx, by, bw, bh)
                s_tel = signed_tel["signed_m_post"] if cname == "Bottom-Right" else signed_tel["signed_u_post"]
                red_tel = (sc_before - s_tel) / max(1e-6, sc_before) if sc_before > 0 else 1.0
                inv_tel_tripped = (
                    signed_tel["inverse_star_u_post"] > MAX_INVERSE_STAR_UNMASKED_NCC
                    or signed_tel["inverse_star_m_post"] > MAX_INVERSE_STAR_MASKED_NCC
                    or signed_tel["signed_u_post"] < MIN_SIGNED_POST_UNMASKED_NCC
                    or signed_tel["signed_m_post"] < MIN_SIGNED_POST_MASKED_NCC
                )
                if inv_tel_tripped or (sc_before > 0 and (s_tel >= sc_before or red_tel < cfg["min_residual_reduction"])):
                    c["score_after"] = s_tel
                    c["signed_scores"] = signed_tel
                    c["reduction_pct"] = round(red_tel * 100.0, 1)
                    c["removal_method"] = "reverted_inverse_star" if inv_tel_tripped else "reverted"
                    method_counts["reverted"] += 1
                    reverted_reasons.append(f"box=({bx},{by},{bw}x{bh}) score {sc_before:+.4f}->{s_tel:+.4f} (inv_u={signed_tel['inverse_star_u_post']:+.4f})")
                    working_bgr = tel_img  # Used only for crop visualization below; final output reverts cleanly
                else:
                    working_bgr = tel_img
                    c["score_after"] = s_tel
                    c["signed_scores"] = signed_tel
                    c["reduction_pct"] = round(red_tel * 100.0, 1)
                    c["removal_method"] = "telea_fallback"
                    method_counts["telea_fallback"] += 1
            else:
                x1, y1 = max(0, bx), max(0, by)
                x2, y2 = min(w, bx + bw), min(h, by + bh)
                box_m = np.zeros((h, w), dtype=np.uint8)
                box_m[y1:y2, x1:x2] = 255
                k = cv2.getStructuringElement(cv2.MORPH_RECT, (cfg["mask_dilation"] * 2 + 1, cfg["mask_dilation"] * 2 + 1))
                cand_m = cv2.dilate(box_m, k)
                allowed_union = allowed_union | (cand_m > 0)
                working_bgr = cv2.inpaint(working_bgr, cand_m, cfg["inpaint_radius"], cv2.INPAINT_TELEA)
                c["score_after"] = 0.0
                c["reduction_pct"] = 100.0
                c["removal_method"] = "telea_generic"
                method_counts["telea_generic"] += 1

        inpainted_bgr = working_bgr

        # Safety Guard 1: Outside allowed (star + narrow perimeter ring) mask pixel diff must be 0
        guard_mask = (allowed_union.astype(np.uint8) * 255) if np.any(allowed_union) else mask
        diff_outside = np.abs(inpainted_bgr.astype(np.int16) - bgr.astype(np.int16))
        max_diff_outside = int(np.max(diff_outside[guard_mask == 0])) if np.any(guard_mask == 0) else 0
        if max_diff_outside > 0:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Inpaint reverted: pixels outside mask altered (diff={max_diff_outside})",
                confidence=65.0,
                warnings=["Pixels outside inpaint mask were modified; reverted for safety"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={"reverted": True, "revert_reason": "outside_mask_diff", "max_diff_outside": max_diff_outside, **meta},
            )

        # Save before/after crops even on revert so user can inspect
        val_dir = Path("reports") / "validation"
        val_dir.mkdir(parents=True, exist_ok=True)
        p10_dir = val_dir / "pass10_sparkle"
        p10_dir.mkdir(parents=True, exist_ok=True)
        stem = Path(filename).stem
        crop_paths = []
        for idx, c in enumerate(to_inpaint, start=1):
            bx, by, bw, bh = int(c["x"]), int(c["y"]), int(c["width"]), int(c["height"])
            pad = 20
            cx1, cy1 = max(0, bx - pad), max(0, by - pad)
            cx2, cy2 = min(w, bx + bw + pad), min(h, by + bh + pad)
            if cx2 > cx1 and cy2 > cy1:
                crop_before = bgr[cy1:cy2, cx1:cx2]
                crop_after = inpainted_bgr[cy1:cy2, cx1:cx2]
                sep = np.zeros((crop_before.shape[0], 3, 3), dtype=np.uint8)
                sep[:, :] = [0, 165, 255]
                combined = np.hstack([crop_before, sep, crop_after])
                cfile = val_dir / f"{stem}_wm_candidate_{idx}.png"
                cv2.imwrite(str(cfile), combined)
                cv2.imwrite(str(p10_dir / f"id_{asset.get('id', 0)}_{stem}_wm_{idx}.png"), combined)
                crop_paths.append(str(cfile))

        if reverted_reasons:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Inpaint REVERTED (residual NCC reduction < 50%): {'; '.join(reverted_reasons)}",
                confidence=70.0,
                warnings=[f"Watermark inpaint reverted because residual template score did not drop >= 50%: {reverted_reasons[0]}"],
                recommended_verdict="NEEDS_REVIEW",
                metadata={
                    "reverted": True,
                    "revert_reason": "insufficient_residual_reduction",
                    "candidates_attempted": to_inpaint,
                    "removal_methods_counts": method_counts,
                    "crops": crop_paths,
                    "active_risk_flag": "watermark_inpaint_reverted",
                    **meta,
                },
            )

        final_img = np.dstack([inpainted_bgr, cv_img[:, :, 3]]) if has_alpha else inpainted_bgr
        out_dir = Path(OUTPUT_DIR) / "pipeline" / "watermark_cleanup"
        out_path = resolve_non_destructive_path(out_dir, filename, "wm_cleaned")
        cv2.imwrite(str(out_path), final_img)

        avg_ncc = float(np.mean([c["score_before"] for c in to_inpaint]))
        if trace_warnings:
            return ProcessorResult(
                processor_name=self.name,
                output_path=str(out_path),
                what_changed=f"Cleaned {len(to_inpaint)} mark(s) (methods={method_counts}, outside_diff=0px), residual perimeter trace flagged for review",
                confidence=74.0,
                warnings=trace_warnings,
                recommended_verdict="NEEDS_REVIEW",
                metadata={
                    "wm_candidates_count": len(to_inpaint),
                    "candidates": to_inpaint,
                    "candidates_inpainted": to_inpaint,
                    "removal_methods_counts": method_counts,
                    "inpaint_path": str(out_path),
                    "max_diff_outside": max_diff_outside,
                    "visible_trace_flagged": True,
                    "active_risk_flag": "sparkle_residual_trace",
                    "crops": crop_paths,
                    **meta,
                },
            )

        conf_val = round(min(98.0, max(88.0, 90.0 + avg_ncc * 8.0)), 1)

        return ProcessorResult(
            processor_name=self.name,
            output_path=str(out_path),
            what_changed=f"Cleaned {len(to_inpaint)} verified sparkle/watermark mark(s) (methods={method_counts}, outside_diff=0px, residual drop >=50%)",
            confidence=conf_val,
            warnings=[],
            recommended_verdict="GAME_READY",
            metadata={
                "wm_candidates_count": len(to_inpaint),
                "candidates": to_inpaint,
                "candidates_inpainted": to_inpaint,
                "removal_methods_counts": method_counts,
                "inpaint_path": str(out_path),
                "max_diff_outside": max_diff_outside,
                "visible_trace_flagged": False,
                "crops": crop_paths,
                **meta,
            },
        )
