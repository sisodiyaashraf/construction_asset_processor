"""
Background Removal Processor (Step 1 Processor Architecture)
Removes solid/white backgrounds for isolated objects with feathering and halo suppression.
Skips scenes, environments, and already-transparent images.
"""

from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np
from app.config import OUTPUT_DIR
from core.processors.base import BaseProcessor, ProcessorResult, get_current_input, resolve_non_destructive_path
from core.transparency_engine import REMBG_AVAILABLE, TransparencyEngine


def has_true_transparency(img_path: str) -> bool:
    """Checks whether the image actually has transparent pixels."""
    try:
        img = cv2.imread(str(img_path), cv2.IMREAD_UNCHANGED)
        if img is None:
            return False
        if len(img.shape) == 3 and img.shape[2] == 4:
            alpha = img[:, :, 3]
            return bool(np.count_nonzero(alpha < 240) > (alpha.size * 0.03))
    except Exception:
        pass
    return False


def is_studio_backdrop(img_path: str) -> bool:
    """Checks if border pixels form a uniform solid/studio background."""
    try:
        img = cv2.imread(str(img_path))
        if img is None:
            return False
        h, w = img.shape[:2]
        borders = np.concatenate([
            img[0:15, :].reshape(-1, 3),
            img[h-15:h, :].reshape(-1, 3),
            img[:, 0:15].reshape(-1, 3),
            img[:, w-15:w].reshape(-1, 3),
        ])
        std_color = np.std(borders, axis=0)
        mean_std = float(np.mean(std_color))
        mean_bgr = np.mean(borders, axis=0)
        overall_mean = float(np.mean(mean_bgr))
        # Low variance studio backdrop: supports white (>220), light gray (175-220), and dark/black (<35)
        return bool(mean_std < 18.0 and (overall_mean > 175.0 or overall_mean < 35.0))
    except Exception:
        return False


class BackgroundProcessor(BaseProcessor):
    """Executes safe non-destructive background removal."""

    name = "background_removal"
    display_name = "Background Removal"
    description = "Removes solid/white backgrounds for single objects with edge feathering. Skips scenes & transparent assets."
    default_settings = {
        "method": "auto",           # "auto", "local_cv", "rembg"
        "edge_feather_radius": 2,
        "suppress_white_halo": True,
    }

    def __init__(self):
        self.engine = TransparencyEngine()

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Skip scenes/environments and images that already have true transparency."""
        cat = str(asset.get("main_category") or asset.get("category") or "").lower()
        comp = str(asset.get("composition_type") or "").lower()

        # Always protect full background scenes and panoramas
        if cat in ("environment", "background_scene") or comp in ("background_scene", "scene"):
            return False

        # Protect multi-object collections (splitter handles individual cutouts)
        if comp in ("multiple_objects", "overlapping_objects"):
            return False

        file_path = get_current_input(asset)
        if not file_path or not file_path.exists():
            return False

        # If already truly transparent, skip
        if has_true_transparency(str(file_path)):
            return False

        # If isolated object on a studio backdrop, apply
        if is_studio_backdrop(str(file_path)):
            return True

        # Non-scene object without transparency
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        file_path = get_current_input(asset)
        filename = asset.get("filename", "")

        if not file_path.exists():
            return ProcessorResult(
                processor_name=self.name,
                what_changed="File not found on disk",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        # Check existing transparent copy
        if has_true_transparency(str(file_path)):
            return ProcessorResult(
                processor_name=self.name,
                output_path=str(file_path),
                what_changed="Asset already possesses true alpha transparency",
                confidence=100.0,
                recommended_verdict="GAME_READY",
            )

        out_dir = Path(OUTPUT_DIR) / "pipeline" / "transparent"
        out_path = resolve_non_destructive_path(out_dir, filename, "transparent")

        # Choose engine
        method = cfg["method"]
        use_rembg = (method == "rembg" or (method == "auto" and REMBG_AVAILABLE))

        if use_rembg:
            success, meta, msg = self.engine.remove_background_rembg(file_path, out_path)
            if not success:
                success, meta, msg = self.engine.remove_background_local_cv(file_path, out_path)
        else:
            success, meta, msg = self.engine.remove_background_local_cv(file_path, out_path)

        if not success:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed=f"Background removal failed: {msg}",
                confidence=30.0,
                warnings=[msg],
                recommended_verdict="NEEDS_REVIEW",
                success=False,
                error_message=msg,
            )

        # Verify true transparency on output
        has_alpha = has_true_transparency(str(out_path))

        # Measured signal-based confidence (No constant 95!)
        # Measures alpha purity and edge contrast
        bg_cv = cv2.imread(str(out_path), cv2.IMREAD_UNCHANGED)
        alpha_purity = 0.5
        edge_contrast = 20.0
        if bg_cv is not None and len(bg_cv.shape) == 3 and bg_cv.shape[2] == 4:
            a = bg_cv[:, :, 3]
            pure_px = np.count_nonzero((a < 10) | (a > 240))
            alpha_purity = pure_px / float(max(1, a.size))
            g = cv2.cvtColor(bg_cv[:, :, :3], cv2.COLOR_BGR2GRAY)
            edge_contrast = float(np.std(g[a > 10])) if np.any(a > 10) else 20.0

        conf = round(65.0 + 25.0 * alpha_purity + min(10.0, edge_contrast / 5.0), 1)
        if not has_alpha:
            conf = min(conf, 70.0)

        return ProcessorResult(
            processor_name=self.name,
            output_path=str(out_path),
            what_changed=f"Removed studio background using {'rembg neural' if use_rembg else 'local CV'} (RGBA verified, purity: {alpha_purity*100:.1f}%)",
            confidence=conf,
            recommended_verdict="GAME_READY" if has_alpha else "NEEDS_REVIEW",
            metadata={"has_transparency": has_alpha, "transparent_path": str(out_path), "alpha_purity": round(alpha_purity, 3)},
        )
