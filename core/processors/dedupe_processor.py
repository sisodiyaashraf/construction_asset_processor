"""
Deduplication Processor (Step 1 Processor Architecture)
Detects exact SHA-256 duplicates and visual perceptual dHash near-duplicates.
Auto-rejects ONLY exact SHA-256 duplicates.
Near-duplicates (dHash <= 6) route to NEEDS_REVIEW as a review pair with suggested master.
"""

from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np
from core.auto_check_engine import compute_dhash, hamming_distance
from core.database import db
from core.processors.base import BaseProcessor, ProcessorResult, compute_file_sha256, get_current_input


def is_better_master(cur: Dict[str, Any], other: Dict[str, Any]) -> bool:
    """
    Determines if 'cur' is a better master candidate than 'other'.
    Priority:
    1. Higher resolution (width * height)
    2. Cleaner filename (without ' (1)', ' (2)', 'copy', etc.)
    3. Larger file size (more detail / uncompressed)
    4. Deterministic tie-breaker: lower ID
    """
    cur_res = (cur.get("width") or 0) * (cur.get("height") or 0)
    oth_res = (other.get("width") or 0) * (other.get("height") or 0)
    if cur_res != oth_res:
        return cur_res > oth_res

    def has_dup_suffix(name: str) -> bool:
        n = (name or "").lower()
        return " (" in n or "_copy" in n or " - copy" in n

    cur_has_suf = has_dup_suffix(cur.get("filename", ""))
    oth_has_suf = has_dup_suffix(other.get("filename", ""))
    if cur_has_suf != oth_has_suf:
        return not cur_has_suf  # Clean name is preferred

    cur_size = cur.get("file_size") or 0
    oth_size = other.get("file_size") or 0
    if cur_size != oth_size:
        return cur_size > oth_size

    # Tie-breaker: lower asset ID
    return (cur.get("id") or 999999) < (other.get("id") or 999999)


