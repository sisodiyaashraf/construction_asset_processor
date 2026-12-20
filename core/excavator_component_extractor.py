"""
Excavator Component Extractor & Kinematic Pivot Manager (Stage 13)
Construction Asset Processor

Supports:
1. Cropping individual components from full images (Rectangle, Polygon, Freehand Lasso).
2. Clean transparent canvas output preserving pixel-level alpha channels.
3. Component type taxonomy & temporary full-machine preservation.
4. Visual kinematic pivot anchor positioning (normalized 0.0-1.0 and pixel coordinates).
5. Comprehensive JSON metadata generation for Flutter + Flame game integration.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

from app.config import OUTPUT_DIR, ROOT_DIR
from core.excavator_prep_engine import compute_sha256

logger = logging.getLogger("AssetProcessor.ExcavatorComponentExtractor")

# Stage 13.3 Target Modular Excavator Components (in assembly / layer order)
EXCAVATOR_TARGET_COMPONENTS: List[str] = [
    "undercarriage",
    "chassis",
    "cabin",
    "boom",
    "stick",
    "bucket",
    "hydraulic_cylinder",
    "hydraulic_rod",
]

CANONICAL_COMPONENT_FILENAMES: Dict[str, str] = {
    "undercarriage": "excavator_undercarriage.png",
    "chassis": "excavator_chassis.png",
    "cabin": "excavator_cabin.png",
    "boom": "excavator_boom.png",
    "stick": "excavator_stick.png",
    "bucket": "excavator_bucket.png",
    "hydraulic_cylinder": "excavator_cylinder_barrel.png",
    "hydraulic_rod": "excavator_piston_rod.png",
}

AVAILABILITY_STATUSES: Tuple[str, ...] = (
    "Available (Clean)",
    "Available (With Cleanup)",
    "Needs Replacement",
    "Unavailable",
)

# Canonical Component Types
COMPONENT_TYPES = [
    "undercarriage",
    "chassis",
    "cabin",
    "boom",
    "stick",
    "bucket",
    "hydraulic_cylinder",
    "hydraulic_rod",
    "background",
    "terrain",
    "complete_excavator",
    "other",
]

# Kinematic Pivot Presets (normalized 0.0 - 1.0)
PIVOT_PRESETS: Dict[str, Tuple[float, float, str]] = {
    "center": (0.50, 0.50, "Center anchor (0.5, 0.5)"),
    "bottom_center": (0.50, 1.00, "Ground contact / base anchor (0.5, 1.0)"),
    "boom_base": (0.15, 0.85, "Boom base pivot on chassis (0.15, 0.85)"),
    "boom_to_stick": (0.85, 0.15, "Boom tip articulation to stick (0.85, 0.15)"),
    "stick_to_bucket": (0.85, 0.85, "Stick end articulation to bucket (0.85, 0.85)"),
    "cabin_rotation": (0.50, 0.90, "Cabin slewing ring pivot (0.5, 0.9)"),
    "undercarriage_ground": (0.50, 1.00, "Tracks ground contact line (0.5, 1.0)"),
    "cylinder_attachment": (0.10, 0.50, "Hydraulic cylinder pin pivot (0.1, 0.5)"),
}


class ExcavatorComponentExtractor:
    """Manages sprite cropping, transparent canvas assembly, and kinematic metadata."""

    def __init__(self):
        self.output_components_dir = OUTPUT_DIR / "prepared_sprites" / "components"
        self.output_components_dir.mkdir(parents=True, exist_ok=True)
        self.metadata_dir = OUTPUT_DIR / "prepared_sprites" / "metadata"
        self.metadata_dir.mkdir(parents=True, exist_ok=True)

    def crop_component_rect(
        self,
        source_image: np.ndarray,
        bbox: Tuple[int, int, int, int],  # x, y, w, h
        padding: int = 4
    ) -> Tuple[np.ndarray, Tuple[int, int, int, int]]:
        """
        Crop rectangular region from source RGBA/RGB image with padding.
        Returns (cropped_array, adjusted_bbox).
        """
        h, w = source_image.shape[:2]
        bx, by, bw, bh = bbox

        # Apply padding clamped to image bounds
        x1 = max(0, bx - padding)
        y1 = max(0, by - padding)
        x2 = min(w, bx + bw + padding)
        y2 = min(h, by + bh + padding)

        cropped = source_image[y1:y2, x1:x2].copy()
        actual_bbox = (x1, y1, x2 - x1, y2 - y1)
        return cropped, actual_bbox

    def crop_component_polygon(
        self,
        source_image: np.ndarray,
        polygon_points: List[Tuple[int, int]],
        padding: int = 4
    ) -> Tuple[np.ndarray, Tuple[int, int, int, int]]:
        """
        Crop irregular polygon / lasso selection from source image onto a transparent canvas.
        Pixels outside the polygon are made completely transparent (alpha = 0).
        """
        h, w = source_image.shape[:2]
        pts = np.array(polygon_points, dtype=np.int32)

        # Get bounding box of polygon
        bx, by, bw, bh = cv2.boundingRect(pts)
        x1 = max(0, bx - padding)
        y1 = max(0, by - padding)
        x2 = min(w, bx + bw + padding)
        y2 = min(h, by + bh + padding)

        # Ensure RGBA image
        if source_image.shape[2] == 3:
            rgba = cv2.cvtColor(source_image, cv2.COLOR_RGB2RGBA)
        else:
            rgba = source_image.copy()

        # Shift polygon points to cropped sub-canvas
        shifted_pts = pts - np.array([x1, y1])

        # Sub-region crop
        crop_h = y2 - y1
        crop_w = x2 - x1
        sub_img = rgba[y1:y2, x1:x2].copy()

        # Create polygon mask
        poly_mask = np.zeros((crop_h, crop_w), dtype=np.uint8)
        cv2.fillPoly(poly_mask, [shifted_pts], 255)

        # Multiply alpha channel by polygon mask
        sub_img[:, :, 3] = cv2.bitwise_and(sub_img[:, :, 3], poly_mask)

        actual_bbox = (x1, y1, crop_w, crop_h)
        return sub_img, actual_bbox

    def save_component_sprite(
        self,
        sprite_rgba: np.ndarray,
        component_type: str,
        asset_id: int,
        custom_name: str = "",
        output_dir: Optional[Path] = None
    ) -> Path:
        """
        Save extracted component sprite as a lossless PNG file.
        Uses clean standardized snake_case naming.
        """
        dest_dir = output_dir or self.output_components_dir
        dest_dir.mkdir(parents=True, exist_ok=True)

        prefix = custom_name.strip() if custom_name.strip() else f"excavator_{component_type}"
        clean_prefix = "".join(c if c.isalnum() or c == "_" else "_" for c in prefix.lower())

        filename = f"{clean_prefix}_asset_{asset_id}.png"
        target_path = dest_dir / filename

        # Avoid collision
        idx = 1
        while target_path.exists():
            target_path = dest_dir / f"{clean_prefix}_asset_{asset_id}_{idx:02d}.png"
            idx += 1

        pil_img = Image.fromarray(sprite_rgba)
        pil_img.save(target_path, format="PNG", optimize=True)
        return target_path

    @staticmethod
    def calculate_pivot_coordinates(
        crop_w: int,
        crop_h: int,
        norm_x: float,
        norm_y: float
    ) -> Tuple[int, int]:
        """Convert normalized (0.0-1.0) pivot coordinates to exact integer pixel coordinates."""
        px = int(round(norm_x * crop_w))
        py = int(round(norm_y * crop_h))
        return min(crop_w, max(0, px)), min(crop_h, max(0, py))

    @staticmethod
    def normalize_pivot_coordinates(
        crop_w: int,
        crop_h: int,
        pixel_x: int,
        pixel_y: int
    ) -> Tuple[float, float]:
        """Convert pixel coordinates to normalized (0.0-1.0) coordinates."""
        if crop_w <= 0 or crop_h <= 0:
            return 0.5, 0.5
        norm_x = min(1.0, max(0.0, pixel_x / crop_w))
        norm_y = min(1.0, max(0.0, pixel_y / crop_h))
        return round(norm_x, 4), round(norm_y, 4)

    def generate_component_metadata(
        self,
        asset_id: int,
        component_type: str,
        component_name: str,
        source_path: Path | str,
        orig_w: int,
        orig_h: int,
        export_w: int,
        export_h: int,
        bbox: Tuple[int, int, int, int],
        pivot_norm: Tuple[float, float],
        pivot_pixel: Tuple[int, int],
        pivot_status: str,
        transparency_status: str,
        processing_method: str,
        manual_review_status: str,
        approval_status: str,
        export_path: Path | str = "",
        output_filename: Optional[str] = None,
        facing_direction: str = "right",
        component_status: str = "Available (Clean)",
        qa_status: str = "Manual Review Required",
        secondary_pivots: Optional[Dict[str, Dict[str, Any]]] = None,
        notes: str = "",
        source_sha256: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generate structured JSON metadata adhering to Stage 13 & 13.3 specifications.
        Preserves nested Stage 13 keys alongside flat Stage 13.3 portable schema fields.
        """
        src_p = Path(source_path)
        src_hash = source_sha256 or (compute_sha256(src_p) if src_p.is_file() else "")
        canonical_name = (
            output_filename
            or CANONICAL_COMPONENT_FILENAMES.get(component_type)
            or (Path(export_path).name if export_path else f"excavator_{component_type}.png")
        )

        meta: Dict[str, Any] = {
            # Flat Stage 13.3 portable schema fields
            "component_name": component_name,
            "component_type": component_type,
            "source_image_id": asset_id,
            "source_filename": src_p.name,
            "output_filename": canonical_name,
            "width": export_w,
            "height": export_h,
            "pivot_norm_x": round(float(pivot_norm[0]), 4),
            "pivot_norm_y": round(float(pivot_norm[1]), 4),
            "pivot_pixel_x": int(pivot_pixel[0]),
            "pivot_pixel_y": int(pivot_pixel[1]),
            "facing_direction": facing_direction,
            "component_status": component_status,
            "qa_status": qa_status,
            # Stage 13 backward-compatible provenance & Flame spec fields
            "asset_id": asset_id,
            "source_image_path": str(src_p),
            "source_image_hash": src_hash,
            "original_dimensions": {"width": orig_w, "height": orig_h},
            "export_dimensions": {"width": export_w, "height": export_h},
            "bounding_box": {
                "x": bbox[0],
                "y": bbox[1],
                "width": bbox[2],
                "height": bbox[3],
            },
            "pivot_coordinates": {
                "normalized_x": pivot_norm[0],
                "normalized_y": pivot_norm[1],
                "pixel_x": pivot_pixel[0],
                "pixel_y": pivot_pixel[1],
                "pivot_status": pivot_status,
            },
            "secondary_pivots": secondary_pivots or {},
            "transparency_status": transparency_status,
            "processing_method": processing_method,
            "manual_review_status": manual_review_status,
            "approval_status": approval_status,
            "export_path": str(export_path) if export_path else "",
            "notes": notes,
            "flame_component_spec": {
                "anchor": f"Anchor({pivot_norm[0]:.3f}, {pivot_norm[1]:.3f})",
                "sprite_size": [export_w, export_h],
            },
        }
        return meta

    def save_metadata_file(self, metadata: Dict[str, Any], output_path: Path) -> Path:
        """Save component metadata as human-readable JSON."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2)
        return output_path


def build_component_availability_table(
    components: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Build the 8-row Stage 13.3 target component availability table from DB/staging records.
    Missing or unavailable components remain clearly marked as 'Unavailable' without substitution.
    """
    by_type: Dict[str, Dict[str, Any]] = {}
    for comp in components:
        ctype = comp.get("component_type", "")
        if ctype in EXCAVATOR_TARGET_COMPONENTS:
            existing = by_type.get(ctype)
            # Prefer non-unavailable and approved over pending
            if existing is None:
                by_type[ctype] = comp
            elif existing.get("is_unavailable") and not comp.get("is_unavailable"):
                by_type[ctype] = comp
            elif existing.get("approval_status") != "Approved" and comp.get("approval_status") == "Approved":
                by_type[ctype] = comp

    rows: List[Dict[str, Any]] = []
    for ctype in EXCAVATOR_TARGET_COMPONENTS:
        comp = by_type.get(ctype)
        canonical = CANONICAL_COMPONENT_FILENAMES[ctype]
        if comp is None or comp.get("is_unavailable"):
            rows.append({
                "component_type": ctype,
                "canonical_filename": canonical,
                "availability": "Unavailable",
                "source_image_id": comp.get("asset_id") if comp else None,
                "source_filename": Path(comp["source_path"]).name if comp and comp.get("source_path") else "",
                "dimensions": (0, 0),
                "qa_status": "Unavailable",
                "approval_status": "Unavailable" if comp and comp.get("is_unavailable") else "Missing",
                "notes": (comp.get("notes", "") if comp else "No clean isolated component available yet."),
            })
        else:
            method = str(comp.get("processing_method", ""))
            default_avail = "Available (With Cleanup)" if ("poly" in method or "mask" in method or "lasso" in method) else "Available (Clean)"
            avail = comp.get("component_status") or default_avail
            rows.append({
                "component_type": ctype,
                "canonical_filename": canonical,
                "availability": avail,
                "source_image_id": comp.get("asset_id"),
                "source_filename": Path(comp["source_path"]).name if comp.get("source_path") else "",
                "dimensions": (comp.get("export_width", 0), comp.get("export_height", 0)),
                "qa_status": comp.get("qa_status", comp.get("manual_review_status", "Pending")),
                "approval_status": comp.get("approval_status", "Pending"),
                "notes": comp.get("notes", ""),
            })
    return rows


