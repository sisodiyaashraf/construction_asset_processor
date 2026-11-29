"""
Auto Check Engine & Background Worker (Step 2)
Performs all-in-one non-destructive automated inspection across the asset collection:
- SHA-256 exact duplicates and perceptual dHash near-duplicates
- Image quality: blur (Laplacian variance), resolution bounds, aspect ratio
- Background & transparency verification (actual alpha vs opaque/white background)
- Composition detection (single object vs multiple objects vs sprite sheet)
- Fast classification (vehicle, excavator part, tool, environment, UI, other)
- Text and watermark candidate detection
- Plain-language verdict derivation: KEEP, NEEDS FIX, or REJECT
"""

import hashlib
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image
from PySide6.QtCore import QMutex, QMutexLocker, QThread, Signal, QWaitCondition

from core.database import db

logger = logging.getLogger(__name__)


def compute_dhash(img_gray: np.ndarray, hash_size: int = 8) -> str:
    """Compute 64-bit difference hash (dHash) from grayscale image."""
    resized = cv2.resize(img_gray, (hash_size + 1, hash_size), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    return "".join(f"{val:02x}" for val in np.packbits(diff))


def hamming_distance(hex1: str, hex2: str) -> int:
    """Compute bitwise Hamming distance between two hex hash strings."""
    try:
        val1 = int(hex1, 16)
        val2 = int(hex2, 16)
        return bin(val1 ^ val2).count("1")
    except Exception:
        return 64


class AutoCheckEngine:
    """Core evaluation engine deriving KEEP, NEEDS FIX, and REJECT verdicts."""

    def __init__(self):
        self._sha_registry: Dict[str, int] = {}    # sha256 -> first_asset_id
        self._dhash_registry: Dict[str, int] = {}  # dhash -> first_asset_id
        self._id_to_filename: Dict[int, str] = {}

    def reset_registries(self):
        """Reset duplicate registries for fresh collection scan."""
        self._sha_registry.clear()
        self._dhash_registry.clear()
        self._id_to_filename.clear()

    def analyze_asset(self, asset: Dict[str, Any]) -> Dict[str, Any]:
        """Perform comprehensive inspection on a single asset."""
        asset_id = asset["id"]
        filename = asset.get("filename", "")

        # Resume awareness: if asset already has a processed transparent copy on disk, evaluate it!
        proc_path = asset.get("processed_path")
        if proc_path and Path(proc_path).exists():
            file_path = Path(proc_path)
            already_processed_bg = True
        else:
            file_path = Path(asset.get("current_path") or asset.get("original_path") or "")
            already_processed_bg = False

        reasons: List[str] = []
        quality_issues: List[str] = []
        suggested_fix = ""
        verdict = "KEEP"
        duplicate_of_id = None
        duplicate_type = ""
        blur_score = 100.0

        if not file_path.exists():
            return {
                "asset_id": asset_id,
                "verdict": "REJECT",
                "reasons": "File missing on disk",
                "suggested_fix": "",
                "duplicate_of_id": None,
                "duplicate_type": "",
                "quality_blur_score": 0.0,
                "quality_issues": "File missing",
                "main_category": "other",
                "composition_type": "unknown",
            }

        # 1. Exact SHA-256 duplicate detection
        sha = asset.get("file_hash")
        if not sha:
            hasher = hashlib.sha256()
            with open(file_path, "rb") as f:
                while chunk := f.read(65536):
                    hasher.update(chunk)
            sha = hasher.hexdigest()

        if sha in self._sha_registry:
            master_id = self._sha_registry[sha]
            master_name = self._id_to_filename.get(master_id, f"asset #{master_id}")
            duplicate_of_id = master_id
            duplicate_type = "exact_sha256"
            reasons.append(f"Exact duplicate of {master_name}")
            verdict = "REJECT"
        else:
            self._sha_registry[sha] = asset_id
            self._id_to_filename[asset_id] = filename

        # 2. Image loading and OpenCV analysis
        cv_img = cv2.imread(str(file_path), cv2.IMREAD_UNCHANGED)
        if cv_img is None:
            return {
                "asset_id": asset_id,
                "verdict": "REJECT",
                "reasons": "Corrupted or unreadable image",
                "suggested_fix": "",
                "duplicate_of_id": None,
                "duplicate_type": "",
                "quality_blur_score": 0.0,
                "quality_issues": "Corrupted header",
                "main_category": "other",
                "composition_type": "unknown",
            }

        h, w = cv_img.shape[:2]
        channels = 1 if len(cv_img.shape) == 2 else cv_img.shape[2]

        # Resolution checks
        if w < 48 or h < 48:
            quality_issues.append(f"Resolution too small ({w}x{h})")
            reasons.append("Image resolution too small (<48px)")
            if verdict != "REJECT":
                verdict = "REJECT"

        # Grayscale for blur & dHash
        if channels >= 3:
            gray = cv2.cvtColor(cv_img[:, :, :3], cv2.COLOR_BGR2GRAY)
        else:
            gray = cv_img.copy()

        # Blur score (Laplacian variance)
        blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        if blur_score < 20.0 and (w >= 100 and h >= 100):
            quality_issues.append(f"Blurry (score {blur_score:.1f})")
            reasons.append(f"Image is blurry (sharpness: {blur_score:.1f})")
            if verdict != "REJECT":
                verdict = "REJECT"

        # Perceptual dHash near-duplicate check
        dhash = compute_dhash(gray)
        if duplicate_of_id is None:
            for existing_hash, existing_id in self._dhash_registry.items():
                dist = hamming_distance(dhash, existing_hash)
                if dist <= 6:  # > 90% visual similarity
                    duplicate_of_id = existing_id
                    duplicate_type = "near_perceptual"
                    master_name = self._id_to_filename.get(existing_id, f"asset #{existing_id}")
                    reasons.append(f"Near-duplicate (similarity ~{100 - int(dist*1.5)}%) of {master_name}")
                    verdict = "REJECT"
                    break
            if duplicate_of_id is None:
                self._dhash_registry[dhash] = asset_id

        # 3. Transparency & Solid Background Detection
        has_real_transparency = False
        solid_bg_detected = False

        if channels == 4:
            alpha = cv_img[:, :, 3]
            transparent_pixel_count = int(np.sum(alpha < 240))
            total_pixels = h * w
            if transparent_pixel_count > total_pixels * 0.05:
                has_real_transparency = True

        if not has_real_transparency:
            # Check corners for solid/white color
            bgr = cv_img[:, :, :3]
            corner_samples = [
                bgr[0:15, 0:15],
                bgr[0:15, max(0, w-15):w],
                bgr[max(0, h-15):h, 0:15],
                bgr[max(0, h-15):h, max(0, w-15):w],
            ]
            corner_means = [np.mean(c, axis=(0, 1)) for c in corner_samples if c.size > 0]
            if corner_means:
                avg_corner = np.mean(corner_means, axis=0)  # B, G, R
                # If corners are near-white (all channels > 230) or uniform solid
                if np.all(avg_corner > 225):
                    solid_bg_detected = True
                    reasons.append("Solid white background -> remove background")
                elif np.std(avg_corner) < 15:
                    solid_bg_detected = True
                    reasons.append("Solid colored background -> remove background")

        # 4. Composition & Multi-object Detection
        thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, 3)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        significant_contours = [
            cnt for cnt in contours
            if cv2.contourArea(cnt) > (w * h * 0.015)
        ]
        comp_count = len(significant_contours)

        aspect_ratio = float(w) / float(max(1, h))
        if comp_count >= 3:
            composition = "multiple_objects"
            reasons.append(f"Contains {comp_count} separate objects -> split collection")
        elif aspect_ratio >= 2.8 and comp_count >= 2:
            composition = "sprite_sheet"
            reasons.append("Sprite sheet detected -> split/prep")
        else:
            composition = "single_object"

        # 5. Classification Category
        fn_lower = filename.lower()
        if any(k in fn_lower for k in ["boom", "arm", "bucket", "cab", "track", "counterweight", "cylinder", "hydraulic"]):
            category = "excavator_part"
        elif any(k in fn_lower for k in ["excavator", "truck", "dumper", "crane", "bulldozer", "roller", "mixer", "loader", "tractor"]):
            category = "vehicle"
        elif any(k in fn_lower for k in ["wrench", "hammer", "drill", "shovel", "cone", "barrier", "helmet", "tool"]):
            category = "tool"
        elif any(k in fn_lower for k in ["rock", "soil", "dirt", "ground", "terrain", "road", "scene", "landscape"]):
            category = "environment"
        elif any(k in fn_lower for k in ["icon", "button", "ui", "badge", "frame"]):
            category = "ui"
        else:
            category = "other"

        # 6. Text & Watermark Flags
        text_detected = False
        watermark_detected = False

        # Corner watermark check
        margin_h, margin_w = int(h * 0.15), int(w * 0.15)
        bottom_right = gray[max(0, h - margin_h):h, max(0, w - margin_w):w]
        if bottom_right.size > 0:
            edges = cv2.Canny(bottom_right, 50, 150)
            if np.sum(edges > 0) > (bottom_right.size * 0.12):
                watermark_detected = True
                reasons.append("Watermark / signature candidate detected -> regenerate or replace")

        if any(k in fn_lower for k in ["watermark", "sample", "preview", "stock", "shutterstock", "getty"]):
            watermark_detected = True
            reasons.append("Watermark attribution keyword in filename")

        # 7. Final Verdict Derivation
        if verdict != "REJECT":
            if watermark_detected:
                verdict = "NEEDS_FIX"
                suggested_fix = "regenerate_prompt"
            elif composition in ("multiple_objects", "sprite_sheet"):
                verdict = "NEEDS_FIX"
                suggested_fix = "split_collection"
            elif solid_bg_detected or not has_real_transparency:
                verdict = "NEEDS_FIX"
                suggested_fix = "remove_background"
            elif text_detected:
                verdict = "NEEDS_FIX"
                suggested_fix = "regenerate_prompt"
            else:
                verdict = "KEEP"
                reasons.append("Clean single usable asset with transparent background")

        return {
            "asset_id": asset_id,
            "verdict": verdict,
            "reasons": "; ".join(reasons) if reasons else "Clean asset",
            "suggested_fix": suggested_fix,
            "perceptual_hash": dhash,
            "duplicate_of_id": duplicate_of_id,
            "duplicate_type": duplicate_type,
            "quality_blur_score": blur_score,
            "quality_issues": "; ".join(quality_issues),
            "main_category": category,
            "composition_type": composition,
        }


