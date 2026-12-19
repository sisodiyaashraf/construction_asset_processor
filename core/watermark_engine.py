"""
Watermark Detection & Review Engine (Stage 7 / Pipeline Engine)
Construction Asset Processor

Detects Gemini sparkle attribution logos via calibrated canonical template matching (ON by default),
plus opt-in generic corner watermark candidate detection.
Thresholds are calibrated against measured 200-corner random background distributions.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

logger = logging.getLogger("AssetProcessor.WatermarkEngine")

ENGINE_VERSION = "3.6.0"

WATERMARK_CATEGORIES = [
    "Possible Text Watermark",
    "Possible Logo Watermark",
    "Possible Platform Attribution",
    "Possible Copyright Mark",
    "Possible Repeated Overlay",
    "Uncertain Mark",
    "No Watermark Candidate Detected",
]

WATERMARK_CATEGORY_COLORS = {
    "Possible Text Watermark": "#F59E0B",
    "Possible Logo Watermark": "#EC4899",
    "Possible Platform Attribution": "#EF4444",
    "Possible Copyright Mark": "#8B5CF6",
    "Possible Repeated Overlay": "#3B82F6",
    "Uncertain Mark": "#9CA3AF",
    "No Watermark Candidate Detected": "#10B981",
}

WATERMARK_REVIEW_STATUSES = ["pending", "confirmed", "rejected", "uncertain"]
WATERMARK_REPLACEMENT_STATUSES = ["none", "pending", "completed"]

# Calibrated from Pass 9-13 measured distributions (excluding ALL Seed 11 & Seed 23 fresh-set images):
# - Full corner ROI scan (Pass 9, N=200 non-BR corners):
#   Unmasked max=0.4212 -> TL/TR/BL >= 0.55
#   Masked max=0.5700   -> general BR >= 0.58
# - Canonical BR position prior (Pass 13 corrected DEV55 controls: 16 clean BR max=0.0000, N=165 non-BR max=0.1746):
#   Gap between highest negative (0.1746) and lowest faint true positive (#3: 0.3089) is [0.1746, 0.3089] (width 0.1343).
#   Canonical threshold 0.25 sits +0.0754 above max non-BR control (0.1746) and +0.2500 above max clean BR (0.0000).
#   v3.4.0 adds canonical subtle uniform backdrop gate, bright studio floor gate (#12), and min_nonwhite_frac=0.08 (#2).
SPARKLE_NCC_THRESHOLD_CANONICAL = 0.25
SPARKLE_NCC_THRESHOLD_BOTTOM = 0.58  # General BR masked threshold (> max masked structured neg 0.5700)
SPARKLE_NCC_THRESHOLD_TOP = 0.55     # TL/TR/BL unmasked threshold (> max unmasked structured neg 0.4212)
SPARKLE_NCC_THRESHOLD_NON_BR = 0.55

# Star-shape 4-point symmetry & star-vs-notch gate for faint hits < 0.35 (Pass 15: rejects welding sparks #96 at 0.2718, keeps faint #3 at 0.3089)
LOW_SCORE_GATE_CEILING = 0.35
LOW_SCORE_MIN_COS4 = 0.12
LOW_SCORE_MIN_SYM4_FRAC = 0.08
LOW_SCORE_MIN_HP_C90 = 0.22
LOW_SCORE_MIN_HP_SN = 35.0
LOW_SCORE_MIN_DL_ALL = 45.0

CANONICAL_TEMPLATE_PATH = Path(__file__).resolve().parent / "assets" / "gemini_sparkle_template.png"
CANONICAL_ALPHA_PATH = Path(__file__).resolve().parent / "assets" / "gemini_sparkle_alpha.npy"
ALPHA_SAFE_LIMIT = 0.85
# Measured inverse-star & negative post limits from Pass 14 20-clean-corner damage test vs 41 DEV55 sparkles:
# Real DEV55 removals: max inv_u_post = +0.3182, max inv_m_post = +0.2424.
# Clean non-white corner damage: Clean #46 inv_u = +0.3868; clean uniform #32/#120/#133/#136 inv_u = +0.94..+0.99.
MAX_INVERSE_STAR_UNMASKED_NCC = 0.35
MAX_INVERSE_STAR_MASKED_NCC = 0.30
MIN_SIGNED_POST_UNMASKED_NCC = -0.35
MIN_SIGNED_POST_MASKED_NCC = -0.30


def load_sparkle_alpha_map() -> Optional[np.ndarray]:
    """Load empirically estimated 108x108 white-overlay alpha map a(x,y) in [0, 1]."""
    if CANONICAL_ALPHA_PATH.exists():
        try:
            arr = np.load(str(CANONICAL_ALPHA_PATH)).astype(np.float32)
            if arr.shape == (108, 108):
                return np.clip(arr, 0.0, 0.95)
        except Exception:
            pass
    return None


def _build_parametric_astroid_template(size: int = 108, p: float = 0.45) -> np.ndarray:
    """Fallback 4-pointed concave astroid star template if asset PNG is missing."""
    pad = 6
    inner = size - 2 * pad
    tpl = np.zeros((size, size), dtype=np.float32)
    mid = (inner - 1) / 2.0
    r = inner * 0.48
    for y in range(inner):
        for x in range(inner):
            dx = abs(x - mid) / max(1.0, r)
            dy = abs(y - mid) / max(1.0, r)
            if (dx**p + dy**p) <= 1.0:
                tpl[pad + y, pad + x] = 1.0
    return cv2.GaussianBlur(tpl, (3, 3), 0.5)


def load_sparkle_template() -> np.ndarray:
    """Load canonical 108x108 Gemini sparkle template (extracted from confirmed hit)."""
    if CANONICAL_TEMPLATE_PATH.exists():
        im = cv2.imread(str(CANONICAL_TEMPLATE_PATH), cv2.IMREAD_GRAYSCALE)
        if im is not None and im.size > 0:
            return im.astype(np.float32) / 255.0
    return _build_parametric_astroid_template(108)


def compute_masked_ncc_map(
    roi_gray: np.ndarray, tpl: np.ndarray, min_nonwhite_frac: float = 0.25
) -> np.ndarray:
    """
    Compute white-clip-aware Normalized Cross-Correlation over non-white (< 248) pixels.
    Falls back to standard TM_CCOEFF_NORMED when >= 95% of pixels are non-white,
    and masks out positions with < 25% non-white pixels or negligible local contrast.
    """
    valid = (roi_gray < 248.0).astype(np.float32)
    t_ones = np.ones_like(tpl, dtype=np.float32)
    n_pix = float(tpl.size)
    n_valid = cv2.matchTemplate(valid, t_ones, cv2.TM_CCORR)
    std_ncc = cv2.matchTemplate(roi_gray, tpl, cv2.TM_CCOEFF_NORMED)

    img_v = roi_gray * valid
    sum_i = cv2.matchTemplate(img_v, t_ones, cv2.TM_CCORR)
    sum_ii = cv2.matchTemplate(img_v * img_v, t_ones, cv2.TM_CCORR)
    sum_t = cv2.matchTemplate(valid, tpl, cv2.TM_CCORR)
    sum_tt = cv2.matchTemplate(valid, tpl * tpl, cv2.TM_CCORR)
    sum_it = cv2.matchTemplate(img_v, tpl, cv2.TM_CCORR)

    nv = np.maximum(1.0, n_valid)
    num = sum_it - (sum_i * sum_t) / nv
    var_i = np.maximum(0.0, sum_ii - (sum_i * sum_i) / nv)
    var_t = np.maximum(0.0, sum_tt - (sum_t * sum_t) / nv)
    denom = np.sqrt(var_i * var_t)

    masked_ncc = np.where(denom > 1e-3, num / np.maximum(1e-3, denom), 0.0)
    std_i = np.sqrt(var_i / nv)
    use_std = n_valid >= 0.95 * n_pix
    out = np.where(use_std, std_ncc, masked_ncc)
    out[(n_valid < min_nonwhite_frac * n_pix) | (std_i < 4.0)] = 0.0
    return out.astype(np.float32)


def _merge_overlapping_candidates(cands: List[Dict[str, Any]], dist_thresh: float = 50.0, iou_thresh: float = 0.25) -> List[Dict[str, Any]]:
    """Non-Maximum Suppression: merge overlapping corner hits so one logo = one region."""
    if len(cands) <= 1:
        return cands
    ordered = sorted(cands, key=lambda c: float(c.get("candidate_score", 0.0)), reverse=True)
    kept: List[Dict[str, Any]] = []
    for c in ordered:
        cx = c["x"] + c["width"] / 2.0
        cy = c["y"] + c["height"] / 2.0
        x1, y1, x2, y2 = c["x"], c["y"], c["x"] + c["width"], c["y"] + c["height"]
        area_c = max(1, c["width"] * c["height"])
        overlaps = False
        for k in kept:
            kx = k["x"] + k["width"] / 2.0
            ky = k["y"] + k["height"] / 2.0
            if np.hypot(cx - kx, cy - ky) < dist_thresh:
                overlaps = True
                break
            kx1, ky1, kx2, ky2 = k["x"], k["y"], k["x"] + k["width"], k["y"] + k["height"]
            iw = max(0, min(x2, kx2) - max(x1, kx1))
            ih = max(0, min(y2, ky2) - max(y1, ky1))
            inter = iw * ih
            union = area_c + max(1, k["width"] * k["height"]) - inter
            if (inter / float(max(1, union))) >= iou_thresh:
                overlaps = True
                break
        if not overlaps:
            kept.append(c)
    return kept


class WatermarkDetectionEngine:
    """
    Modular local watermark & Gemini sparkle candidate detection engine.
    - Gemini Sparkle Detector: Calibrated NCC template match (ON by default).
    - Generic Watermark Detector: Corner edge/contrast heuristic (OPT-IN only).
    """

    def __init__(self):
        self._version = ENGINE_VERSION
        self._sparkle_tpl = load_sparkle_template()
        self._sparkle_alpha = load_sparkle_alpha_map()

    def get_engine_info(self) -> Dict[str, Any]:
        return {
            "name": "Local Computer Vision Watermark & Gemini Sparkle Detector",
            "version": self._version,
            "offline": True,
            "sparkle_threshold_canonical": SPARKLE_NCC_THRESHOLD_CANONICAL,
            "sparkle_threshold_bottom": SPARKLE_NCC_THRESHOLD_BOTTOM,
            "sparkle_threshold_top": SPARKLE_NCC_THRESHOLD_TOP,
            "alpha_safe_limit": ALPHA_SAFE_LIMIT,
            "signals": [
                "Canonical BR Position Prior (W-166, H-166, thresh=0.48)",
                "Calibrated Gemini Sparkle Template NCC (ON by default)",
                "Reverse Alpha Blending Removal (B = (I - a*W)/(1 - a))",
                "Generic Corner Signature Scan (Opt-in)",
            ],
        }

    def reverse_alpha_remove_sparkle(
        self, img_bgr: np.ndarray, bx: int, by: int, bw: int, bh: int, alpha_safe_limit: float = ALPHA_SAFE_LIMIT
    ) -> Tuple[np.ndarray, bool]:
        """
        Recover underlying background B = (I - alpha * 255) / (1 - alpha) where alpha <= alpha_safe_limit,
        with smooth feather blending along the outer star perimeter. Leaves pixels outside the mask untouched.
        """
        out, ok, _ = self.reverse_alpha_with_ring_cleanup(img_bgr, bx, by, bw, bh, alpha_safe_limit=alpha_safe_limit, run_ring_cleanup=False)
        return out, ok

    def reverse_alpha_with_ring_cleanup(
        self,
        img_bgr: np.ndarray,
        bx: int,
        by: int,
        bw: int,
        bh: int,
        alpha_safe_limit: float = ALPHA_SAFE_LIMIT,
        run_ring_cleanup: bool = True,
        adaptive_fit: bool = True,
    ) -> Tuple[np.ndarray, bool, Dict[str, Any]]:
        """
        Recover underlying background B = (I - alpha_eff * 255) / (1 - alpha_eff) inside star footprint.
        When adaptive_fit=True, estimates sub-box shift (dx, dy in [-2,+2]), opacity multiplier
        k in [0.08, 1.15], and edge blur sigma in (0.0, 0.9, 1.5) minimizing residual |NCC| to handle
        faint, shifted, or slightly blurred sparkles cleanly. Runs narrow 2px perimeter Telea cleanup
        and leaves every pixel outside (star_core | ring_allowed) strictly identical (diff == 0).
        """
        if self._sparkle_alpha is None or img_bgr is None or img_bgr.size == 0:
            return img_bgr, False, {}
        ih, iw = img_bgr.shape[:2]
        x1, y1 = max(0, bx), max(0, by)
        x2, y2 = min(iw, bx + bw), min(ih, by + bh)
        rw, rh = x2 - x1, y2 - y1
        if rw <= 0 or rh <= 0:
            return img_bgr, False, {}

        t_r = cv2.resize(self._sparkle_tpl, (rw, rh), interpolation=cv2.INTER_AREA).astype(np.float32)
        best_dx, best_dy = 0, 0
        best_sigma = 0.0
        best_k = 1.0

        if adaptive_fit:
            pad = 3
            ex1, ey1 = max(0, x1 - pad), max(0, y1 - pad)
            ex2, ey2 = min(iw, x2 + pad), min(ih, y2 + pad)
            eg = cv2.cvtColor(img_bgr[ey1:ey2, ex1:ex2, :3], cv2.COLOR_BGR2GRAY).astype(np.float32) if len(img_bgr.shape) >= 3 else img_bgr[ey1:ey2, ex1:ex2].astype(np.float32)

            def _align_corr(patch_g: np.ndarray) -> float:
                v_m = patch_g < 248.0
                v_frac = float(np.mean(v_m))
                if v_frac < 0.08:
                    return -2.0
                if v_frac >= 0.95:
                    return float(cv2.matchTemplate(patch_g, t_r, cv2.TM_CCOEFF_NORMED)[0, 0]) if float(np.std(patch_g)) > 1e-4 else -2.0
                gv = patch_g[v_m]
                tv = t_r[v_m]
                if float(np.std(gv)) < 1e-4 or float(np.std(tv)) < 1e-4:
                    return -2.0
                g0 = gv - float(np.mean(gv))
                t0 = tv - float(np.mean(tv))
                return float(np.sum(g0 * t0) / (np.linalg.norm(g0) * np.linalg.norm(t0) + 1e-8))

            zero_sx, zero_sy = (x1 - ex1), (y1 - ey1)
            zero_u = _align_corr(eg[zero_sy : zero_sy + rh, zero_sx : zero_sx + rw])
            best_u_align = zero_u
            cand_dx, cand_dy = 0, 0
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    sx, sy = zero_sx + dx, zero_sy + dy
                    if sx < 0 or sy < 0 or sx + rw > eg.shape[1] or sy + rh > eg.shape[0]:
                        continue
                    sub_g = eg[sy : sy + rh, sx : sx + rw]
                    u = _align_corr(sub_g)
                    if u > best_u_align:
                        best_u_align, cand_dx, cand_dy = u, dx, dy
            if (cand_dx != 0 or cand_dy != 0) and (best_u_align > zero_u + 0.015):
                best_dx, best_dy = cand_dx, cand_dy
            x1 = max(0, min(iw - rw, x1 + best_dx))
            y1 = max(0, min(ih - rh, y1 + best_dy))
            x2, y2 = x1 + rw, y1 + rh

        out = img_bgr.copy()
        roi_orig = out[y1:y2, x1:x2, :3].astype(np.float32)
        roi_gray = cv2.cvtColor(roi_orig.astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
        pre_u = float(cv2.matchTemplate(roi_gray, t_r, cv2.TM_CCOEFF_NORMED)[0, 0]) if float(np.std(roi_gray)) > 1e-4 else 0.0

        if adaptive_fit:
            valid_m = roi_gray < 248.0
            use_unmasked = (pre_u >= 0.45) or (float(np.mean(valid_m)) < 0.12)
            best_abs_res = 999.0
            sigmas = (0.0, 0.9, 1.5) if use_unmasked else (0.0,)

            def _eval_res(k_val: float, a_arr: np.ndarray) -> float:
                sa = np.minimum(a_arr * k_val, float(alpha_safe_limit))
                a3_l = sa[:, :, None]
                rec_l = np.clip((roi_orig - a3_l * 255.0) / np.maximum(1e-3, 1.0 - a3_l), 0.0, 255.0)
                wb_l = np.clip((a_arr - 0.015) / 0.020, 0.0, 1.0)[:, :, None]
                bl_l = np.where(wb_l > 0.0, np.clip(wb_l * rec_l + (1.0 - wb_l) * roi_orig, 0.0, 255.0), roi_orig)
                g_l = cv2.cvtColor(np.round(bl_l).astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
                if use_unmasked:
                    if float(np.std(g_l)) < 1e-4:
                        return 0.0
                    return abs(float(cv2.matchTemplate(g_l, t_r, cv2.TM_CCOEFF_NORMED)[0, 0]))
                gv = g_l[valid_m]
                tv = t_r[valid_m]
                if gv.size == 0 or float(np.std(gv)) < 1e-4 or float(np.std(tv)) < 1e-4:
                    return 0.0
                g0 = gv - float(np.mean(gv))
                t0 = tv - float(np.mean(tv))
                return abs(float(np.sum(g0 * t0) / (np.linalg.norm(g0) * np.linalg.norm(t0) + 1e-8)))

            k_min = 0.08 if pre_u >= 0.45 else 0.25
            for sig in sigmas:
                a_src = self._sparkle_alpha if sig == 0.0 else cv2.GaussianBlur(self._sparkle_alpha, (5, 5), sig)
                a_cur = cv2.resize(a_src, (rw, rh), interpolation=cv2.INTER_LINEAR) if (rh, rw) != a_src.shape else a_src
                cands = [(_eval_res(float(kv), a_cur), float(kv)) for kv in np.linspace(k_min, 1.15, 10)]
                cands.sort()
                k0 = cands[0][1]
                for kv in np.linspace(max(k_min, k0 - 0.12), min(1.15, k0 + 0.12), 7):
                    res_v = _eval_res(float(kv), a_cur)
                    if res_v < best_abs_res:
                        best_abs_res = res_v
                        best_k = float(kv)
                        best_sigma = float(sig)

        a_src_final = self._sparkle_alpha if best_sigma == 0.0 else cv2.GaussianBlur(self._sparkle_alpha, (5, 5), best_sigma)
        alpha = cv2.resize(a_src_final, (rw, rh), interpolation=cv2.INTER_LINEAR) if (rh, rw) != a_src_final.shape else a_src_final

        safe_a = np.minimum(alpha * best_k, float(alpha_safe_limit))
        a3 = np.repeat(safe_a[:, :, None], 3, axis=2)
        recovered = np.clip((roi_orig - a3 * 255.0) / np.maximum(1e-3, 1.0 - a3), 0.0, 255.0)
        # Smooth blend inside star_core (alpha > 0.015); full recovery from alpha >= 0.035 upward
        w_blend = np.clip((alpha - 0.015) / 0.020, 0.0, 1.0)[:, :, None]
        blended = np.where(w_blend > 0.0, np.clip(w_blend * recovered + (1.0 - w_blend) * roi_orig, 0.0, 255.0), roi_orig)
        out[y1:y2, x1:x2, :3] = np.round(blended).astype(np.uint8)

        star_core = alpha > 0.015
        outline = cv2.morphologyEx((alpha > 0.08).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
        ring_allowed = (cv2.dilate(outline, np.ones((3, 3), np.uint8)) > 0) & (~(alpha > 0.25))
        allowed_roi = star_core | ring_allowed

        ring_triggered_px = 0
        ring_trace_p95_before = 0.0
        ring_trace_p95_after = 0.0
        visible_trace = False

        if run_ring_cleanup and np.any(ring_allowed):
            g_bef = cv2.cvtColor(roi_orig.astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
            g_aft = cv2.cvtColor(out[y1:y2, x1:x2, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
            gx_b = cv2.Sobel(g_bef, cv2.CV_32F, 1, 0, ksize=3)
            gy_b = cv2.Sobel(g_bef, cv2.CV_32F, 0, 1, ksize=3)
            grad_bef = np.hypot(gx_b, gy_b)
            med5_aft = cv2.medianBlur(g_aft.astype(np.uint8), 5).astype(np.float32)

            smooth_ring = ring_allowed & (grad_bef < 30.0) & (g_bef < 248.0)
            anom_diff = np.abs(g_aft - med5_aft)
            if np.any(smooth_ring):
                ring_trace_p95_before = round(float(np.percentile(anom_diff[smooth_ring], 95)), 2)

            # Dark unintentional outline step or smooth-backdrop perimeter trace > 6.0 gray levels
            dark_trough = ring_allowed & ((med5_aft - g_aft) > 12.0) & (g_bef > 100.0) & (grad_bef < 55.0)
            trig_mask = ((smooth_ring & (anom_diff > 6.0)) | dark_trough).astype(np.uint8) * 255
            ring_triggered_px = int(np.count_nonzero(trig_mask))
            if ring_triggered_px >= 8:
                # Slight 1px dilation bounded strictly inside allowed_roi
                trig_d = cv2.dilate(trig_mask, np.ones((3, 3), np.uint8))
                trig_d[~ring_allowed] = 0
                inp_roi = cv2.inpaint(out[y1:y2, x1:x2, :3], trig_d, 2, cv2.INPAINT_TELEA)
                out[y1:y2, x1:x2, :3] = inp_roi
                g_fin = cv2.cvtColor(inp_roi, cv2.COLOR_BGR2GRAY).astype(np.float32)
                med5_fin = cv2.medianBlur(g_fin.astype(np.uint8), 5).astype(np.float32)
                if np.any(smooth_ring):
                    ring_trace_p95_after = round(float(np.percentile(np.abs(g_fin - med5_fin)[smooth_ring], 95)), 2)
            else:
                ring_trace_p95_after = ring_trace_p95_before

            # Flag NEEDS_REVIEW only if after cleanup the smooth perimeter still shows strong trace
            visible_trace = bool(np.any(smooth_ring) and ring_trace_p95_after > 14.0)

        allowed_full = np.zeros((ih, iw), dtype=bool)
        allowed_full[y1:y2, x1:x2] = allowed_roi
        return out, True, {
            "ring_triggered_px": ring_triggered_px,
            "ring_trace_p95_before": ring_trace_p95_before,
            "ring_trace_p95_after": ring_trace_p95_after,
            "visible_trace": visible_trace,
            "allowed_mask_full": allowed_full,
            "k_est": round(best_k, 3),
            "shift": (best_dx, best_dy),
            "sigma": best_sigma,
            "aligned_box": (x1, y1, rw, rh),
        }

    def score_sparkle_box(self, img_bgr: np.ndarray, bx: int, by: int, bw: int, bh: int, corner_name: str = "Bottom-Right") -> float:
        """Measure exact signed sparkle template NCC inside an existing bounding box (no zero-clamping)."""
        if img_bgr is None or img_bgr.size == 0 or bw < 20 or bh < 20:
            return 0.0
        h, w = img_bgr.shape[:2]
        x1, y1 = max(0, bx), max(0, by)
        x2, y2 = min(w, bx + bw), min(h, by + bh)
        patch = img_bgr[y1:y2, x1:x2]
        if patch.size == 0:
            return 0.0
        gray = cv2.cvtColor(patch[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32) if len(patch.shape) >= 3 else patch.astype(np.float32)
        if float(np.std(gray)) < 1e-4:
            return 0.0
        tpl_resized = cv2.resize(self._sparkle_tpl, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_AREA)
        if corner_name != "Bottom-Right":
            return round(float(cv2.matchTemplate(gray, tpl_resized, cv2.TM_CCOEFF_NORMED)[0, 0]), 4)
        valid = gray < 248.0
        if float(np.mean(valid)) >= 0.08 and float(np.std(gray[valid])) >= 1e-4 and float(np.std(tpl_resized[valid])) >= 1e-4:
            g0 = gray[valid] - float(np.mean(gray[valid]))
            t0 = tpl_resized[valid] - float(np.mean(tpl_resized[valid]))
            return round(float(np.sum(g0 * t0) / (np.linalg.norm(g0) * np.linalg.norm(t0) + 1e-8)), 4)
        return round(float(cv2.matchTemplate(gray, tpl_resized, cv2.TM_CCOEFF_NORMED)[0, 0]), 4)

    def compute_signed_sparkle_scores(
        self,
        pre_bgr: np.ndarray,
        post_bgr: np.ndarray,
        bx: int,
        by: int,
        bw: int,
        bh: int,
    ) -> Dict[str, float]:
        """
        Compute unclamped signed NCC scores (pre, post, and negated-template inverse-star)
        inside the candidate box, returning raw floats in [-1.0, 1.0].
        """
        h, w = pre_bgr.shape[:2]
        x1, y1 = max(0, bx), max(0, by)
        x2, y2 = min(w, bx + bw), min(h, by + bh)
        rw, rh = x2 - x1, y2 - y1
        if rw < 16 or rh < 16:
            return {
                "signed_u_pre": 0.0,
                "signed_u_post": 0.0,
                "signed_m_pre": 0.0,
                "signed_m_post": 0.0,
                "inverse_star_u_post": 0.0,
                "inverse_star_m_post": 0.0,
            }

        pre_g = cv2.cvtColor(pre_bgr[y1:y2, x1:x2, :3], cv2.COLOR_BGR2GRAY).astype(np.float32) if len(pre_bgr.shape) >= 3 else pre_bgr[y1:y2, x1:x2].astype(np.float32)
        post_g = cv2.cvtColor(post_bgr[y1:y2, x1:x2, :3], cv2.COLOR_BGR2GRAY).astype(np.float32) if len(post_bgr.shape) >= 3 else post_bgr[y1:y2, x1:x2].astype(np.float32)
        t_r = cv2.resize(self._sparkle_tpl, (rw, rh), interpolation=cv2.INTER_AREA).astype(np.float32)

        u_pre = float(cv2.matchTemplate(pre_g, t_r, cv2.TM_CCOEFF_NORMED)[0, 0]) if float(np.std(pre_g)) > 1e-4 else 0.0
        u_post = float(cv2.matchTemplate(post_g, t_r, cv2.TM_CCOEFF_NORMED)[0, 0]) if float(np.std(post_g)) > 1e-4 else 0.0
        inv_u_post = float(cv2.matchTemplate(post_g, -t_r, cv2.TM_CCOEFF_NORMED)[0, 0]) if float(np.std(post_g)) > 1e-4 else 0.0

        valid = pre_g < 248.0
        if float(np.mean(valid)) >= 0.08:
            def _raw_masked(g_arr: np.ndarray, tpl_arr: np.ndarray, fallback: float) -> float:
                gv = g_arr[valid]
                tv = tpl_arr[valid]
                if float(np.std(gv)) < 1e-4 or float(np.std(tv)) < 1e-4:
                    return fallback
                g0 = gv - float(np.mean(gv))
                t0 = tv - float(np.mean(tv))
                return float(np.sum(g0 * t0) / (np.linalg.norm(g0) * np.linalg.norm(t0) + 1e-8))

            m_pre = _raw_masked(pre_g, t_r, u_pre)
            m_post = _raw_masked(post_g, t_r, u_post)
            inv_m_post = _raw_masked(post_g, -t_r, inv_u_post)
        else:
            m_pre, m_post, inv_m_post = u_pre, u_post, inv_u_post

        return {
            "signed_u_pre": round(u_pre, 4),
            "signed_u_post": round(u_post, 4),
            "signed_m_pre": round(m_pre, 4),
            "signed_m_post": round(m_post, 4),
            "inverse_star_u_post": round(inv_u_post, 4),
            "inverse_star_m_post": round(inv_m_post, 4),
        }

    def compute_star_shape_metrics(self, patch_bgr: np.ndarray) -> Dict[str, float]:
        """
        Measure background-invariant 4-point star symmetry and star-vs-notch contrast:
        - Removes smooth local background (GaussianBlur sigma ~ 0.14*w) so step edges (e.g. #3 horizon) do not bias rotation.
        - Returns dL_all, hp_sn, hp_c90, cos4 (cos(4*theta) harmonic alignment), and sym4_frac (4-fold purity vs m=1..3).
        """
        if patch_bgr is None or patch_bgr.size == 0:
            return {"dL_all": 0.0, "hp_sn": 0.0, "hp_c90": 0.0, "cos4": 0.0, "sym4_frac": 0.0}
        g = cv2.cvtColor(patch_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32) if len(patch_bgr.shape) >= 3 else patch_bgr.astype(np.float32)
        ph, pw = g.shape
        t_r = cv2.resize(self._sparkle_tpl, (pw, ph), interpolation=cv2.INTER_AREA).astype(np.float32)
        yy, xx = np.mgrid[0:ph, 0:pw]
        cy, cx = (ph - 1) / 2.0, (pw - 1) / 2.0
        dx = (xx - cx) / max(1.0, pw * 0.5)
        dy = (yy - cy) / max(1.0, ph * 0.5)
        rr = np.hypot(dx, dy)
        theta = np.arctan2(dy, dx)

        on_axis = (np.abs(dx) < 0.16) | (np.abs(dy) < 0.16)
        notch_mask = (~on_axis) & (t_r < 0.08) & (rr >= 0.20) & (rr <= 0.78)
        star_core = t_r > 0.50

        bg_smooth = cv2.GaussianBlur(g, (0, 0), sigmaX=max(5.0, pw * 0.14))
        hp = g - bg_smooth
        dL_all = float(np.mean(g[star_core]) - np.mean(g[notch_mask])) if np.any(notch_mask) and np.any(star_core) else 0.0
        hp_sn = float(np.mean(hp[star_core]) - np.mean(hp[notch_mask])) if np.any(notch_mask) and np.any(star_core) else 0.0

        ann = (rr >= 0.08) & (rr <= 0.88)
        h0 = hp - float(np.mean(hp[ann]))
        n0 = float(np.linalg.norm(h0[ann])) + 1e-6
        h90 = cv2.rotate(hp, cv2.ROTATE_90_CLOCKWISE)
        h90 = h90 - float(np.mean(h90[ann]))
        hp_c90 = float(np.sum(h0[ann] * h90[ann]) / (n0 * (float(np.linalg.norm(h90[ann])) + 1e-6)))

        f_ann = (rr >= 0.15) & (rr <= 0.85)
        hf = hp[f_ann] - float(np.mean(hp[f_ann]))
        basis4 = np.cos(4.0 * theta[f_ann])
        cos4 = float(np.sum(hf * basis4) / (np.linalg.norm(hf) * np.linalg.norm(basis4) + 1e-6))

        b1 = np.cos(theta[f_ann]) + 1j * np.sin(theta[f_ann])
        b2 = np.cos(2 * theta[f_ann]) + 1j * np.sin(2 * theta[f_ann])
        b3 = np.cos(3 * theta[f_ann]) + 1j * np.sin(3 * theta[f_ann])
        c4_pwr = max(0.0, float(np.sum(hf * basis4))) ** 2
        asym_pwr = float(abs(np.sum(hf * b1)) ** 2 + abs(np.sum(hf * b2)) ** 2 + abs(np.sum(hf * b3)) ** 2)
        sym4_frac = c4_pwr / max(1e-6, c4_pwr + asym_pwr)

        return {
            "dL_all": round(dL_all, 2),
            "hp_sn": round(hp_sn, 2),
            "hp_c90": round(hp_c90, 3),
            "cos4": round(cos4, 3),
            "sym4_frac": round(sym4_frac, 3),
        }

    def evaluate_patch_gates(
        self, patch_bgr: np.ndarray, corner_name: str, canonical_br: bool = False
    ) -> Tuple[bool, float, Dict[str, Any]]:
        """
        Enforce structure (std >= 4.0, Sobel edge energy >= 4.0) and Gemini sparkle contrast/color
        signature inside the template footprint. Flat white/gray corners always return (False, 0.0).
        """
        if patch_bgr is None or patch_bgr.size == 0:
            return False, 0.0, {"reason": "empty"}
        gray = cv2.cvtColor(patch_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32) if len(patch_bgr.shape) >= 3 else patch_bgr.astype(np.float32)
        ph, pw = gray.shape
        tpl_r = cv2.resize(self._sparkle_tpl, (pw, ph), interpolation=cv2.INTER_AREA)
        yy, xx = np.mgrid[0:ph, 0:pw]
        star_core = tpl_r > 0.55
        star_full = tpl_r > 0.25
        notches = (~star_full) & (tpl_r < 0.05) & (np.abs(xx - pw / 2.0) < pw * 0.39) & (np.abs(yy - ph / 2.0) < ph * 0.39)

        patch_std = float(np.std(gray))
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        edge_energy = float(np.mean(np.hypot(gx, gy)[star_full])) if np.any(star_full) else 0.0

        core_vals = gray[star_core]
        notch_vals = gray[notches]
        dL_all = float(np.mean(core_vals) - np.mean(notch_vals)) if (core_vals.size > 0 and notch_vals.size > 0) else 0.0
        nw_c = core_vals < 248.0
        nw_n = notch_vals < 248.0
        dL_nw = float(np.mean(core_vals[nw_c]) - np.mean(notch_vals[nw_n])) if (np.any(nw_c) and np.any(nw_n)) else dL_all
        dark_core = float(np.mean(core_vals < 65.0)) if core_vals.size > 0 else 1.0
        nw_core_frac = float(np.mean(nw_c)) if core_vals.size > 0 else 0.0

        chroma = 0.0
        if len(patch_bgr.shape) == 3 and patch_bgr.shape[2] >= 3 and np.any(star_core):
            b = patch_bgr[:, :, 0][star_core].astype(np.float32)
            g = patch_bgr[:, :, 1][star_core].astype(np.float32)
            r = patch_bgr[:, :, 2][star_core].astype(np.float32)
            chroma = float(np.mean(np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)))

        u_ncc = float(cv2.matchTemplate(gray, tpl_r, cv2.TM_CCOEFF_NORMED)[0, 0])

        # Route A (canonical BR only): low-opacity / subtle sparkle on uniform tinted or dark backdrop
        # Catches >=10% synthetic opacity cleanly while flat clean corners stay well below u_ncc=0.58 & dL_all=1.6
        if canonical_br and corner_name == "Bottom-Right" and u_ncc >= 0.58 and dL_all >= 1.6 and edge_energy >= 2.0:
            return True, round(u_ncc, 4), {
                "u_ncc": round(u_ncc, 4), "m_ncc": round(u_ncc, 4),
                "std": round(patch_std, 2), "edge": round(edge_energy, 2),
                "dL_all": round(dL_all, 1), "gate_route": "subtle_uniform",
            }

        # Route B (canonical BR only): bright studio floor with small peripheral dark object edge (#12)
        bg_ge200 = gray >= 200.0
        dark_edge_frac = float(np.mean(gray < 200.0))
        frac_254 = float(np.mean(gray >= 254.0))
        if (
            canonical_br
            and corner_name == "Bottom-Right"
            and 0.01 <= dark_edge_frac <= 0.15
            and frac_254 <= 0.35
            and edge_energy >= 3.0
            and u_ncc >= 0.15
            and float(np.mean(bg_ge200)) >= 0.65
            and float(np.std(gray[bg_ge200])) >= 0.3
        ):
            a_sub = gray[bg_ge200] - float(np.mean(gray[bg_ge200]))
            b_sub = tpl_r[bg_ge200] - float(np.mean(tpl_r[bg_ge200]))
            m_nodark = float(np.sum(a_sub * b_sub) / (np.linalg.norm(a_sub) * np.linalg.norm(b_sub) + 1e-8))
            if m_nodark >= 0.55 and dL_all >= 10.0:
                return True, round(m_nodark, 4), {
                    "u_ncc": round(u_ncc, 4), "m_ncc": round(m_nodark, 4),
                    "std": round(patch_std, 2), "edge": round(edge_energy, 2),
                    "dL_all": round(dL_all, 1), "gate_route": "nodark_studio_floor",
                }

        if patch_std < 4.0 or edge_energy < 4.0:
            return False, 0.0, {"reason": "flat_corner", "std": round(patch_std, 2), "edge": round(edge_energy, 2)}

        min_nw = 0.08 if canonical_br else 0.25
        m_ncc = float(compute_masked_ncc_map(gray, tpl_r, min_nonwhite_frac=min_nw)[0, 0])

        if dL_all < 6.0 and dL_nw < 25.0:
            return False, 0.0, {"reason": "no_positive_contrast", "dL_all": round(dL_all, 1), "dL_nw": round(dL_nw, 1)}
        if dark_core > 0.12:
            return False, 0.0, {"reason": "dark_ink_object", "dark_core": round(dark_core, 3)}
        # Allow clipped sparkles on bright machine parts overlapping white margins when non-white contrast is strong
        allow_clipped_neg_u = (
            (corner_name == "Bottom-Right" and nw_core_frac >= 0.40 and dL_nw >= 45.0 and dark_core <= 0.05 and u_ncc >= -0.10)
            or (canonical_br and corner_name == "Bottom-Right" and nw_core_frac >= 0.15 and dL_nw >= 45.0 and dark_core <= 0.05 and u_ncc >= 0.02)
        )
        if u_ncc < 0.05 and not allow_clipped_neg_u:
            return False, 0.0, {"reason": "negative_unmasked_ncc", "u_ncc": round(u_ncc, 3)}
        if chroma > 65.0 and u_ncc < 0.25:
            return False, 0.0, {"reason": "chromatic_object", "chroma": round(chroma, 1), "u_ncc": round(u_ncc, 3)}

        if corner_name != "Bottom-Right":
            return True, round(u_ncc, 4), {"u_ncc": round(u_ncc, 4), "m_ncc": round(m_ncc, 4), "std": round(patch_std, 2), "edge": round(edge_energy, 2), "dL_all": round(dL_all, 1)}

        min_core_req = 0.14 if canonical_br else 0.20
        if nw_core_frac < min_core_req and u_ncc < 0.30:
            return False, round(u_ncc, 4), {"reason": "tiny_nonwhite_sliver", "nw_core": round(nw_core_frac, 2), "u_ncc": round(u_ncc, 3)}
        return True, round(m_ncc, 4), {"u_ncc": round(u_ncc, 4), "m_ncc": round(m_ncc, 4), "std": round(patch_std, 2), "edge": round(edge_energy, 2), "dL_all": round(dL_all, 1)}

    def get_sparkle_inpaint_mask(self, img_shape: Tuple[int, int], bx: int, by: int, bw: int, bh: int, dilate_px: int = 3) -> np.ndarray:
        """Build tight 4-pointed star mask aligned to the candidate box."""
        h, w = img_shape[:2]
        mask = np.zeros((h, w), dtype=np.uint8)
        x1, y1 = max(0, bx), max(0, by)
        x2, y2 = min(w, bx + bw), min(h, by + bh)
        if x2 <= x1 or y2 <= y1:
            return mask
        tpl_resized = cv2.resize(self._sparkle_tpl, (x2 - x1, y2 - y1), interpolation=cv2.INTER_LINEAR)
        star_bin = (tpl_resized > 0.20).astype(np.uint8) * 255
        mask[y1:y2, x1:x2] = star_bin
        if dilate_px > 0:
            k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dilate_px * 2 + 1, dilate_px * 2 + 1))
            mask = cv2.dilate(mask, k)
        return mask

    def detect_gemini_sparkles(
        self, img_bgr: np.ndarray, scales: Tuple[float, ...] = (1.0,)
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Detect Gemini sparkle logos in corner regions using calibrated NCC + structure/contrast gates:
        - BR corner: white-clip-aware masked NCC >= 0.58 with structure & contrast checks
        - TL/TR/BL corners: full unmasked NCC >= 0.55 with structure & contrast checks
        Every returned hit carries review_status='unverified' until labeled by a human.
        """
        h, w = img_bgr.shape[:2]
        gray = cv2.cvtColor(img_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32) if len(img_bgr.shape) >= 3 else img_bgr.astype(np.float32)

        roi_size = 220
        corners = [
            ("Bottom-Right", max(0, w - roi_size), max(0, h - roi_size), w, h, SPARKLE_NCC_THRESHOLD_BOTTOM),
            ("Bottom-Left", 0, max(0, h - roi_size), min(w, roi_size), h, SPARKLE_NCC_THRESHOLD_NON_BR),
            ("Top-Right", max(0, w - roi_size), 0, w, min(h, roi_size), SPARKLE_NCC_THRESHOLD_NON_BR),
            ("Top-Left", 0, 0, min(w, roi_size), min(h, roi_size), SPARKLE_NCC_THRESHOLD_NON_BR),
        ]

        raw_hits: List[Dict[str, Any]] = []
        corner_max_scores: Dict[str, float] = {}

        # Priority 1: Canonical Gemini BR Position Prior ((W-166, H-166) exact first, else +- 6px, threshold=0.48)
        th0, tw0 = self._sparkle_tpl.shape
        cx_c, cy_c = max(0, w - 166), max(0, h - 166)
        canon_chosen = None
        if cy_c + th0 <= h and cx_c + tw0 <= w:
            epatch = img_bgr[cy_c : cy_c + th0, cx_c : cx_c + tw0]
            ok_e, sc_e, diag_e = self.evaluate_patch_gates(epatch, "Bottom-Right", canonical_br=True)
            if ok_e and sc_e >= SPARKLE_NCC_THRESHOLD_CANONICAL:
                canon_chosen = (cx_c, cy_c, sc_e, diag_e)

        if canon_chosen is None:
            rx1, ry1 = max(0, cx_c - 6), max(0, cy_c - 6)
            rx2, ry2 = min(w, cx_c + tw0 + 6), min(h, cy_c + th0 + 6)
            canon_roi = gray[ry1:ry2, rx1:rx2]
            if canon_roi.shape[0] >= th0 and canon_roi.shape[1] >= tw0:
                cmap = compute_masked_ncc_map(canon_roi, self._sparkle_tpl, min_nonwhite_frac=0.08)
                _, cmv, _, cml = cv2.minMaxLoc(cmap)
                if cmv < SPARKLE_NCC_THRESHOLD_CANONICAL:
                    umap = cv2.matchTemplate(canon_roi, self._sparkle_tpl, cv2.TM_CCOEFF_NORMED)
                    _, umv, _, uml = cv2.minMaxLoc(umap)
                    if umv > cmv:
                        cml = uml
                cgx, cgy = rx1 + int(cml[0]), ry1 + int(cml[1])
                cpatch = img_bgr[cgy : cgy + th0, cgx : cgx + tw0]
                ok_c, sc_c, diag_c = self.evaluate_patch_gates(cpatch, "Bottom-Right", canonical_br=True)
                if ok_c and sc_c >= SPARKLE_NCC_THRESHOLD_CANONICAL:
                    canon_chosen = (cgx, cgy, sc_c, diag_c)

        if canon_chosen is not None:
            cgx, cgy, sc_c, diag_c = canon_chosen
            star_m = self.compute_star_shape_metrics(img_bgr[cgy : cgy + th0, cgx : cgx + tw0])
            diag_c["star_shape"] = star_m
            should_remove = True
            gate_failed_low_sym = False
            det_reason = f"Canonical BR position prior NCC={sc_c:.4f} >= {SPARKLE_NCC_THRESHOLD_CANONICAL:.2f}"
            if sc_c < LOW_SCORE_GATE_CEILING:
                sym_ok = (
                    star_m["cos4"] >= LOW_SCORE_MIN_COS4
                    and star_m["sym4_frac"] >= LOW_SCORE_MIN_SYM4_FRAC
                    and star_m["hp_c90"] >= LOW_SCORE_MIN_HP_C90
                    and star_m["hp_sn"] >= LOW_SCORE_MIN_HP_SN
                    and star_m["dL_all"] >= LOW_SCORE_MIN_DL_ALL
                )
                if not sym_ok:
                    should_remove = False
                    gate_failed_low_sym = True
                    diag_c["gate_route"] = "unverified_low_sym"
                    det_reason = (
                        f"Low-score ({sc_c:.4f} < {LOW_SCORE_GATE_CEILING:.2f}) failed star-symmetry gate "
                        f"(cos4={star_m['cos4']:.3f}, sym4={star_m['sym4_frac']:.3f}, hp_c90={star_m['hp_c90']:.3f}, hp_sn={star_m['hp_sn']:.1f}); queued without removal"
                    )
            corner_max_scores["Bottom-Right"] = round(float(sc_c), 4)
            raw_hits.append({
                "x": cgx,
                "y": cgy,
                "width": tw0,
                "height": th0,
                "corner": "Bottom-Right",
                "is_sparkle": True,
                "should_remove": should_remove,
                "low_score_sym_gate_failed": gate_failed_low_sym,
                "position_prior": "canonical_br",
                "ncc_score": round(float(sc_c), 4),
                "candidate_type": "Gemini Sparkle Mark",
                "candidate_text": "[Sparkle Logo]",
                "candidate_score": round(float(sc_c), 4),
                "detection_method": "gemini_sparkle_canonical_br",
                "detection_reason": det_reason,
                "review_status": "unverified",
                "structure_diag": diag_c,
            })

        for cname, x1, y1, x2, y2, thresh in corners:
            if cname == "Bottom-Right" and any(h_it["corner"] == "Bottom-Right" for h_it in raw_hits):
                continue
            roi = gray[y1:y2, x1:x2]
            best_sc = 0.0
            best_rect = None
            best_diag: Dict[str, Any] = {}
            for sc in scales:
                th = max(24, int(round(self._sparkle_tpl.shape[0] * sc)))
                tw = max(24, int(round(self._sparkle_tpl.shape[1] * sc)))
                if roi.shape[0] < th or roi.shape[1] < tw:
                    continue
                tpl = cv2.resize(self._sparkle_tpl, (tw, th), interpolation=cv2.INTER_AREA) if sc != 1.0 else self._sparkle_tpl
                if cname != "Bottom-Right":
                    nmap = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
                else:
                    nmap = compute_masked_ncc_map(roi, tpl)
                _, mv, _, ml = cv2.minMaxLoc(nmap)
                gx, gy = x1 + int(ml[0]), y1 + int(ml[1])
                patch = img_bgr[gy : gy + th, gx : gx + tw]
                ok_g, eff_sc, diag = self.evaluate_patch_gates(patch, cname)
                if ok_g and eff_sc > best_sc:
                    best_sc = float(eff_sc)
                    best_rect = (gx, gy, tw, th)
                    best_diag = diag

            corner_max_scores[cname] = round(best_sc, 4)
            if best_rect is not None and best_sc >= thresh:
                gx, gy, gw, gh = best_rect
                raw_hits.append({
                    "x": gx,
                    "y": gy,
                    "width": gw,
                    "height": gh,
                    "corner": cname,
                    "is_sparkle": True,
                    "position_prior": "full_corner_roi",
                    "ncc_score": round(best_sc, 4),
                    "candidate_type": "Gemini Sparkle Mark",
                    "candidate_text": "[Sparkle Logo]",
                    "candidate_score": round(best_sc, 4),
                    "detection_method": "gemini_sparkle_ncc",
                    "detection_reason": f"Calibrated sparkle NCC={best_sc:.4f} >= {thresh:.2f} in {cname}",
                    "review_status": "unverified",
                    "structure_diag": best_diag,
                })

        merged = _merge_overlapping_candidates(raw_hits)
        return merged, {
            "corner_max_scores": corner_max_scores,
            "threshold_canonical_br": SPARKLE_NCC_THRESHOLD_CANONICAL,
            "threshold_br": SPARKLE_NCC_THRESHOLD_BOTTOM,
            "threshold_non_br": SPARKLE_NCC_THRESHOLD_NON_BR,
        }

    def detect_watermarks(
        self, asset: Any, include_generic: bool = False
    ) -> Tuple[List[Dict[str, Any]], str, str, Dict[str, Any]]:
        """
        Analyze an asset for Gemini sparkle marks (ON by default) and optional generic corner marks.
        Does NOT modify the image file on disk.
        """
        meta_info: Dict[str, Any] = {
            "cluster_rejected": False,
            "cluster_count": 0,
            "cluster_reason": "",
            "sparkle_detector_active": True,
            "generic_detector_active": include_generic,
        }

        if isinstance(asset, (str, Path)):
            file_path = str(asset)
        elif isinstance(asset, dict):
            file_path = asset.get("current_path") or asset.get("original_path") or ""
        else:
            file_path = str(asset) if asset else ""

        if not file_path or not os.path.exists(file_path):
            return [], self._version, "error_missing_file", meta_info

        try:
            img_array = np.fromfile(file_path, dtype=np.uint8)
            img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
            if img is None:
                raise ValueError("cv2.imdecode returned None")
        except Exception as read_err:
            logger.error("Failed to read image for watermark detection '%s': %s", file_path, read_err)
            return [], self._version, "error_decode_failed", meta_info

        # 1. Calibrated Gemini Sparkle Detection (ON by default)
        sparkle_hits, sparkle_meta = self.detect_gemini_sparkles(img)
        meta_info.update(sparkle_meta)

        if not include_generic:
            return sparkle_hits, self._version, "gemini_sparkle_ncc", meta_info

        # 2. Opt-in Generic Corner Signature Scan (Bottom corners only)
        h, w = img.shape[:2]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        corner_samples = [gray[0:10, 0:10], gray[0:10, -10:], gray[-10:, 0:10], gray[-10:, -10:]]
        bg_val = int(np.median([np.median(s) for s in corner_samples]))
        diff_from_bg = cv2.absdiff(gray, bg_val)
        _, fg_bin = cv2.threshold(diff_from_bg, 25, 255, cv2.THRESH_BINARY)
        _, labels, stats, _ = cv2.connectedComponentsWithStats(fg_bin)

        generic_cands: List[Dict[str, Any]] = []
        total_clusters_discarded = 0
        max_wm_w = int(w * 0.06)
        max_wm_h = int(h * 0.06)

        # Only BL and BR corners allowed for generic watermark heuristic (Req 2c)
        corner_zones = [
            ("Bottom-Right Corner", int(w * 0.85), int(h * 0.82), w, h),
            ("Bottom-Left Corner", 0, int(h * 0.82), int(w * 0.15), h),
        ]

        for cname, cx1, cy1, cx2, cy2 in corner_zones:
            roi = gray[cy1:cy2, cx1:cx2]
            if roi.size == 0 or roi.shape[0] < 12 or roi.shape[1] < 12:
                continue
            row_means = np.mean(roi, axis=1)
            if np.std(row_means) > 35.0:
                continue

            grad_x = cv2.Sobel(roi, cv2.CV_32F, 1, 0, ksize=3)
            grad_y = cv2.Sobel(roi, cv2.CV_32F, 0, 1, ksize=3)
            grad_mag = cv2.magnitude(grad_x, grad_y)
            _, thresh = cv2.threshold(grad_mag.astype(np.uint8), 60, 255, cv2.THRESH_BINARY)
            closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
            cnts, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            corner_cands = []
            for cnt in cnts:
                bx, by, bw, bh = cv2.boundingRect(cnt)
                if bw < 14 or bh < 14 or bw > max_wm_w or bh > max_wm_h:
                    continue
                aspect = bw / float(bh)
                if aspect < 0.5 or aspect > 2.0:
                    continue
                abs_x, abs_y = cx1 + bx, cy1 + by
                roi_labels = labels[abs_y : abs_y + bh, abs_x : abs_x + bw]
                fg_lbls = np.unique(roi_labels[roi_labels > 0])
                if any(stats[fl][2] > 100 or stats[fl][3] > 100 or stats[fl][4] > 1500 for fl in fg_lbls):
                    continue
                corner_cands.append({
                    "x": abs_x,
                    "y": abs_y,
                    "width": bw,
                    "height": bh,
                    "is_sparkle": False,
                    "candidate_type": "Possible Watermark Mark",
                    "candidate_text": "[Watermark]",
                    "candidate_score": 0.75,
                    "detection_method": "corner_signature_cv",
                    "detection_reason": f"Compact artificial mark in {cname} ({bw}x{bh}px)",
                    "review_status": "pending",
                })
            if len(corner_cands) >= 6:
                total_clusters_discarded += len(corner_cands)
                continue
            generic_cands.extend(corner_cands)

        if len(generic_cands) >= 10:
            total_clusters_discarded += len(generic_cands)
            generic_cands = []

        if total_clusters_discarded > 0:
            meta_info["cluster_rejected"] = True
            meta_info["cluster_count"] = total_clusters_discarded
            meta_info["cluster_reason"] = f"Discarded cluster of {total_clusters_discarded} corner candidates"

        combined = _merge_overlapping_candidates(sparkle_hits + generic_cands)
        return combined, self._version, "sparkle_plus_generic_cv", meta_info

    def process_and_save_asset(
        self, asset: Dict[str, Any]
    ) -> Tuple[bool, int, List[Dict[str, Any]]]:
        """Run watermark detection for UI workers/inspectors and persist results to SQLite."""
        from core.database import db
        asset_id = asset["id"]
        try:
            candidates, engine_ver, method, _ = self.detect_watermarks(asset)
            db.save_watermark_detection_result(
                asset_id=asset_id,
                regions=candidates,
                engine_version=engine_ver,
                detection_method=method,
                status="success",
            )
            return True, len(candidates), candidates
        except Exception as e:
            logger.error("Failed watermark detection for asset #%s: %s", asset_id, e)
            return False, 0, []


# Global singleton watermark engine
watermark_engine = WatermarkDetectionEngine()

