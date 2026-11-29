"""
Text & Label Detection Engine for Construction Asset Processor
Identifies unwanted text, letters, numbers, vehicle labels, fake brand names,
captions, titles, UI text, and watermark candidates in game assets.

Strictly non-destructive: Never modifies original images, never deletes text from source files.
Supports local OpenCV computer-vision detection and optional neural EasyOCR adapter.
Enforces strict geometry rules and structural machine edge avoidance when EasyOCR is unavailable.
"""

import logging
import math
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

from core.database import db

logger = logging.getLogger(__name__)

# Standard detection categories
CATEGORIES = [
    "Alphabetic text",
    "Numbers",
    "Vehicle labels",
    "Fake brand names",
    "Watermark-like text",
    "Image captions",
    "Embedded titles",
    "UI text",
    "Unknown writing",
]

# Color mapping for bounding box rendering
CATEGORY_COLORS = {
    "Alphabetic text": "#3B82F6",       # Blue
    "Numbers": "#10B981",               # Emerald Green
    "Vehicle labels": "#F59E0B",        # Amber
    "Fake brand names": "#EC4899",      # Pink
    "Watermark-like text": "#EF4444",   # Red (Critical alert)
    "Image captions": "#8B5CF6",        # Violet
    "Embedded titles": "#6366F1",       # Indigo
    "UI text": "#06B6D4",               # Cyan
    "Unknown writing": "#9CA3AF",       # Cool Gray
}

# Review status options
REVIEW_STATUSES = [
    "pending",
    "unwanted",
    "intentional",
    "rejected",
]


class EasyOCRAdapter:
    """
    Adapter for EasyOCR neural text recognition.
    """

    def __init__(self):
        self._reader = None
        self._is_importable = False
        self._import_checked = False
        self._init_error = None

    def check_availability(self) -> Tuple[bool, str]:
        if self._import_checked:
            if self._is_importable:
                return True, "EasyOCR library is installed and ready."
            return False, self._init_error or "EasyOCR is not installed in the current environment."

        self._import_checked = True
        try:
            import easyocr  # noqa: F401
            self._is_importable = True
            return True, "EasyOCR library is installed and ready."
        except ImportError:
            self._is_importable = False
            self._init_error = (
                "EasyOCR is not installed in this environment.\n"
                "Defaulting to local OpenCV Computer Vision detector with strict geometry rules."
            )
            return False, self._init_error
        except Exception as e:
            self._is_importable = False
            self._init_error = f"Error importing EasyOCR: {str(e)}"
            return False, self._init_error

    def get_reader(self):
        if not self._is_importable:
            return None
        if self._reader is None:
            import easyocr
            self._reader = easyocr.Reader(['en'], gpu=False)
        return self._reader


