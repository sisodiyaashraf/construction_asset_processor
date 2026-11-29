"""
Watermark Detection & Review Engine (Stage 7 / Pipeline Engine)
Construction Asset Processor

Identifies suspected watermark candidates, attribution marks, logos,
and platform attribution signatures in corners of game assets.

Strictly non-destructive:
- Focuses strictly on corner regions (bottom-right, bottom-left, top-right, top-left).
- Caps mark size at <= 6% of image width and height.
- Rejects candidates that sit on large foreground tool/machine components.
- Tracks and flags cluster rejections (10+ candidates or >=6 per corner) as natural textures.
- Detects Gemini sparkle logo by position/size/shape without requiring text.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

logger = logging.getLogger("AssetProcessor.WatermarkEngine")

ENGINE_VERSION = "2.1.0"


class WatermarkDetectionEngine:
    """
    Modular local watermark candidate detection engine.
    Analyzes corner signatures and platform attribution badges.
    """

    def __init__(self):
        self._version = ENGINE_VERSION

    def get_engine_info(self) -> Dict[str, Any]:
        return {
            "name": "Local Computer Vision Watermark Detector",
            "version": self._version,
            "offline": True,
            "signals": [
                "Corner Signature Scan",
                "Gemini Sparkle Attribution Geometry",
                "Foreground Component Overlap Guard",
                "Cluster Rejection for Ground/Shadow Textures",
            ],
        }

    def detect_watermarks(self, asset: Any) -> Tuple[List[Dict[str, Any]], str, str, Dict[str, Any]]:
        """
        Analyze an asset for candidate watermark regions.
        Does NOT modify the image file on disk.
        Returns: (candidate_regions, engine_version, detection_method, metadata)
        """
        meta_info: Dict[str, Any] = {
            "cluster_rejected": False,
            "cluster_count": 0,
            "cluster_reason": "",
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

        h, w = img.shape[:2]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        # 1. Background and Foreground Component Analysis
        # Determine background level by sampling corners
        corner_samples = [gray[0:10, 0:10], gray[0:10, -10:], gray[-10:, 0:10], gray[-10:, -10:]]
        bg_val = int(np.median([np.median(s) for s in corner_samples]))
        diff_from_bg = cv2.absdiff(gray, bg_val)
        _, fg_bin = cv2.threshold(diff_from_bg, 25, 255, cv2.THRESH_BINARY)
        num_cc, labels, stats, centroids = cv2.connectedComponentsWithStats(fg_bin)

        candidates: List[Dict[str, Any]] = []
        total_clusters_discarded = 0

        # 2. Strict Corner Definitions
        max_wm_w = int(w * 0.06)  # Cap at 6% of image width (~165px at 2752)
        max_wm_h = int(h * 0.06)  # Cap at 6% of image height (~92px at 1536)

        corner_zones = [
            ("Bottom-Right Corner", int(w * 0.85), int(h * 0.82), w, h, True),
            ("Bottom-Left Corner", 0, int(h * 0.82), int(w * 0.15), h, False),
            ("Top-Right Corner", int(w * 0.85), 0, w, int(h * 0.18), False),
            ("Top-Left Corner", 0, 0, int(w * 0.15), int(h * 0.18), False),
        ]

        for cname, cx1, cy1, cx2, cy2, is_br in corner_zones:
            roi = gray[cy1:cy2, cx1:cx2]
            if roi.size == 0 or roi.shape[0] < 12 or roi.shape[1] < 12:
                continue

            # Natural ground gradient check in bottom corners
            if "Bottom" in cname:
                row_means = np.mean(roi, axis=1)
                if np.std(row_means) > 35.0:
                    continue

            grad_x = cv2.Sobel(roi, cv2.CV_32F, 1, 0, ksize=3)
            grad_y = cv2.Sobel(roi, cv2.CV_32F, 0, 1, ksize=3)
            grad_mag = cv2.magnitude(grad_x, grad_y)

            _, thresh = cv2.threshold(grad_mag.astype(np.uint8), 60, 255, cv2.THRESH_BINARY)
            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
            closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)

            cnts, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            corner_cands = []

            for cnt in cnts:
                bx, by, bw, bh = cv2.boundingRect(cnt)
                if bw < 14 or bh < 14:
                    continue
                if bw > max_wm_w or bh > max_wm_h:
                    continue

                aspect = bw / float(bh)
                if aspect < 0.5 or aspect > 2.0:
                    continue

                abs_x = cx1 + bx
                abs_y = cy1 + by

                # FOREGROUND OBJECT OVERLAP GUARD:
                # Check whether (abs_x, abs_y, bw, bh) falls inside a large foreground component
                # (e.g. tool handle, excavator boom, track link)
                roi_labels = labels[abs_y : abs_y + bh, abs_x : abs_x + bw]
                fg_lbls = np.unique(roi_labels[roi_labels > 0])
                is_part_of_large_object = False
                for fl in fg_lbls:
                    _, _, comp_w, comp_h, comp_area = stats[fl]
                    if comp_w > 100 or comp_h > 100 or comp_area > 1500:
                        is_part_of_large_object = True
                        break

                if is_part_of_large_object:
                    # Sits on a large foreground object (like a tool or vehicle) -> not a watermark!
                    continue

                # Watermark Signature Check (Task 3: semi-transparent overlay or uniform light stroke)
                roi_bgr = img[abs_y : abs_y + bh, abs_x : abs_x + bw]
                if roi_bgr.size > 0:
                    hsv = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV)
                    s_mean = float(np.mean(hsv[:, :, 1]))
                    v_mean = float(np.mean(hsv[:, :, 2]))
                    # Opaque soil, dirt mound, rock pebbles have high earthy saturation and dark value
                    if s_mean > 55.0 and v_mean < 160.0:
                        continue
                    # Check RGB brown tone
                    r_mean = float(np.mean(roi_bgr[:, :, 2]))
                    g_mean = float(np.mean(roi_bgr[:, :, 1]))
                    b_mean = float(np.mean(roi_bgr[:, :, 0]))
                    if r_mean > 1.25 * b_mean and r_mean > 1.10 * g_mean and v_mean < 180.0:
                        continue

                is_sparkle = is_br and (0.75 <= aspect <= 1.33) and (20 <= bw <= 65) and (20 <= bh <= 65)
                cand_type = "Possible Gemini Sparkle Mark" if is_sparkle else "Possible Watermark Mark"
                score = 0.90 if is_sparkle else 0.75

                corner_cands.append({
                    "x": abs_x,
                    "y": abs_y,
                    "width": bw,
                    "height": bh,
                    "candidate_type": cand_type,
                    "candidate_text": "[Sparkle Logo]" if is_sparkle else "[Watermark]",
                    "candidate_score": score,
                    "detection_method": "corner_sparkle_cv" if is_sparkle else "corner_signature_cv",
                    "detection_reason": f"Compact artificial mark in {cname} ({bw}×{bh}px, aspect: {aspect:.2f})",
                    "review_status": "pending",
                })

            # Cluster rejection: 6+ candidates in a single corner are natural textures
            if len(corner_cands) >= 6:
                total_clusters_discarded += len(corner_cands)
                continue

            candidates.extend(corner_cands)

        # Global cluster rejection: 10+ candidates overall are natural textures
        if len(candidates) >= 10:
            total_clusters_discarded += len(candidates)
            candidates = []

        if total_clusters_discarded > 0:
            meta_info["cluster_rejected"] = True
            meta_info["cluster_count"] = total_clusters_discarded
            meta_info["cluster_reason"] = (
                f"Discarded cluster of {total_clusters_discarded} corner candidates as natural ground/gravel textures"
            )

        return candidates, self._version, "corner_cv", meta_info