class AutoCheckWorker(QThread):
    """Background worker scanning imported assets with Pause, Resume, and Cancel."""

    progress = Signal(int, int, str, str)  # current, total, filename, verdict
    item_checked = Signal(dict)
    finished = Signal(dict)
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = AutoCheckEngine()
        self._mutex = QMutex()
        self._wait_condition = QWaitCondition()
        self._is_paused = False
        self._is_cancelled = False

    def pause(self):
        """Pause worker thread."""
        with QMutexLocker(self._mutex):
            self._is_paused = True

    def resume(self):
        """Resume paused worker thread."""
        with QMutexLocker(self._mutex):
            self._is_paused = False
            self._wait_condition.wakeAll()

    def cancel(self):
        """Cancel worker thread."""
        with QMutexLocker(self._mutex):
            self._is_cancelled = True
            self._is_paused = False
            self._wait_condition.wakeAll()

    def run(self):
        """Execute automated checks across all database assets."""
        try:
            self.engine.reset_registries()

            with db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, original_path, current_path, processed_path, filename, file_size, file_hash,
                           width, height, has_transparency, alpha_detected
                    FROM assets
                    ORDER BY id ASC;
                """)
                assets = [dict(r) for r in cursor.fetchall()]

            total = len(assets)
            if total == 0:
                self.finished.emit({"total": 0, "keep": 0, "needs_fix": 0, "reject": 0})
                return

            keep_count = 0
            fix_count = 0
            reject_count = 0

            for idx, asset in enumerate(assets):
                # Check pause / cancel state
                with QMutexLocker(self._mutex):
                    if self._is_cancelled:
                        logger.info("Auto Check cancelled by user at asset %d/%d", idx, total)
                        break
                    while self._is_paused:
                        self._wait_condition.wait(self._mutex)
                    if self._is_cancelled:
                        break

                # Run engine inspection
                res = self.engine.analyze_asset(asset)

                # Persist to database
                db.update_asset_filter_result(
                    asset_id=res["asset_id"],
                    verdict=res["verdict"],
                    reasons=res["reasons"],
                    suggested_fix=res["suggested_fix"],
                    perceptual_hash=res.get("perceptual_hash"),
                    duplicate_of_id=res.get("duplicate_of_id"),
                    duplicate_type=res.get("duplicate_type", ""),
                    quality_blur_score=res.get("quality_blur_score"),
                    quality_issues=res.get("quality_issues", ""),
                    main_category=res.get("main_category", ""),
                    composition_type=res.get("composition_type", ""),
                )

                if res["verdict"] == "KEEP":
                    keep_count += 1
                elif res["verdict"] == "NEEDS_FIX":
                    fix_count += 1
                elif res["verdict"] == "REJECT":
                    reject_count += 1

                self.progress.emit(idx + 1, total, asset["filename"], res["verdict"])
                self.item_checked.emit(res)

            summary = {
                "total": total,
                "keep": keep_count,
                "needs_fix": fix_count,
                "reject": reject_count,
            }
            self.finished.emit(summary)

        except Exception as e:
            logger.error(f"Error in AutoCheckWorker: {e}", exc_info=True)
            self.error.emit(str(e))