class DedupeProcessor(BaseProcessor):
    """Evaluates integrity and identifies exact and perceptual duplicates."""

    name = "dedupe"
    display_name = "Integrity & Deduplication"
    description = "Auto-rejects exact SHA duplicates. Routes near-duplicates to Possible Duplicate review pairs."
    default_settings = {
        "dhash_threshold": 6,       # Hamming distance <= 6 is considered a near-duplicate (>90% similar)
        "verify_integrity": True,
    }

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to all cataloged assets."""
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        asset_id = asset.get("id")
        file_path = get_current_input(asset)

        if not file_path.exists():
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed="File not found on disk",
                confidence=0.0,
                warnings=["File missing from catalog path"],
                recommended_verdict="REJECTED",
                success=False,
                error_message="File does not exist",
            )

        # Integrity check: verify image readability
        img = cv2.imread(str(file_path), cv2.IMREAD_UNCHANGED)
        if img is None:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed="Corrupted image file header",
                confidence=10.0,
                warnings=["Image cannot be decoded by image reader"],
                recommended_verdict="REJECTED",
                success=False,
            )

        # Compute SHA-256
        sha = compute_file_sha256(file_path)

        # Compute dHash
        if len(img.shape) >= 3 and img.shape[2] >= 3:
            gray = cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY)
        else:
            gray = img if len(img.shape) == 2 else img[:, :, 0]
        dhash = compute_dhash(gray)

        h, w = img.shape[:2]
        file_size = file_path.stat().st_size
        filename = file_path.name

        cur_info = {
            "id": asset_id,
            "filename": filename,
            "width": w,
            "height": h,
            "file_size": file_size,
            "path": str(file_path),
        }

        # Check existing duplicates in database
        duplicate_candidates = []

        with db.get_connection() as conn:
            cursor = conn.cursor()
            # 1. Exact SHA check
            cursor.execute(
                "SELECT id, filename, width, height, file_size, original_path, current_path FROM assets WHERE file_hash = ? AND id != ?;",
                (sha, asset_id or -1)
            )
            for row in cursor.fetchall():
                r_dict = dict(row)
                r_dict["path"] = r_dict.get("current_path") or r_dict.get("original_path") or ""
                duplicate_candidates.append((r_dict, "exact_sha256", 0))

            # 2. Perceptual dHash check
            cursor.execute(
                "SELECT id, filename, width, height, file_size, original_path, current_path, perceptual_hash FROM assets WHERE perceptual_hash IS NOT NULL AND id != ?;",
                (asset_id or -1,)
            )
            for row in cursor.fetchall():
                ex_hash = row["perceptual_hash"]
                if ex_hash:
                    dist = hamming_distance(dhash, ex_hash)
                    if dist <= cfg["dhash_threshold"]:
                        r_dict = dict(row)
                        r_dict["path"] = r_dict.get("current_path") or r_dict.get("original_path") or ""
                        duplicate_candidates.append((r_dict, "near_perceptual", dist))

        if duplicate_candidates:
            # Check if any candidate is superior to cur_info
            superior_candidate = None
            dup_type = ""
            best_dist = 0
            for cand, dtype, dist in duplicate_candidates:
                if is_better_master(cand, cur_info):
                    if superior_candidate is None or is_better_master(cand, superior_candidate):
                        superior_candidate = cand
                        dup_type = dtype
                        best_dist = dist

            if superior_candidate:
                master_id = superior_candidate["id"]
                master_fn = superior_candidate["filename"]
                master_path = superior_candidate.get("path")

                # Generate side-by-side review pair crop in reports/validation/
                if master_path and Path(master_path).exists():
                    val_dir = Path("reports") / "validation"
                    val_dir.mkdir(parents=True, exist_ok=True)
                    m_img = cv2.imread(str(master_path))
                    c_img = cv2.imread(str(file_path))
                    if m_img is not None and c_img is not None:
                        # Resize to common height for comparison
                        target_h = 360
                        m_w = int(m_img.shape[1] * (target_h / float(m_img.shape[0])))
                        c_w = int(c_img.shape[1] * (target_h / float(c_img.shape[0])))
                        m_res = cv2.resize(m_img, (m_w, target_h))
                        c_res = cv2.resize(c_img, (c_w, target_h))
                        sep = np.zeros((target_h, 4, 3), dtype=np.uint8)
                        sep[:, :] = [0, 165, 255]
                        pair_img = np.hstack([m_res, sep, c_res])
                        pair_file = val_dir / f"dup_pair_{asset_id}_vs_master_{master_id}.png"
                        cv2.imwrite(str(pair_file), pair_img)

                # EXACT SHA DUPLICATE: Auto-Reject
                if dup_type == "exact_sha256":
                    return ProcessorResult(
                        processor_name=self.name,
                        output_path=None,
                        what_changed=f"Exact byte-for-byte SHA duplicate of master '{master_fn}' (#{master_id})",
                        confidence=30.0,
                        warnings=[f"Exact duplicate of asset #{master_id}; auto-rejected"],
                        recommended_verdict="REJECTED",
                        metadata={"duplicate_of_id": master_id, "duplicate_type": dup_type, "sha256": sha},
                    )
                else:
                    # NEAR DUPLICATE (dHash <= 6): Route to NEEDS_REVIEW with suggested master pre-selected
                    # Active risk flag: near duplicate confidence capped strictly <= 80% (derived from dHash distance)
                    near_dup_conf = round(max(55.0, min(80.0, 78.0 - best_dist * 2.5)), 1)
                    return ProcessorResult(
                        processor_name=self.name,
                        output_path=None,
                        what_changed=f"Possible near-duplicate of master '{master_fn}' (#{master_id}, dHash dist: {best_dist}); review pair generated",
                        confidence=near_dup_conf,
                        warnings=[f"Possible near-duplicate of asset #{master_id}; routed to review pair with suggested master"],
                        recommended_verdict="DUPLICATE_REVIEW",
                        metadata={
                            "duplicate_of_id": master_id,
                            "duplicate_type": dup_type,
                            "suggested_master": master_fn,
                            "dhash_distance": best_dist,
                            "review_pair_path": str(val_dir / f"dup_pair_{asset_id}_vs_master_{master_id}.png"),
                            "active_risk_flag": "near_duplicate",
                        },
                    )
            else:
                # Current asset is the designated MASTER!
                dup_ids = [c["id"] for c, _, _ in duplicate_candidates]
                master_conf = round(min(98.0, max(90.0, 93.0 + min(4.0, (w * h) / (1024.0 * 1024.0) * 2.0))), 1)
                return ProcessorResult(
                    processor_name=self.name,
                    output_path=None,
                    what_changed=f"Designated master of duplicate group (duplicates: #{', #'.join(map(str, dup_ids))})",
                    confidence=master_conf,
                    recommended_verdict="GAME_READY",
                    metadata={"is_master": True, "duplicate_ids": dup_ids, "sha256": sha, "dhash": dhash},
                )

        unique_conf = round(min(99.0, max(92.0, 95.0 + min(4.0, (w * h) / (1024.0 * 1024.0) * 2.0))), 1)
        return ProcessorResult(
            processor_name=self.name,
            output_path=None,
            what_changed="Unique asset verified (integrity OK, no duplicates)",
            confidence=unique_conf,
            recommended_verdict="GAME_READY",
            metadata={"sha256": sha, "dhash": dhash},
        )
