"""
Text & Label Detection Engine for Construction Asset Processor
Identifies unwanted text, letters, numbers, vehicle labels, fake brand names,
captions, titles, UI text, and watermark candidates in game assets.

Strictly non-destructive: Never modifies original images, never deletes text from source files.
Supports local OpenCV computer-vision detection and optional neural EasyOCR adapter.
Enforces strict geometry rules and structural machine edge avoidance when EasyOCR is unavailable.
"""

import hashlib
import json
import logging
import math
import os
import time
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


def check_ocr_plausibility(
    text: str, conf: float, box_w: int, box_h: int, near_machine_edge: bool = False
) -> Tuple[bool, str]:
    """
    Validate OCR candidate plausibility (Pass 8, Req 3a):
    - Minimum recognized word length >= 3 ASCII letters or digits
    - Alphanumeric ratio >= 0.70 (non-space characters)
    - No full-width, CJK, or special symbols
    - Plausible box height vs text (12 <= box_h <= 110; rejects giant truss/structure boxes)
    - Require OCR confidence >= 0.80 when on or near machine structural edges
    """
    t = str(text or "").strip()
    if not t:
        return False, "empty_text"

    for ch in t:
        if ord(ch) > 127:
            return False, f"non_ascii_or_fullwidth({ch!r})"
        if not (ch.isalnum() or ch in " .,-:/()'&+#"):
            return False, f"special_symbol({ch!r})"

    alnum_chars = [c for c in t if c.isalnum()]
    non_space_chars = [c for c in t if not c.isspace()]
    if len(alnum_chars) < 3:
        return False, f"alnum_len_lt_3({len(alnum_chars)})"

    alnum_ratio = len(alnum_chars) / float(max(1, len(non_space_chars)))
    if alnum_ratio < 0.70:
        return False, f"low_alnum_ratio({alnum_ratio:.2f})"

    if box_h < 12 or box_h > 110:
        return False, f"implausible_box_height({box_h})"
    if box_w < 16:
        return False, f"implausible_box_width({box_w})"
    if box_h > 95 and len(non_space_chars) <= 8:
        return False, f"giant_box_short_text({len(non_space_chars)}_chars_in_{box_w}x{box_h})"

    if near_machine_edge and conf < 0.80:
        return False, f"low_conf_near_edge({conf:.3f}<0.80)"
    if conf < 0.50:
        return False, f"low_conf({conf:.3f}<0.50)"

    return True, "plausible"


_SHARED_RAPID_READER = None
_SHARED_OCR_CACHE: Optional[Dict[str, Any]] = None
_SHARED_OCR_CACHE_SIG: Optional[Tuple[bool, int, int]] = None


class RapidOCRAdapter:
    """
    Adapter for RapidOCR neural text recognition (ONNX-powered).
    Fast, lightweight OCR executing on CPU via onnxruntime.
    """

    def __init__(self):
        self._reader = None
        self._is_importable = False
        self._import_checked = False
        self._init_error = None

    def check_availability(self) -> Tuple[bool, str]:
        if _SHARED_RAPID_READER is not None:
            self._is_importable = True
            self._import_checked = True
            return True, "RapidOCR library is installed and ready."
        if self._import_checked:
            if self._is_importable:
                return True, "RapidOCR library is installed and ready."
            return False, self._init_error or "RapidOCR is not installed in the current environment."

        self._import_checked = True
        try:
            from rapidocr_onnxruntime import RapidOCR  # noqa: F401
            self._is_importable = True
            return True, "RapidOCR library is installed and ready."
        except ImportError:
            self._is_importable = False
            self._init_error = "RapidOCR is not installed in this environment."
            return False, self._init_error
        except Exception as e:
            self._is_importable = False
            self._init_error = f"Error importing RapidOCR: {str(e)}"
            return False, self._init_error

    def get_reader(self):
        global _SHARED_RAPID_READER
        if _SHARED_RAPID_READER is not None:
            self._reader = _SHARED_RAPID_READER
            return self._reader
        if not self._is_importable:
            avail, _ = self.check_availability()
            if not avail:
                return None
        if self._reader is None:
            try:
                from rapidocr_onnxruntime import RapidOCR
                _SHARED_RAPID_READER = RapidOCR()
                self._reader = _SHARED_RAPID_READER
            except Exception as e:
                logger.warning("Failed to initialize RapidOCR reader: %s", e)
                return None
        return self._reader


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


