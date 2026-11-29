"""
Deduplication Processor (Step 1 Processor Architecture)
Detects exact SHA-256 duplicates and visual perceptual dHash near-duplicates.
"""

from pathlib import Path
from typing import Any, Dict, Optional

import cv2
from core.asset_validator import AssetValidator
from core.auto_check_engine import compute_dhash, hamming_distance
from core.database import db
from core.processors.base import BaseProcessor, ProcessorResult, compute_file_sha256


class DedupeProcessor(BaseProcessor):
    """Evaluates integrity and identifies exact and perceptual duplicates."""

    name = "dedupe"
    display_name = "Integrity & Deduplication"
    description = "Flags corrupted files and groups exact SHA-256 and near-duplicate dHash images."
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
        file_path_str = asset.get("current_path") or asset.get("original_path") or ""
        file_path = Path(file_path_str)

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

        # Check existing duplicates in database
        duplicate_of_id = None
        dup_type = ""
        master_filename = ""

        with db.get_connection() as conn:
            cursor = conn.cursor()
            # 1. Exact SHA check
            cursor.execute("SELECT id, filename FROM assets WHERE file_hash = ? AND id != ? LIMIT 1;", (sha, asset_id or -1))
            row_exact = cursor.fetchone()
            if row_exact:
                duplicate_of_id = row_exact["id"]
                dup_type = "exact_sha256"
                master_filename = row_exact["filename"]
            else:
                # 2. Perceptual dHash check
                cursor.execute("SELECT id, filename, perceptual_hash FROM assets WHERE perceptual_hash IS NOT NULL AND id != ?;", (asset_id or -1,))
                for row_p in cursor.fetchall():
                    ex_hash = row_p["perceptual_hash"]
                    if ex_hash and hamming_distance(dhash, ex_hash) <= cfg["dhash_threshold"]:
                        duplicate_of_id = row_p["id"]
                        dup_type = "near_perceptual"
                        master_filename = row_p["filename"]
                        break

        if duplicate_of_id:
            label = "Exact duplicate" if dup_type == "exact_sha256" else "Perceptual near-duplicate"
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"{label} of master '{master_filename}' (#{duplicate_of_id})",
                confidence=95.0 if dup_type == "exact_sha256" else 85.0,
                warnings=[f"Identified as duplicate of asset #{duplicate_of_id}"],
                recommended_verdict="REJECTED",
                metadata={"duplicate_of_id": duplicate_of_id, "duplicate_type": dup_type, "sha256": sha, "dhash": dhash},
            )

        return ProcessorResult(
            processor_name=self.name,
            output_path=None,
            what_changed="Unique asset verified (integrity OK, no duplicates)",
            confidence=100.0,
            recommended_verdict="GAME_READY",
            metadata={"sha256": sha, "dhash": dhash},
        )