class OpenCVTextDetector:
    """
    Local Computer Vision text detector with strict geometric filtering
    and machine structural edge rejection.
    """

    def __init__(self):
        try:
            self._mser = cv2.MSER_create(
                delta=5,
                min_area=30,
                max_area=18000,
                max_variation=0.25,
            )
        except Exception:
            self._mser = None

    def detect(self, img_bgr: np.ndarray, asset_meta: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """
        Detect candidate text regions in the image using strict CV geometry.
        Returns a list of region dictionaries.
        """
        if img_bgr is None or img_bgr.size == 0:
            return []

        h, w = img_bgr.shape[:2]
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)

        # Precompute structural edges to ignore candidates on hydraulic lines, boom, bucket, tracks
        smooth = cv2.bilateralFilter(gray, 7, 50, 50)
        structural_edges = cv2.Canny(smooth, 50, 150)

        # Morphological Gradient
        grad_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        grad_y = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        gradient = cv2.convertScaleAbs(cv2.addWeighted(cv2.absdiff(grad_x, 0), 0.7, cv2.absdiff(grad_y, 0), 0.3, 0))

        blurred = cv2.GaussianBlur(gradient, (3, 3), 0)
        _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        # Moderate horizontal kernel (no giant kernels that bridge entire machines)
        kernel_w = max(7, min(21, int(w * 0.008)))
        kernel_h = 3
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_w, kernel_h))
        connected = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel, iterations=1)

        contours, _ = cv2.findContours(connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        candidate_boxes = []

        # Strict caps per task requirements
        max_region_w = int(w * 0.25)   # Max 25% image width for a text line
        max_region_h = 85              # Max 85px height for game label text
        min_region_h = 10
        min_region_w = 14

        for cnt in contours:
            x, y, bw, bh = cv2.boundingRect(cnt)

            if bh < min_region_h or bh > max_region_h:
                continue
            if bw < min_region_w or bw > max_region_w:
                continue

            aspect = bw / float(bh)
            if aspect < 0.6 or aspect > 15.0:
                continue

            # Per-region area cap: max 1.5% of total image
            if (bw * bh) > (w * h * 0.015):
                continue

            # Check internal text stroke characteristics (must have character-like transitions)
            roi_gray = gray[y : y + bh, x : x + bw]
            if roi_gray.size == 0:
                continue

            # Adaptive threshold on ROI to check character components
            roi_bin = cv2.adaptiveThreshold(roi_gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 11, 2)
            num_cc, _, stats, centroids = cv2.connectedComponentsWithStats(roi_bin)

            # Filter valid character-like components inside box
            valid_chars = 0
            char_boxes = []
            for k in range(1, num_cc):
                _, _, cw, ch, ca = stats[k]
                if (0.25 * bh <= ch <= 0.95 * bh) and (3 <= cw <= bw * 0.45) and ca >= 15:
                    fill = ca / float(max(1, cw * ch))
                    if 0.12 <= fill <= 0.88:
                        valid_chars += 1
                        char_boxes.append((stats[k][0], stats[k][1], cw, ch))

            # Real text contains multiple characters (>= 3 characters per user requirement)
            if valid_chars < 3:
                continue

            # Check baseline horizontal alignment of characters
            char_boxes.sort(key=lambda b: b[0])
            y_centers = [b[1] + b[3] / 2.0 for b in char_boxes]
            y_std = np.std(y_centers)
            med_h = np.median([b[3] for b in char_boxes])
            if y_std > 0.45 * med_h:
                continue

            # Check if this box sits on machine's structural edges (hydraulic lines, boom, bucket teeth)
            if valid_chars <= 4:
                roi_struct = structural_edges[y : y + bh, x : x + bw]
                if roi_struct.size > 0:
                    edge_density = np.count_nonzero(roi_struct) / float(roi_struct.size)
                    if edge_density > 0.35:
                        continue
                    vert_proj = np.sum(roi_struct > 0, axis=1)
                    if np.count_nonzero(vert_proj > 0) > (bh * 0.85):
                        continue

            # Calculate optical text score (0.0 - 1.0)
            score = min(0.98, round(0.50 + min(0.48, (valid_chars * 0.04)), 2))
            if score < 0.60:
                continue

            candidate_boxes.append((x, y, bw, bh, score * 100.0))

        # Merge overlapping / adjacent character boxes
        merged_boxes = self._merge_boxes(candidate_boxes, w, h)

        detected_regions = []
        for x, y, bw, bh, score in merged_boxes:
            conf = min(0.95, max(0.60, round(score / 100.0, 3)))
            detected_regions.append({
                "box_x": x,
                "box_y": y,
                "box_w": bw,
                "box_h": bh,
                "recognized_text": "[Detected Text]",
                "confidence": conf,
                "category": "Vehicle labels" if y > h * 0.3 else "Alphabetic text",
                "is_watermark_candidate": 0,
                "model_name": "OpenCV-Strict-CV",
            })

        return detected_regions

    def _merge_boxes(
        self, boxes: List[Tuple[int, int, int, int, float]], img_w: int, img_h: int
    ) -> List[Tuple[int, int, int, int, float]]:
        if not boxes:
            return []

        rects = [[x, y, x + bw, y + bh, sc] for x, y, bw, bh, sc in boxes]
        merged = []
        used = [False] * len(rects)

        for i in range(len(rects)):
            if used[i]:
                continue
            cur_x1, cur_y1, cur_x2, cur_y2, cur_sc = rects[i]
            used[i] = True

            changed = True
            while changed:
                changed = False
                for j in range(len(rects)):
                    if used[j]:
                        continue
                    r2 = rects[j]
                    prox_x = 12
                    prox_y = 6
                    if not (r2[2] < (cur_x1 - prox_x) or r2[0] > (cur_x2 + prox_x)) and \
                       not (r2[3] < (cur_y1 - prox_y) or r2[1] > (cur_y2 + prox_y)):
                        cur_x1 = min(cur_x1, r2[0])
                        cur_y1 = min(cur_y1, r2[1])
                        cur_x2 = max(cur_x2, r2[2])
                        cur_y2 = max(cur_y2, r2[3])
                        cur_sc = max(cur_sc, r2[4])
                        used[j] = True
                        changed = True

            bw = cur_x2 - cur_x1
            bh = cur_y2 - cur_y1
            if bw <= img_w * 0.25 and bh <= 90:
                merged.append((cur_x1, cur_y1, bw, bh, cur_sc))

        return merged


class TextDetectionEngine:
    """
    Unified Text Detection Engine coordinating CV and neural adapters.
    """

    def __init__(self):
        self.easyocr_adapter = EasyOCRAdapter()
        self.cv_detector = OpenCVTextDetector()

    def get_engine_info(self) -> Dict[str, Any]:
        avail, msg = self.easyocr_adapter.check_availability()
        return {
            "name": "TextDetectionEngine",
            "easyocr_available": avail,
            "status_message": msg,
            "offline_cv_active": True,
        }

    def detect_text(self, image_input: Any, asset_meta: Optional[Dict[str, Any]] = None) -> Tuple[List[Dict[str, Any]], str, str]:
        """
        Main interface to detect text in an image.
        Returns: (regions, model_name, model_version)
        """
        if isinstance(image_input, (str, Path)):
            img_path = str(image_input)
            img_bgr = cv2.imread(img_path)
        elif isinstance(image_input, np.ndarray):
            img_bgr = image_input
        elif isinstance(image_input, Image.Image):
            img_bgr = cv2.cvtColor(np.array(image_input), cv2.COLOR_RGB2BGR)
        else:
            return [], "None", "0.0"

        if img_bgr is None or img_bgr.size == 0:
            return [], "None", "0.0"

        # Run detection across all categories (TextProcessor will handle check-only for protected categories)
        avail, _ = self.easyocr_adapter.check_availability()
        if avail:
            reader = self.easyocr_adapter.get_reader()
            if reader:
                try:
                    res = reader.readtext(img_bgr)
                    regions = []
                    for bbox, text, conf in res:
                        if conf >= 0.60:
                            x1, y1 = int(bbox[0][0]), int(bbox[0][1])
                            x2, y2 = int(bbox[2][0]), int(bbox[2][1])
                            regions.append({
                                "box_x": x1, "box_y": y1,
                                "box_w": x2 - x1, "box_h": y2 - y1,
                                "recognized_text": text,
                                "confidence": round(float(conf), 3),
                                "category": "Vehicle labels",
                                "is_watermark_candidate": 0,
                                "model_name": "EasyOCR",
                            })
                    return regions, "EasyOCR", "1.7.0"
                except Exception as e:
                    logger.warning("EasyOCR run failed: %s, falling back to CV", e)

        # Offline CV detector with strict geometry
        regions = self.cv_detector.detect(img_bgr, asset_meta)
        return regions, "OpenCV-Strict-CV", "2.0.0"
