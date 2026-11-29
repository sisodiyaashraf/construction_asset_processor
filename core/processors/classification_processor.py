"""
Classification Processor (Step 1 Processor Architecture)
Categorizes asset and detects composition type (single, multiple, sprite sheet, background scene).
"""

from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np
from core.ai_engine import LocalVisionClassifier
from core.processors.base import BaseProcessor, ProcessorResult


class ClassificationProcessor(BaseProcessor):
    """Categorizes asset and inspects composition layout."""

    name = "classification"
    display_name = "Classification & Composition"
    description = "Identifies asset category, composition (single/multi/sheet/scene), and transparency state."
    default_settings = {
        "min_contour_area_ratio": 0.015,
        "sprite_sheet_aspect_ratio": 2.6,
    }

    def __init__(self):
        self.classifier = LocalVisionClassifier()

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to all assets."""
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        file_path = Path(asset.get("current_path") or asset.get("original_path") or "")
        filename = asset.get("filename", "")

        if not file_path.exists():
            return ProcessorResult(
                processor_name=self.name,
                what_changed="File not found on disk",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        # 1. Semantic category classification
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

        # 2. Composition detection
        cv_img = cv2.imread(str(file_path), cv2.IMREAD_UNCHANGED)
        h, w = cv_img.shape[:2] if cv_img is not None else (100, 100)
        channels = 1 if len(cv_img.shape) == 2 else cv_img.shape[2]

        is_scene = any(k in fn_lower for k in ["background", "scene", "landscape", "sky", "terrain"])
        if is_scene:
            composition = "background_scene"
        else:
            gray = cv2.cvtColor(cv_img[:, :, :3], cv2.COLOR_BGR2GRAY) if channels >= 3 else cv_img
            thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, 3)
            contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            sig_contours = [c for c in contours if cv2.contourArea(c) > (w * h * cfg["min_contour_area_ratio"])]
            aspect = float(w) / float(max(1, h))

            if len(sig_contours) >= 3:
                composition = "multiple_objects"
            elif aspect >= cfg["sprite_sheet_aspect_ratio"] and len(sig_contours) >= 2:
                composition = "sprite_sheet"
            else:
                composition = "single_object"

        # 3. Transparency check
        has_alpha = False
        if channels == 4:
            alpha = cv_img[:, :, 3]
            has_alpha = int(np.sum(alpha < 240)) > (h * w * 0.05)

        verdict = "NEEDS_REVIEW" if composition == "multiple_objects" else "GAME_READY"
        summary = f"Category: {category} | Composition: {composition} | {'Transparent' if has_alpha else 'Opaque'}"

        return ProcessorResult(
            processor_name=self.name,
            output_path=None,
            what_changed=summary,
            confidence=90.0,
            recommended_verdict=verdict,
            metadata={
                "main_category": category,
                "composition_type": composition,
                "has_transparency": has_alpha,
            },
        )
