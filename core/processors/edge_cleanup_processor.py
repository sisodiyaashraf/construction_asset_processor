"""
Edge Cleanup & Margin Trimming Processor (Step 1 Processor Architecture)
Suppresses white halo boundary pixels and trims empty transparent margins with padding.
"""

from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np
from app.config import OUTPUT_DIR
from core.processors.base import BaseProcessor, ProcessorResult, resolve_non_destructive_path


class EdgeCleanupProcessor(BaseProcessor):
    """Removes boundary halos and trims empty transparent margins."""

    name = "edge_cleanup"
    display_name = "Edge Cleanup & Trim"
    description = "Removes white halos, smooths alpha edges, and trims transparent margins to small padding."
    default_settings = {
        "padding": 6,                   # Transparent boundary padding in pixels
        "suppress_white_halo": True,
        "halo_brightness_threshold": 215,
    }

    def applies_to(self, asset: Dict[str, Any]) -> bool:
        """Applies to transparent cutout assets (not background scenes)."""
        comp = str(asset.get("composition_type", "")).lower()
        if comp in ("background_scene", "scene"):
            return False
        return True

    def run(self, asset: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> ProcessorResult:
        cfg = {**self.default_settings, **(settings or {})}
        file_path = Path(asset.get("processed_path") or asset.get("current_path") or asset.get("original_path") or "")
        filename = asset.get("filename", "")

        if not file_path.exists():
            return ProcessorResult(
                processor_name=self.name,
                what_changed="File not found on disk",
                confidence=0.0,
                recommended_verdict="REJECTED",
                success=False,
            )

        cv_img = cv2.imread(str(file_path), cv2.IMREAD_UNCHANGED)
        if cv_img is None or len(cv_img.shape) != 3 or cv_img.shape[2] != 4:
            return ProcessorResult(
                processor_name=self.name,
                output_path=None,
                what_changed="Image has no alpha channel; edge cleanup skipped",
                confidence=100.0,
                recommended_verdict="GAME_READY",
            )

        h, w = cv_img.shape[:2]
        alpha = cv_img[:, :, 3]

        # 1. White Halo Suppression along alpha transition edges
        if cfg["suppress_white_halo"]:
            # Edge band: alpha between 10 and 240
            edge_mask = (alpha > 10) & (alpha < 240)
            if np.any(edge_mask):
                b, g, r = cv_img[:, :, 0], cv_img[:, :, 1], cv_img[:, :, 2]
                bright_halo = edge_mask & (b > cfg["halo_brightness_threshold"]) & (g > cfg["halo_brightness_threshold"]) & (r > cfg["halo_brightness_threshold"])
                if np.any(bright_halo):
                    # Reduce halo brightness to match adjacent foreground
                    cv_img[:, :, 0][bright_halo] = np.clip(b[bright_halo] * 0.7, 0, 255).astype(np.uint8)
                    cv_img[:, :, 1][bright_halo] = np.clip(g[bright_halo] * 0.7, 0, 255).astype(np.uint8)
                    cv_img[:, :, 2][bright_halo] = np.clip(r[bright_halo] * 0.7, 0, 255).astype(np.uint8)

        # 2. Transparent Margin Trimming
        coords = cv2.findNonZero((alpha > 10).astype(np.uint8))
        if coords is not None:
            bx, by, bw, bh = cv2.boundingRect(coords)
            pad = cfg["padding"]
            x1 = max(0, bx - pad)
            y1 = max(0, by - pad)
            x2 = min(w, bx + bw + pad)
            y2 = min(h, by + bh + pad)
            trimmed = cv_img[y1:y2, x1:x2]
        else:
            trimmed = cv_img

        out_dir = Path(OUTPUT_DIR) / "pipeline" / "edge_cleanup"
        out_path = resolve_non_destructive_path(out_dir, filename, "trimmed")
        cv2.imwrite(str(out_path), trimmed)

        th, tw = trimmed.shape[:2]
        return ProcessorResult(
            processor_name=self.name,
            output_path=str(out_path),
            what_changed=f"Cleaned halo pixels and trimmed margins from {w}×{h} to {tw}×{th} ({cfg['padding']}px padding)",
            confidence=95.0,
            recommended_verdict="GAME_READY",
            metadata={"new_width": tw, "new_height": th, "trimmed_path": str(out_path)},
        )