class GlyphGeometryDetector:
    """
    Local Computer Vision glyph-geometry gate with strict shape and spacing filtering.
    Does NOT read text characters or semantic strings.
    Tracks candidates suppressed by machine structural edges to ensure they route to review.
    """

    def __init__(self):
        try:
            self._mser = cv2.MSER_create(
                delta=5,
                min_area=25,
                max_area=18000,
                max_variation=0.35,
            )
        except Exception:
            self._mser = None

    def detect(self, img_bgr: np.ndarray, asset_meta: Optional[Dict[str, Any]] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Detect candidate glyph regions using geometry, stroke analysis, and structural edge filtering.
        Returns: (candidate_regions, suppressed_candidates)
        """
        if img_bgr is None or img_bgr.size == 0:
            return [], []

        h, w = img_bgr.shape[:2]
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)

        # Structural edges: hydraulic lines, boom, bucket teeth, tracks, cab rails
        smooth = cv2.bilateralFilter(gray, 7, 50, 50)
        structural_edges = cv2.Canny(smooth, 50, 150)

        # 1. Morphological Gradient
        grad_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        grad_y = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        gradient = cv2.convertScaleAbs(cv2.addWeighted(cv2.absdiff(grad_x, 0), 0.7, cv2.absdiff(grad_y, 0), 0.3, 0))

        blurred = cv2.GaussianBlur(gradient, (3, 3), 0)
        _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        kernel_w = max(7, min(21, int(w * 0.008)))
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_w, 3))
        connected = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel, iterations=1)

        contours, _ = cv2.findContours(connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        candidate_boxes = []
        suppressed_boxes = []

        max_region_w = int(w * 0.25)
        max_region_h = 85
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

            if (bw * bh) > (w * h * 0.015):
                continue

            roi_gray = gray[y : y + bh, x : x + bw]
            if roi_gray.size == 0:
                continue

            roi_bin = cv2.adaptiveThreshold(roi_gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 11, 2)
            num_cc, _, stats, centroids = cv2.connectedComponentsWithStats(roi_bin)

            valid_chars = 0
            char_boxes = []
            for k in range(1, num_cc):
                _, _, cw, ch, ca = stats[k]
                if (0.20 * bh <= ch <= 0.98 * bh) and (3 <= cw <= bw * 0.55) and ca >= 12:
                    fill = ca / float(max(1, cw * ch))
                    if 0.10 <= fill <= 0.90:
                        valid_chars += 1
                        char_boxes.append((stats[k][0], stats[k][1], cw, ch))

            if valid_chars < 3:
                continue

            char_boxes.sort(key=lambda b: b[0])
            y_centers = [b[1] + b[3] / 2.0 for b in char_boxes]
            y_std = np.std(y_centers)
            med_h = np.median([b[3] for b in char_boxes])
            if y_std > 0.50 * med_h:
                continue

            # Calculate optical glyph-geometry score (0.0 - 1.0)
            score = min(0.98, round(0.50 + min(0.48, (valid_chars * 0.04)), 2))
            if score < 0.60:
                continue

            # Check if this box sits on machine's structural edges (hydraulic lines, boom, bucket teeth)
            is_suppressed = False
            suppression_reason = ""
            roi_struct = structural_edges[y : y + bh, x : x + bw]
            if roi_struct.size > 0:
                edge_density = np.count_nonzero(roi_struct) / float(roi_struct.size)
                if edge_density > 0.35:
                    is_suppressed = True
                    suppression_reason = f"Structural edge density ({edge_density:.2f} > 0.35) overlapping machine machinery"
                else:
                    vert_proj = np.sum(roi_struct > 0, axis=1)
                    if np.count_nonzero(vert_proj > 0) > (bh * 0.85):
                        is_suppressed = True
                        suppression_reason = f"Structural vertical continuity on machine edge ({np.count_nonzero(vert_proj > 0)} > {bh * 0.85:.0f})"

            if is_suppressed:
                suppressed_boxes.append((x, y, bw, bh, score * 100.0, suppression_reason))
            else:
                candidate_boxes.append((x, y, bw, bh, score * 100.0))

        merged_candidates = self._merge_boxes([(b[0], b[1], b[2], b[3], b[4]) for b in candidate_boxes], w, h)
        
        detected_regions = []
        for x, y, bw, bh, score in merged_candidates:
            conf = min(0.95, max(0.60, round(score / 100.0, 3)))
            detected_regions.append({
                "box_x": x,
                "box_y": y,
                "box_w": bw,
                "box_h": bh,
                "recognized_text": "[Glyph Candidate - Unverified by OCR]",
                "confidence": conf,
                "category": "Vehicle labels" if y > h * 0.3 else "Alphabetic text",
                "is_watermark_candidate": 0,
                "model_name": "Glyph-Geometry-Gate",
                "ocr_verified": False,
            })

        suppressed_candidates = []
        for x, y, bw, bh, score, reason in suppressed_boxes:
            conf = min(0.95, max(0.60, round(score / 100.0, 3)))
            suppressed_candidates.append({
                "box_x": x,
                "box_y": y,
                "box_w": bw,
                "box_h": bh,
                "confidence": conf,
                "suppression_reason": reason,
                "category": "Structural edge candidate",
                "is_suppressed": True,
                "model_name": "Glyph-Geometry-Gate",
                "ocr_verified": False,
            })

        return detected_regions, suppressed_candidates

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
    Unified Text Detection Engine coordinating RapidOCR neural recognition,
    EasyOCR fallback, and local glyph-geometry gate.
    """

    def __init__(self):
        self.rapidocr_adapter = RapidOCRAdapter()
        self.easyocr_adapter = EasyOCRAdapter()
        self.glyph_detector = GlyphGeometryDetector()
        self._cache_path = Path("data") / "ocr_cache.json"
        self._ocr_cache = self._load_ocr_cache()

    def _load_ocr_cache(self) -> Dict[str, Any]:
        global _SHARED_OCR_CACHE, _SHARED_OCR_CACHE_SIG
        if self._cache_path.exists():
            st = self._cache_path.stat()
            sig = (True, int(st.st_mtime_ns), int(st.st_size))
            if _SHARED_OCR_CACHE is not None and _SHARED_OCR_CACHE_SIG == sig:
                return _SHARED_OCR_CACHE
            try:
                data = json.loads(self._cache_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    _SHARED_OCR_CACHE = data
                    _SHARED_OCR_CACHE_SIG = sig
                    return _SHARED_OCR_CACHE
            except Exception:
                pass
        _SHARED_OCR_CACHE = {}
        _SHARED_OCR_CACHE_SIG = (False, 0, 0)
        return _SHARED_OCR_CACHE

    def _save_ocr_cache(self):
        global _SHARED_OCR_CACHE, _SHARED_OCR_CACHE_SIG
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(self._ocr_cache)
            tmp_path = self._cache_path.with_suffix(".tmp")
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(payload)
            for attempt in range(4):
                try:
                    os.replace(str(tmp_path), str(self._cache_path))
                    break
                except OSError:
                    if attempt == 3:
                        with open(self._cache_path, "w", encoding="utf-8") as f:
                            f.write(payload)
                        try:
                            tmp_path.unlink(missing_ok=True)
                        except Exception:
                            pass
                    else:
                        time.sleep(0.03)
            st = self._cache_path.stat()
            _SHARED_OCR_CACHE = self._ocr_cache
            _SHARED_OCR_CACHE_SIG = (True, int(st.st_mtime_ns), int(st.st_size))
        except Exception as e:
            logger.warning("Failed to persist OCR cache: %s", e)

    @staticmethod
    def _compute_image_sha256(image_input: Any, img_bgr: np.ndarray) -> str:
        h = hashlib.sha256()
        if isinstance(image_input, (str, Path)) and os.path.exists(str(image_input)):
            with open(str(image_input), "rb") as f:
                while chunk := f.read(65536):
                    h.update(chunk)
        else:
            h.update(str(img_bgr.shape).encode("utf-8"))
            h.update(img_bgr.tobytes())
        return h.hexdigest()

    def get_engine_info(self) -> Dict[str, Any]:
        rapid_avail, rapid_msg = self.rapidocr_adapter.check_availability()
        easy_avail, easy_msg = self.easyocr_adapter.check_availability()
        return {
            "name": "TextDetectionEngine",
            "rapidocr_available": rapid_avail,
            "rapidocr_status": rapid_msg,
            "easyocr_available": easy_avail,
            "easyocr_status": easy_msg,
            "glyph_geometry_active": True,
        }

    def get_engine_status(self) -> Dict[str, Any]:
        """Compatibility alias for UI toolbars querying text engine backends."""
        info = self.get_engine_info()
        rapid_avail = info["rapidocr_available"]
        easy_avail = info["easyocr_available"]
        active_mode = (
            "RapidOCR + CV Gate"
            if rapid_avail
            else ("EasyOCR (Neural)" if easy_avail else "OpenCV (Computer Vision)")
        )
        return {
            **info,
            "opencv_available": True,
            "opencv_version": cv2.__version__,
            "active_mode": active_mode,
        }

    def detect_text(self, image_input: Any, asset_meta: Optional[Dict[str, Any]] = None, skip_secondary: bool = False) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], str, str]:
        """
        Main interface to detect candidate text regions and structural suppressed candidates.
        Returns: (candidate_regions, suppressed_candidates, model_name, model_version)
        """
        if isinstance(image_input, (str, Path)):
            img_path = str(image_input)
            img_bgr = cv2.imread(img_path)
        elif isinstance(image_input, np.ndarray):
            img_bgr = image_input
        elif isinstance(image_input, Image.Image):
            img_bgr = cv2.cvtColor(np.array(image_input), cv2.COLOR_RGB2BGR)
        else:
            return [], [], "None", "0.0"

        if img_bgr is None or img_bgr.size == 0:
            return [], [], "None", "0.0"

        h, w = img_bgr.shape[:2]
        ocr_regions: List[Dict[str, Any]] = []
        active_model = "Glyph-Geometry-Gate"
        active_version = "3.0.0"

        # 1. Primary Neural OCR: RapidOCR (Fast ONNX Runtime, safely cached per exact image SHA-256)
        rapid_avail, _ = self.rapidocr_adapter.check_availability()
        if rapid_avail:
            img_sha = self._compute_image_sha256(image_input, img_bgr)
            cache_key = f"RapidOCR:1.4.4:{img_sha}"
            cached_res = self._ocr_cache.get(cache_key)
            if cached_res is not None:
                active_model = "RapidOCR"
                active_version = "1.4.4"
                res = cached_res
            else:
                reader = self.rapidocr_adapter.get_reader()
                res = None
                if reader:
                    try:
                        res, _ = reader(img_bgr)
                        serializable = [
                            [
                                [[float(pt[0]), float(pt[1])] for pt in item[0]],
                                str(item[1]),
                                float(item[2]),
                            ]
                            for item in (res or [])
                        ]
                        self._ocr_cache[cache_key] = serializable
                        self._save_ocr_cache()
                        res = serializable
                    except Exception as e:
                        logger.warning("RapidOCR run failed: %s, falling back to secondary adapters", e)
                        res = None

            if res:
                active_model = "RapidOCR"
                active_version = "1.4.4"
                for item in res:
                    pts, text, conf = item[0], str(item[1]).strip(), float(item[2])
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    bx = max(0, int(min(xs)))
                    by = max(0, int(min(ys)))
                    bw = min(w - bx, int(max(xs) - bx))
                    bh = min(h - by, int(max(ys) - by))
                    if bw >= 10 and bh >= 10 and conf >= 0.50:
                        plausible, p_reason = check_ocr_plausibility(text, conf, bw, bh, near_machine_edge=False)
                        ocr_regions.append({
                            "box_x": bx,
                            "box_y": by,
                            "box_w": bw,
                            "box_h": bh,
                            "recognized_text": text if plausible else f"[Glyph Candidate - Failed Plausibility: {text}]",
                            "raw_ocr_text": text,
                            "confidence": round(conf, 3),
                            "category": "Vehicle labels" if by > h * 0.3 else "Alphabetic text",
                            "is_watermark_candidate": 0,
                            "model_name": "RapidOCR",
                            "ocr_verified": bool(plausible),
                            "is_glyph_only": not plausible,
                            "plausibility_reason": p_reason,
                        })

        if skip_secondary:
            return list(ocr_regions), [], active_model, active_version

        # 2. Secondary Neural OCR Fallback: EasyOCR (if RapidOCR produced no results)
        if not ocr_regions:
            easy_avail, _ = self.easyocr_adapter.check_availability()
            if easy_avail:
                easy_reader = self.easyocr_adapter.get_reader()
                if easy_reader:
                    try:
                        res = easy_reader.readtext(img_bgr)
                        if res:
                            active_model = "EasyOCR"
                            active_version = "1.7.0"
                            for bbox, text, conf in res:
                                cleaned = str(text).strip()
                                if len(cleaned) >= 3 and conf >= 0.50:
                                    bx = max(0, int(bbox[0][0]))
                                    by = max(0, int(bbox[0][1]))
                                    bw = min(w - bx, int(bbox[2][0] - bx))
                                    bh = min(h - by, int(bbox[2][1] - by))
                                    if bw >= 10 and bh >= 10:
                                        plausible, p_reason = check_ocr_plausibility(cleaned, float(conf), bw, bh, near_machine_edge=False)
                                        ocr_regions.append({
                                            "box_x": bx,
                                            "box_y": by,
                                            "box_w": bw,
                                            "box_h": bh,
                                            "recognized_text": cleaned if plausible else f"[Glyph Candidate - Failed Plausibility: {cleaned}]",
                                            "raw_ocr_text": cleaned,
                                            "confidence": round(float(conf), 3),
                                            "category": "Vehicle labels" if by > h * 0.3 else "Alphabetic text",
                                            "is_watermark_candidate": 0,
                                            "model_name": "EasyOCR",
                                            "ocr_verified": bool(plausible),
                                            "is_glyph_only": not plausible,
                                            "plausibility_reason": p_reason,
                                        })
                    except Exception as e:
                        logger.warning("EasyOCR run failed: %s", e)

        # 3. Local Glyph Geometry Gate (checks candidate regions and machine edge suppression)
        glyph_candidates, suppressed = self.glyph_detector.detect(img_bgr, asset_meta)

        # Merge / identify glyph-only candidates (unverified by neural OCR)
        all_candidates: List[Dict[str, Any]] = list(ocr_regions)
        for gc in glyph_candidates:
            gx, gy, gw, gh = gc["box_x"], gc["box_y"], gc["box_w"], gc["box_h"]
            # Check overlap with any OCR-confirmed box
            overlaps_ocr = False
            for oc in ocr_regions:
                ox, oy, ow, oh = oc["box_x"], oc["box_y"], oc["box_w"], oc["box_h"]
                inter_w = max(0, min(gx + gw, ox + ow) - max(gx, ox))
                inter_h = max(0, min(gy + gh, oy + oh) - max(gy, oy))
                if (inter_w * inter_h) > 0.20 * min(gw * gh, ow * oh):
                    overlaps_ocr = True
                    break
            if not overlaps_ocr:
                # Candidate with no OCR reading -> glyph-only candidate
                gc["ocr_verified"] = False
                gc["is_glyph_only"] = True
                gc["recognized_text"] = "[Glyph Candidate - Unverified by OCR]"
                all_candidates.append(gc)

        return all_candidates, suppressed, active_model, active_version

    def process_and_save_asset(
        self, asset: Dict[str, Any], method: str = "auto"
    ) -> Tuple[bool, int, List[Dict[str, Any]]]:
        """Run text detection for UI workers/inspectors and persist results to SQLite."""
        asset_id = asset["id"]
        img_path = asset.get("current_path") or asset.get("original_path") or ""
        try:
            regions, _, model_name, model_ver = self.detect_text(img_path, asset_meta=asset)
            db.save_text_detection_result(
                asset_id=asset_id,
                regions=regions,
                model_name=model_name,
                model_version=model_ver,
                status="success",
            )
            return True, len(regions), regions
        except Exception as e:
            logger.error("Failed text detection processing for asset #%s: %s", asset_id, e)
            return False, 0, []


# Global singleton engine instance
text_engine = TextDetectionEngine()

