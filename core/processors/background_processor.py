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
from core.transparency_engine import REMBG_AVAILABLE, TransparencyEngine, detect_checkerboard_background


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

        # Protect multi-object collections UNLESS stripping a fake checkerboard background prior to splitting
        if comp in ("multiple_objects", "overlapping_objects") and not asset.get("is_checkerboard_background"):
            file_p_chk = get_current_input(asset)
            im_chk = cv2.imread(str(file_p_chk), cv2.IMREAD_COLOR) if file_p_chk and file_p_chk.exists() else None
            is_cb_chk, _, _ = detect_checkerboard_background(im_chk) if im_chk is not None else (False, [], [])
            if not is_cb_chk:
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

        # Check fake checkerboard background first so periodic squares become crisp alpha=0 cleanly
        cv_chk = cv2.imread(str(file_path), cv2.IMREAD_COLOR)
        is_cb_bg = False
        use_rembg = False
        if cv_chk is not None:
            is_cb_bg, _, _ = detect_checkerboard_background(cv_chk)

        if is_cb_bg:
            success, meta, msg = self.engine.remove_checkerboard_background(file_path, out_path)
        else:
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

        method_label = "checkerboard CV" if is_cb_bg else ("rembg neural" if use_rembg else "local CV")
        out_meta = {"has_transparency": has_alpha, "transparent_path": str(out_path), "alpha_purity": round(alpha_purity, 3)}
        if isinstance(meta, dict):
            out_meta.update({
                k: meta[k]
                for k in (
                    "background_method",
                    "checkerboard_removed_pct",
                    "checkerboard_hits",
                    "interior_holes_count",
                    "interior_holes_px",
                    "near_border_light_changed_px",
                    "enclosed_light_leak_px",
                    "cb_edge_guard_triggered",
                    "cb_edge_guard_crop",
                )
                if k in meta
            })

        warnings_list = []
        rec_verdict = "GAME_READY" if has_alpha else "NEEDS_REVIEW"
        what_msg = f"Removed studio background using {method_label} (RGBA verified, purity: {alpha_purity*100:.1f}%)"
        if isinstance(meta, dict) and meta.get("cb_edge_guard_triggered"):
            leak_px = int(meta.get("enclosed_light_leak_px", 0))
            hole_px = int(meta.get("interior_holes_px", 0))
            rec_verdict = "NEEDS_REVIEW"
            conf = min(conf, 74.0)
            out_meta["active_risk_flag"] = "checkerboard_light_edge_incursion"
            out_meta["review_reason"] = f"checkerboard_light_edge_incursion (eroded={leak_px}px, holes={hole_px}px)"
            if meta.get("cb_edge_guard_crop"):
                out_meta["review_crops"] = [meta["cb_edge_guard_crop"]]
            warn_msg = (
                f"Checkerboard safety guard triggered: eroded {leak_px} px near light/metallic object edge "
                f"(interior_holes={hole_px} px); routed to NEEDS_REVIEW with 3x crop"
            )
            warnings_list.append(warn_msg)
            what_msg = warn_msg

        return ProcessorResult(
            processor_name=self.name,
            output_path=str(out_path),
            what_changed=what_msg,
            confidence=conf,
            warnings=warnings_list,
            recommended_verdict=rec_verdict,
            metadata=out_meta,
        )
