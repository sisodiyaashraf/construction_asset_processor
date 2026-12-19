import sys
import os
import json
import subprocess
import importlib.metadata
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.abspath("."))
import cv2
import numpy as np
import PySide6
import onnxruntime
import skimage

from core.pipeline_engine import PipelineProfile
from core.processors.classification_processor import CLASSIFIER_VERSION
from core.processors.splitter_processor import SPLITTER_VERSION
from core.processors.text_processor import TextProcessor
from core.processors.watermark_processor import WatermarkProcessor
from core.processors.dedupe_processor import DedupeProcessor
from core.watermark_engine import (
    ALPHA_SAFE_LIMIT,
    ENGINE_VERSION,
    SPARKLE_NCC_THRESHOLD_BOTTOM,
    SPARKLE_NCC_THRESHOLD_CANONICAL,
    SPARKLE_NCC_THRESHOLD_NON_BR,
)

def main():
    tp = TextProcessor()
    wp = WatermarkProcessor()
    dp = DedupeProcessor()
    profile = PipelineProfile.get_preset("Balanced")

    try:
        git_hash = subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip()
        git_branch = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"]).decode().strip()
    except Exception:
        git_hash = "unknown"
        git_branch = "unknown"

    try:
        rapid_ver = importlib.metadata.version("rapidocr-onnxruntime")
    except Exception:
        rapid_ver = "1.4.4"

    snapshot = {
        "timestamp": datetime.now().astimezone().isoformat(),
        "tag_target": "pre-fresh-test-v4",
        "git": {
            "branch": git_branch,
            "head_commit": git_hash,
        },
        "python_environment": {
            "python_version": sys.version,
            "python_executable": sys.executable,
            "packages": {
                "PySide6": PySide6.__version__,
                "opencv-python": cv2.__version__,
                "numpy": np.__version__,
                "scikit-image": skimage.__version__,
                "onnxruntime": onnxruntime.__version__,
                "rapidocr-onnxruntime": rapid_ver,
            }
        },
        "pipeline_configuration": {
            "profile_name": profile.name,
            "scene_text_policy_default": profile.scene_text_policy,
            "disabled_steps_default": profile.disabled_steps,
            "step_settings": profile.step_settings,
            "classifier_version": CLASSIFIER_VERSION,
            "splitter_version": SPLITTER_VERSION,
            "watermark_engine_version": ENGINE_VERSION,
        },
        "processor_thresholds": {
            "dedupe": {
                "content_ssim_duplicate_threshold": 0.88,
                "dhash_threshold": 6,
                "comparison_size": [256, 256],
            },
            "text_processor": {
                "max_text_area_ratio": tp.default_settings.get("max_text_area_ratio", 0.05),
                "min_alnum_count": 3,
                "min_alnum_ratio": 0.70,
                "require_ascii_no_fullwidth": True,
                "box_height_range": [12, 110],
                "min_ocr_confidence": 0.50,
                "min_ocr_confidence_near_edge": 0.80,
                "edge_crossing_pixel_cap": 14,
                "easyocr_plausibility_checked": True,
                "scene_text_policy": tp.default_settings.get("scene_text_policy", "needs_review"),
                "protected_categories": ["environment", "background_scene", "sprite_sheet", "ui"],
            },
            "watermark_processor": {
                "gemini_sparkle_detector_active": True,
                "generic_watermark_opt_in_default": wp.default_settings.get("enable_generic_watermark", False),
                "sparkle_ncc_threshold_canonical_br": SPARKLE_NCC_THRESHOLD_CANONICAL,
                "sparkle_ncc_threshold_br_masked": SPARKLE_NCC_THRESHOLD_BOTTOM,
                "sparkle_ncc_threshold_non_br_unmasked": SPARKLE_NCC_THRESHOLD_NON_BR,
                "reverse_alpha_primary": True,
                "alpha_safe_limit": ALPHA_SAFE_LIMIT,
                "telea_fallback_enabled": True,
                "min_patch_std": 4.0,
                "min_edge_energy": 4.0,
                "min_contrast_dL_all": 6.0,
                "max_dark_ink_fraction": 0.12,
                "min_residual_reduction": wp.default_settings.get("min_residual_reduction", 0.50),
                "max_outside_mask_diff": 1,
                "cluster_hard_cap": 2,
                "sparkle_allowed_all_categories": True,
                "sweep_default_label": "unverified",
            },
            "confidence_calculation": {
                "hard_80_ceiling_removed": True,
                "formula": "PhysicalQualityScore(Entropy, Tenengrad, Noise) - MeasuredRiskPenalties",
                "target_clumping_guard": "Max shared <= 3",
                "child_clumping_guard": "Max shared <= 5",
            }
        },
        "dataset_splits": {
            "target_15_ids": [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159],
            "pass_5_holdout_40_ids": [11, 12, 13, 15, 18, 20, 21, 23, 24, 31, 32, 33, 37, 46, 47, 64, 68, 69, 76, 86, 87, 88, 89, 95, 97, 108, 116, 120, 122, 123, 124, 126, 133, 135, 136, 137, 141, 144, 145, 152],
            "seed_11_CONTAMINATED_DO_NOT_USE": [5, 8, 9, 14, 17, 19, 28, 30, 40, 42, 45, 48, 49, 59, 71, 74, 84, 94, 96, 99, 100, 105, 106, 107, 109, 112, 117, 118, 121, 127, 128, 142, 147, 151, 153, 154, 155, 156, 157, 161],
            "seed_23_fresh_untouched_ids_FROZEN_DO_NOT_RUN": [83, 92, 93, 110, 129, 140, 148]
        }
    }

    for out_p in [
        Path("reports/validation/config_snapshot_pre_fresh_test.json"),
        Path("reports/validation/config_snapshot_pre_fresh_test_v4.json"),
    ]:
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with open(out_p, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, indent=2)
        print(f"Config snapshot saved to {out_p}")

if __name__ == "__main__":
    main()