def _alpha_blend_rotated(
    canvas_rgba: np.ndarray,
    sprite_rgba: np.ndarray,
    sprite_pivot_xy: Tuple[float, float],
    target_xy: Tuple[float, float],
    angle_deg: float,
    scale: float,
) -> None:
    """Composite sprite_rgba onto canvas_rgba aligning sprite_pivot_xy to target_xy with CW angle_deg."""
    sh, sw = sprite_rgba.shape[:2]
    if sh == 0 or sw == 0 or scale <= 0:
        return

    px, py = sprite_pivot_xy
    tx, ty = target_xy

    # OpenCV getRotationMatrix2D uses CCW positive angles; Flame/canvas uses CW positive angles.
    m = cv2.getRotationMatrix2D((float(px), float(py)), float(-angle_deg), float(scale))
    corners = np.array([[0, 0, 1], [sw, 0, 1], [sw, sh, 1], [0, sh, 1]], dtype=np.float32)
    transformed = corners @ m.T
    # Shift so transformed pivot lands on target_xy in canvas coords:
    # m maps (px, py) -> (px, py), so we translate by (tx - px, ty - py)
    dx = tx - px
    dy = ty - py
    m[0, 2] += dx
    m[1, 2] += dy

    ch, cw = canvas_rgba.shape[:2]
    transformed_shifted = corners @ m.T
    min_x = max(0, int(np.floor(transformed_shifted[:, 0].min())) - 2)
    max_x = min(cw, int(np.ceil(transformed_shifted[:, 0].max())) + 2)
    min_y = max(0, int(np.floor(transformed_shifted[:, 1].min())) - 2)
    max_y = min(ch, int(np.ceil(transformed_shifted[:, 1].max())) + 2)
    if min_x >= max_x or min_y >= max_y:
        return

    roi_w = max_x - min_x
    roi_h = max_y - min_y
    m_roi = m.copy()
    m_roi[0, 2] -= min_x
    m_roi[1, 2] -= min_y

    warped = cv2.warpAffine(
        sprite_rgba,
        m_roi,
        (roi_w, roi_h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    a_src = warped[:, :, 3:4].astype(np.float32) / 255.0
    if not np.any(a_src > 0):
        return
    roi = canvas_rgba[min_y:max_y, min_x:max_x]
    a_dst = roi[:, :, 3:4].astype(np.float32) / 255.0
    out_a = a_src + a_dst * (1.0 - a_src)
    safe_a = np.where(out_a > 1e-5, out_a, 1.0)
    out_rgb = (
        warped[:, :, :3].astype(np.float32) * a_src
        + roi[:, :, :3].astype(np.float32) * a_dst * (1.0 - a_src)
    ) / safe_a
    roi[:, :, :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    roi[:, :, 3:4] = np.clip(out_a * 255.0, 0, 255).astype(np.uint8)


def _norm_to_px(comp: Dict[str, Any], key: Optional[str] = None) -> Tuple[float, float]:
    w = float(comp.get("export_width") or comp.get("width") or 100)
    h = float(comp.get("export_height") or comp.get("height") or 100)
    if key:
        sec = comp.get("secondary_pivots") or {}
        if isinstance(sec, str):
            try:
                sec = json.loads(sec)
            except Exception:
                sec = {}
        entry = sec.get(key)
        if isinstance(entry, dict) and "normalized_x" in entry and "normalized_y" in entry:
            return float(entry["normalized_x"]) * w, float(entry["normalized_y"]) * h
    return float(comp.get("pivot_norm_x", 0.5)) * w, float(comp.get("pivot_norm_y", 0.5)) * h


def _load_rgba(comp: Optional[Dict[str, Any]]) -> Optional[np.ndarray]:
    if not comp or comp.get("is_unavailable"):
        return None
    p = comp.get("export_path") or comp.get("output_path") or comp.get("source_path")
    if not p or not Path(p).is_file():
        return None
    with Image.open(p) as im:
        return np.array(im.convert("RGBA"))


def render_excavator_assembly_preview(
    components_by_type: Dict[str, Dict[str, Any]],
    pose: Optional[Dict[str, float]] = None,
    canvas_size: Tuple[int, int] = (1280, 720),
    show_pivots: bool = True,
) -> Dict[str, Any]:
    """
    Compose a simple pivot-driven side-view excavator assembly preview (RGBA).
    Only renders available real component sprites; unavailable/missing parts are listed without faking.
    """
    import math

    pose = pose or {}
    cabin_deg = float(pose.get("cabin_angle_deg", 0.0))
    boom_deg = float(pose.get("boom_angle_deg", -32.0))
    stick_deg = float(pose.get("stick_angle_deg", 108.0))
    bucket_deg = float(pose.get("bucket_angle_deg", 45.0))

    cw, ch = canvas_size
    canvas = np.zeros((ch, cw, 4), dtype=np.uint8)

    rendered: List[str] = []
    missing: List[str] = []
    joint_markers: List[Tuple[str, Tuple[float, float], Tuple[int, int, int]]] = []

    # Determine uniform master scale from undercarriage or cabin width (~460px target track width in 1280w)
    scale = 0.34
    if "undercarriage" in components_by_type and not components_by_type["undercarriage"].get("is_unavailable"):
        uw = float(components_by_type["undercarriage"].get("export_width") or components_by_type["undercarriage"].get("width") or 1380)
        if uw > 50:
            scale = 460.0 / uw

    ground_anchor = (cw * 0.33, ch * 0.85)
    slew_world = (ground_anchor[0], ground_anchor[1] - 340.0 * scale)

    # 1. Undercarriage
    uc_comp = components_by_type.get("undercarriage")
    uc_img = _load_rgba(uc_comp)
    if uc_img is not None:
        uc_ground_px = _norm_to_px(uc_comp)
        _alpha_blend_rotated(canvas, uc_img, uc_ground_px, ground_anchor, 0.0, scale)
        uc_slew_px = _norm_to_px(uc_comp, "slew_top")
        slew_world = (
            ground_anchor[0] + (uc_slew_px[0] - uc_ground_px[0]) * scale,
            ground_anchor[1] + (uc_slew_px[1] - uc_ground_px[1]) * scale,
        )
        rendered.append("undercarriage")
        joint_markers.append(("ground", ground_anchor, (0, 220, 120)))
    else:
        missing.append("undercarriage")

    # 2. Chassis (behind/under cabin deck)
    ch_comp = components_by_type.get("chassis")
    ch_img = _load_rgba(ch_comp)
    if ch_img is not None:
        ch_pivot_px = _norm_to_px(ch_comp)
        _alpha_blend_rotated(canvas, ch_img, ch_pivot_px, slew_world, cabin_deg, scale * 0.78)
        rendered.append("chassis")
        joint_markers.append(("slew", slew_world, (56, 189, 248)))
    else:
        missing.append("chassis")

    # 3. Cabin & Engine Body
    cab_comp = components_by_type.get("cabin")
    cab_img = _load_rgba(cab_comp)
    boom_base_world = (slew_world[0] + 150 * scale, slew_world[1] - 120 * scale)
    cyl_base_world = (slew_world[0] + 280 * scale, slew_world[1] - 85 * scale)
    if cab_img is not None:
        cab_pivot_px = _norm_to_px(cab_comp)
        _alpha_blend_rotated(canvas, cab_img, cab_pivot_px, slew_world, cabin_deg, scale)
        rad = math.radians(cabin_deg)
        boom_mount_px = _norm_to_px(cab_comp, "boom_mount")
        dx, dy = (boom_mount_px[0] - cab_pivot_px[0]) * scale, (boom_mount_px[1] - cab_pivot_px[1]) * scale
        boom_base_world = (
            slew_world[0] + dx * math.cos(rad) - dy * math.sin(rad),
            slew_world[1] + dx * math.sin(rad) + dy * math.cos(rad),
        )
        cyl_mount_px = _norm_to_px(cab_comp, "boom_cyl_mount")
        cdx, cdy = (cyl_mount_px[0] - cab_pivot_px[0]) * scale, (cyl_mount_px[1] - cab_pivot_px[1]) * scale
        cyl_base_world = (
            slew_world[0] + cdx * math.cos(rad) - cdy * math.sin(rad),
            slew_world[1] + cdx * math.sin(rad) + cdy * math.cos(rad),
        )
        rendered.append("cabin")
    else:
        missing.append("cabin")

    # 4. Boom
    boom_comp = components_by_type.get("boom")
    boom_img = _load_rgba(boom_comp)
    boom_world_angle = cabin_deg + boom_deg
    stick_pin_world = (
        boom_base_world[0] + 950.0 * scale * math.cos(math.radians(boom_world_angle)),
        boom_base_world[1] + 950.0 * scale * math.sin(math.radians(boom_world_angle)),
    )
    boom_cyl_lug_world = (
        boom_base_world[0] + 460.0 * scale * math.cos(math.radians(boom_world_angle)),
        boom_base_world[1] + 460.0 * scale * math.sin(math.radians(boom_world_angle)),
    )
    if boom_img is not None:
        b_base_px = _norm_to_px(boom_comp)
        b_tip_px = _norm_to_px(boom_comp, "stick_joint")
        natural_boom_deg = math.degrees(math.atan2(b_tip_px[1] - b_base_px[1], b_tip_px[0] - b_base_px[0]))
        delta_boom = boom_world_angle - natural_boom_deg
        _alpha_blend_rotated(canvas, boom_img, b_base_px, boom_base_world, delta_boom, scale)

        brad = math.radians(delta_boom)
        tdx, tdy = (b_tip_px[0] - b_base_px[0]) * scale, (b_tip_px[1] - b_base_px[1]) * scale
        stick_pin_world = (
            boom_base_world[0] + tdx * math.cos(brad) - tdy * math.sin(brad),
            boom_base_world[1] + tdx * math.sin(brad) + tdy * math.cos(brad),
        )
        b_lug_px = _norm_to_px(boom_comp, "mid_boss") if (boom_comp.get("secondary_pivots") or {}).get("mid_boss") else _norm_to_px(boom_comp, "cylinder_lug")
        ldx, ldy = (b_lug_px[0] - b_base_px[0]) * scale, (b_lug_px[1] - b_base_px[1]) * scale
        boom_cyl_lug_world = (
            boom_base_world[0] + ldx * math.cos(brad) - ldy * math.sin(brad),
            boom_base_world[1] + ldx * math.sin(brad) + ldy * math.cos(brad),
        )
        rendered.append("boom")
        joint_markers.append(("boom_base", boom_base_world, (250, 204, 21)))
    else:
        missing.append("boom")

    # 5. Hydraulic Boom Cylinder Barrel + Piston Rod (pure rigid rotation/aiming, NO stretching)
    cyl_comp = components_by_type.get("hydraulic_cylinder")
    rod_comp = components_by_type.get("hydraulic_rod")
    cyl_img = _load_rgba(cyl_comp)
    rod_img = _load_rgba(rod_comp)
    cyl_angle_deg = math.degrees(math.atan2(boom_cyl_lug_world[1] - cyl_base_world[1], boom_cyl_lug_world[0] - cyl_base_world[0]))
    if rod_img is not None:
        r_tip_px = _norm_to_px(rod_comp)
        _alpha_blend_rotated(canvas, rod_img, r_tip_px, boom_cyl_lug_world, cyl_angle_deg, scale * 0.68)
        rendered.append("hydraulic_rod")
    else:
        missing.append("hydraulic_rod")

    if cyl_img is not None:
        c_pin_px = _norm_to_px(cyl_comp)
        _alpha_blend_rotated(canvas, cyl_img, c_pin_px, cyl_base_world, cyl_angle_deg, scale * 0.68)
        rendered.append("hydraulic_cylinder")
        joint_markers.append(("cyl_base", cyl_base_world, (249, 115, 22)))
    else:
        missing.append("hydraulic_cylinder")

    # 6. Stick / Dipper Arm
    stick_comp = components_by_type.get("stick")
    stick_img = _load_rgba(stick_comp)
    stick_world_angle = boom_world_angle + stick_deg
    bucket_pin_world = (
        stick_pin_world[0] + 620.0 * scale * math.cos(math.radians(stick_world_angle)),
        stick_pin_world[1] + 620.0 * scale * math.sin(math.radians(stick_world_angle)),
    )
    if stick_img is not None:
        s_boom_px = _norm_to_px(stick_comp)
        s_bucket_px = _norm_to_px(stick_comp, "bucket_joint")
        natural_stick_deg = math.degrees(math.atan2(s_bucket_px[1] - s_boom_px[1], s_bucket_px[0] - s_boom_px[0]))
        delta_stick = stick_world_angle - natural_stick_deg
        _alpha_blend_rotated(canvas, stick_img, s_boom_px, stick_pin_world, delta_stick, scale)

        srad = math.radians(delta_stick)
        bdx, bdy = (s_bucket_px[0] - s_boom_px[0]) * scale, (s_bucket_px[1] - s_boom_px[1]) * scale
        bucket_pin_world = (
            stick_pin_world[0] + bdx * math.cos(srad) - bdy * math.sin(srad),
            stick_pin_world[1] + bdx * math.sin(srad) + bdy * math.cos(srad),
        )
        rendered.append("stick")
        joint_markers.append(("stick_pin", stick_pin_world, (56, 189, 248)))
    else:
        missing.append("stick")

    # 7. Bucket
    bkt_comp = components_by_type.get("bucket")
    bkt_img = _load_rgba(bkt_comp)
    bucket_world_angle = stick_world_angle + bucket_deg - 115.0
    if bkt_img is not None:
        bkt_pin_px = _norm_to_px(bkt_comp)
        _alpha_blend_rotated(canvas, bkt_img, bkt_pin_px, bucket_pin_world, bucket_world_angle, scale)
        rendered.append("bucket")
        joint_markers.append(("bucket_pin", bucket_pin_world, (244, 63, 94)))
    else:
        missing.append("bucket")

    if show_pivots:
        for label, (jx, jy), bgr in joint_markers:
            cx, cy = int(round(jx)), int(round(jy))
            cv2.circle(canvas, (cx, cy), 8, (bgr[0], bgr[1], bgr[2], 255), 2)
            cv2.line(canvas, (cx - 11, cy), (cx + 11, cy), (bgr[0], bgr[1], bgr[2], 255), 2)
            cv2.line(canvas, (cx, cy - 11), (cx, cy + 11), (bgr[0], bgr[1], bgr[2], 255), 2)
            cv2.putText(
                canvas,
                label,
                (cx + 10, cy - 8),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (255, 255, 255, 255),
                2,
                cv2.LINE_AA,
            )

    return {
        "image_rgba": canvas,
        "rendered_components": rendered,
        "missing_components": missing,
        "joints": {name: {"x": round(pt[0], 1), "y": round(pt[1], 1)} for name, pt, _ in joint_markers},
        "pose": {
            "cabin_angle_deg": cabin_deg,
            "boom_angle_deg": boom_deg,
            "stick_angle_deg": stick_deg,
            "bucket_angle_deg": bucket_deg,
        },
    }
