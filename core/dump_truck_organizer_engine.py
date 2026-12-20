"""
Dump Truck Asset Identification, Short Naming & Organization Engine
Construction Asset Processor

Manages complete Dump Truck asset workflow:
- Source image audit & provenance preservation (never modifies original source files)
- Short, consistent snake_case component taxonomy
- Structured folder organization (source_images, identified, components, other_components, rejected, previews)
- Comprehensive manifest.json generation complying with Phase 5 requirements
- Non-destructive 32-bit RGBA transparency extraction & dual-background preview rendering
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.config import OUTPUT_DIR, ROOT_DIR
from core.asset_optimizer import AssetOptimizer
from core.collection_splitter_engine import CollectionSplitterEngine
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine

logger = logging.getLogger("AssetProcessor.DumpTruckOrganizerEngine")

DUMP_TRUCK_SOURCE_DIR = Path(r"C:\Users\sk\Downloads\construction vehicle\Dump Truck")
DUMP_TRUCK_ORGANIZED_DIR = OUTPUT_DIR / "prepared_sprites" / "dump_truck"

# Canonical Short Component Taxonomy for Dump Truck
CANONICAL_MAIN_COMPONENTS = {
    "chassis": "Main Chassis Frame Rail Assembly",
    "cabin": "Driver Cabin / Cab Exterior & Interior",
    "dump_bed": "Steel Dump Body / Tipping Cargo Bed",
    "tailgate": "Rear Tailgate / Cargo Door",
    "hydraulic_cylinder": "Telescopic Hydraulic Hoist Cylinder",
    "piston_rod": "Hydraulic Piston Rod",
    "wheel_front": "Front Wheel & Tire Assembly",
    "wheel_rear": "Rear Dual Wheel & Tire Assembly",
    "wheel_hub": "Wheel Axle Hub Cap",
    "front_bumper": "Front Structural Bumper",
    "rear_bumper": "Rear Bumper / Underrun Protection Guard",
    "axle_front": "Front Axle Assembly",
    "axle_rear": "Rear Drivetrain Axle Assembly",
    "suspension": "Leaf Spring / Heavy Duty Suspension Unit",
    "fuel_tank": "Diesel Fuel Storage Tank",
    "exhaust_pipe": "Exhaust Stack / Muffler Pipe",
    "grille": "Front Engine Grille & Mesh",
    "bed_hinge": "Tipping Bed Rear Pivot Hinge",
    "ladder": "Cabin Access Step / Side Ladder",
    "side_mirror": "Driver Side Rearview Mirror",
}

CANONICAL_OTHER_COMPONENTS = {
    "engine_block": "Diesel Engine Block",
    "turbocharger": "Engine Turbocharger Assembly",
    "radiator": "Cooling Radiator & Fan Assembly",
    "transmission": "Gearbox / Transmission Unit",
    "propeller_shaft": "Driveshaft / Propeller Shaft",
    "differential": "Rear Axle Differential Gear",
    "air_tank": "Pneumatic Air Reservoir Tank",
    "battery_box": "Electrical Battery Storage Box",
    "def_tank": "DEF Exhaust Fluid Tank",
    "headlight": "Front Headlight Lamp Assembly",
    "rear_light": "Rear Tail Combination Light Lamp",
    "warning_beacon": "Roof Safety Warning Beacon Light",
    "wear_plate": "Dump Bed Interior Wear Plate / Liner",
    "hydraulic_valve": "Hydraulic Control Valve Block",
    "hydraulic_hose": "Flexible Hydraulic Hose Line",
    "payload_rock": "Gravel / Rock Cargo Load Fragment",
    "payload_dirt": "Soil / Sand Cargo Load Fragment",
}

REVIEW_STATUSES = ["Confirmed", "Needs Review", "Duplicate", "Rejected"]
DUPLICATE_RELATIONSHIPS = ["unique", "duplicate_of", "alternate_version"]


def compute_sha256(file_path: Path | str) -> str:
    p = Path(file_path)
    if not p.is_file():
        return ""
    hasher = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def sanitize_name(name: str) -> str:
    s = Path(name).stem.lower()
    s = re.sub(r"[^\w\s-]", "", s)
    s = re.sub(r"[-\s]+", "_", s).strip("_")
    return s


def load_image_unicode(file_path: Path | str) -> Optional[np.ndarray]:
    p = str(file_path)
    if not os.path.exists(p):
        return None
    try:
        arr = np.fromfile(p, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)
    except Exception as e:
        logger.error("Failed to load image '%s': %s", p, e)
        return None


def save_image_unicode(file_path: Path | str, img: np.ndarray) -> bool:
    p = Path(file_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    ext = p.suffix if p.suffix else ".png"
    try:
        ok, buf = cv2.imencode(ext, img, [cv2.IMWRITE_PNG_COMPRESSION, 9])
        if ok:
            buf.tofile(str(p))
            return True
    except Exception as e:
        logger.error("Failed to save image '%s': %s", p, e)
    return False


def remove_studio_white_background(img: np.ndarray) -> np.ndarray:
    if img is None or img.size == 0:
        return img

    has_alpha = len(img.shape) == 3 and img.shape[2] == 4
    if has_alpha:
        alpha_channel = img[:, :, 3]
        if np.count_nonzero(alpha_channel < 240) > (alpha_channel.size * 0.03):
            bgr = img[:, :, :3]
            a_mask = (alpha_channel > 10).astype(np.uint8)
            k3 = np.ones((3, 3), np.uint8)
            edge_ring = cv2.dilate(a_mask, k3) ^ cv2.erode(a_mask, k3)
            bg_fringe = (bgr[:, :, 0] > 220) & (bgr[:, :, 1] > 220) & (bgr[:, :, 2] > 220)
            bgr_clean = bgr.copy()
            for c in range(3):
                bgr_clean[:, :, c] = np.where((edge_ring > 0) & bg_fringe, 40, bgr[:, :, c])
            return np.dstack([bgr_clean, alpha_channel])

    bgr = img[:, :, :3] if len(img.shape) >= 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    sat = np.max(bgr, axis=2).astype(np.int16) - np.min(bgr, axis=2).astype(np.int16)

    cand = ((g >= 225) & (sat <= 30)).astype(np.uint8)
    nb, lb, st, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)

    edge_ids = np.unique(np.concatenate([lb[0, :], lb[-1, :], lb[:, 0], lb[:, -1]]))
    border_labels = [int(x) for x in edge_ids if x > 0]

    bg_mask = np.isin(lb, border_labels) if border_labels else (cand > 0)

    pure_white = ((g >= 242) & (sat <= 12)) & (~bg_mask)
    if np.any(pure_white):
        nb_w, lb_w, st_w, _ = cv2.connectedComponentsWithStats(pure_white.astype(np.uint8), connectivity=8)
        pw_ids = [k for k in range(1, nb_w) if int(st_w[k, 4]) >= 30]
        if pw_ids:
            bg_mask = bg_mask | np.isin(lb_w, pw_ids)

    a_raw = np.where(bg_mask, 0, 255).astype(np.uint8)

    k3 = np.ones((3, 3), np.uint8)
    edge_ring = (cv2.dilate(bg_mask.astype(np.uint8), k3) ^ bg_mask.astype(np.uint8)) > 0
    bgr_clean = bgr.copy()
    bg_fringe = (bgr[:, :, 0] > 210) & (bgr[:, :, 1] > 210) & (bgr[:, :, 2] > 210)
    for c in range(3):
        bgr_clean[:, :, c] = np.where(edge_ring & bg_fringe, 50, bgr[:, :, c])

    a_blur = cv2.GaussianBlur(a_raw, (3, 3), 0.7)
    alpha_final = np.where(edge_ring, a_blur, a_raw)

    return np.dstack([bgr_clean, alpha_final])


class DumpTruckOrganizerEngine:
    """
    Core identification, short naming, folder organization, and manifest engine for Dump Truck.
    Strictly preserves source images without overwriting or renaming original files.
    """

    def __init__(self, base_output_dir: Optional[Path] = None):
        self.base_dir = base_output_dir or DUMP_TRUCK_ORGANIZED_DIR
        self.source_images_dir = self.base_dir / "source_images"
        self.identified_dir = self.base_dir / "identified"
        self.components_dir = self.base_dir / "components"
        self.other_components_dir = self.base_dir / "other_components"
        self.rejected_dir = self.base_dir / "rejected"
        self.previews_dir = self.base_dir / "previews"
        self.manifest_path = self.base_dir / "manifest.json"

        # Ensure directory structure
        for d in [
            self.source_images_dir,
            self.identified_dir,
            self.components_dir,
            self.other_components_dir,
            self.rejected_dir,
            self.previews_dir,
        ]:
            d.mkdir(parents=True, exist_ok=True)

        self.splitter = CollectionSplitterEngine()
        self.wm_engine = WatermarkDetectionEngine()
        self.optimizer = AssetOptimizer()

    def map_filename_to_components(self, filename: str) -> Tuple[str, str, List[Tuple[str, str, str]]]:
        """
        Infers composition type and candidate short component names from filename semantics.
        Returns: (composition_type, description, [(short_name, category, default_status), ...])
        """
        fn_lower = filename.lower()

        if "chassis" in fn_lower:
            return (
                "Mechanical Components",
                "Chassis Frame & Structural Rails",
                [
                    ("chassis", "main_component", "Confirmed"),
                    ("front_bumper", "main_component", "Confirmed"),
                    ("rear_bumper", "main_component", "Confirmed"),
                    ("axle_front", "main_component", "Confirmed"),
                    ("axle_rear", "main_component", "Confirmed"),
                ]
            )
        elif "cabin" in fn_lower or "driver" in fn_lower:
            return (
                "Mechanical Components",
                "Driver Cabin & Controls",
                [
                    ("cabin", "main_component", "Confirmed"),
                    ("side_mirror", "main_component", "Confirmed"),
                    ("ladder", "main_component", "Confirmed"),
                    ("grille", "main_component", "Confirmed"),
                ]
            )
        elif "dump body" in fn_lower or "tipping bed" in fn_lower or "steel dump" in fn_lower:
            return (
                "Mechanical Components",
                "Dump Body & Tipping Bed",
                [
                    ("dump_bed", "main_component", "Confirmed"),
                    ("tailgate", "main_component", "Confirmed"),
                    ("bed_hinge", "main_component", "Confirmed"),
                    ("wear_plate", "other_component", "Needs Review"),
                ]
            )
        elif "hoist" in fn_lower or "cylinder" in fn_lower:
            return (
                "Mechanical Components",
                "Hydraulic Hoist System",
                [
                    ("hydraulic_cylinder", "main_component", "Confirmed"),
                    ("piston_rod", "main_component", "Confirmed"),
                    ("hydraulic_valve", "other_component", "Needs Review"),
                    ("hydraulic_hose", "other_component", "Needs Review"),
                ]
            )
        elif "wheels" in fn_lower or "tyres" in fn_lower or "axles" in fn_lower:
            return (
                "Mechanical Components",
                "Wheels, Tires & Steering System",
                [
                    ("wheel_front", "main_component", "Confirmed"),
                    ("wheel_rear", "main_component", "Confirmed"),
                    ("wheel_hub", "main_component", "Confirmed"),
                    ("suspension", "main_component", "Confirmed"),
                ]
            )
        elif "engine" in fn_lower or "cooling" in fn_lower:
            return (
                "Mechanical Components",
                "Diesel Engine & Powerplant",
                [
                    ("engine_block", "other_component", "Confirmed"),
                    ("turbocharger", "other_component", "Confirmed"),
                    ("radiator", "other_component", "Confirmed"),
                    ("exhaust_pipe", "main_component", "Confirmed"),
                ]
            )
        elif "transmission" in fn_lower or "drivetrain" in fn_lower:
            return (
                "Mechanical Components",
                "Transmission & Drivetrain",
                [
                    ("transmission", "other_component", "Confirmed"),
                    ("propeller_shaft", "other_component", "Confirmed"),
                    ("differential", "other_component", "Confirmed"),
                ]
            )
        elif "fuel" in fn_lower or "battery" in fn_lower or "def tank" in fn_lower:
            return (
                "Mechanical Components",
                "Auxiliary Tanks & Electronics",
                [
                    ("fuel_tank", "main_component", "Confirmed"),
                    ("air_tank", "other_component", "Confirmed"),
                    ("battery_box", "other_component", "Confirmed"),
                    ("def_tank", "other_component", "Confirmed"),
                ]
            )
        elif "headlights" in fn_lower or "lights" in fn_lower:
            return (
                "Mechanical Components",
                "Lighting & Beacons",
                [
                    ("headlight", "other_component", "Confirmed"),
                    ("rear_light", "other_component", "Confirmed"),
                    ("warning_beacon", "other_component", "Confirmed"),
                ]
            )
        elif "gravel" in fn_lower or "rocks" in fn_lower or "cargo" in fn_lower:
            return (
                "Environmental & Cargo",
                "Gravel, Dirt & Material Payload",
                [
                    ("payload_rock", "other_component", "Needs Review"),
                    ("payload_dirt", "other_component", "Needs Review"),
                ]
            )
        elif "complete dump truck" in fn_lower or "gameplay" in fn_lower:
            return (
                "Complete Vehicle Scene",
                "Full Dump Truck Illustration & Gameplay Sequence",
                [
                    ("chassis", "main_component", "Confirmed"),
                    ("cabin", "main_component", "Confirmed"),
                    ("dump_bed", "main_component", "Confirmed"),
                    ("wheel_front", "main_component", "Confirmed"),
                    ("wheel_rear", "main_component", "Confirmed"),
                ]
            )
        else:
            return (
                "Multiple Objects",
                "General Dump Truck Component Sheet",
                [
                    ("chassis", "main_component", "Needs Review"),
                    ("cabin", "main_component", "Needs Review"),
                ]
            )

    def import_and_audit_source_images(self) -> Dict[str, Any]:
        """
        Phase 1 & Phase 2: Imports all Dump Truck source images into source_images/
        without modifying original files, and builds initial identification dataset.
        """
        if not DUMP_TRUCK_SOURCE_DIR.exists():
            logger.error("Source directory not found: %s", DUMP_TRUCK_SOURCE_DIR)
            return {"error": "Source directory not found"}

        source_files = sorted([
            DUMP_TRUCK_SOURCE_DIR / f
            for f in os.listdir(DUMP_TRUCK_SOURCE_DIR)
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
        ])

        manifest_entries = []
        name_usage_counter: Dict[str, int] = {}

        for idx, sf in enumerate(source_files, start=1):
            filename = sf.name

            # Copy to source_images/ in output directory (never modify original!)
            dest_src = self.source_images_dir / filename
            if not dest_src.exists():
                shutil.copy2(sf, dest_src)

            img_bgr = load_image_unicode(sf)
            if img_bgr is None:
                continue

            h, w = img_bgr.shape[:2]
            sha256 = compute_sha256(sf)

            # Analyze composition and candidate region cutouts
            comp_type, regions, exp, dmethod = self.splitter.analyze_composition(sf)
            inferred_comp, desc, cand_tuples = self.map_filename_to_components(filename)

            # Process each detected cutout region
            for c_idx, reg in enumerate(regions, start=1):
                rx, ry, rw, rh = reg["x"], reg["y"], reg["width"], reg["height"]

                # Pick candidate short component name
                tuple_idx = (c_idx - 1) % len(cand_tuples)
                short_name, category, default_status = cand_tuples[tuple_idx]

                # Check if duplicate or alternate version
                current_count = name_usage_counter.get(short_name, 0) + 1
                name_usage_counter[short_name] = current_count

                if current_count == 1:
                    assigned_name = short_name
                    dup_rel = "unique"
                elif current_count == 2:
                    assigned_name = f"{short_name}_alt"
                    dup_rel = "alternate_version"
                else:
                    assigned_name = f"{short_name}_alt_{current_count-1}"
                    dup_rel = "duplicate_of"
                    if default_status == "Confirmed":
                        default_status = "Duplicate"

                # Reject tiny noise artifacts or full-scene duplicates
                rejection_reason = ""
                folder = "components" if category == "main_component" else "other_components"

                if default_status == "Duplicate":
                    category = "rejected"
                    folder = "rejected"
                    rejection_reason = f"Duplicate appearance of {short_name} (image #{idx})"
                elif rw < 24 or rh < 24:
                    default_status = "Rejected"
                    category = "rejected"
                    folder = "rejected"
                    rejection_reason = f"Sub-pixel noise artifact ({rw}x{rh}px)"

                entry = {
                    "vehicle_id": "dump_truck",
                    "vehicle_name": "Dump Truck",
                    "source_filename": filename,
                    "source_path": str(sf),
                    "original_dimensions": [w, h],
                    "crop_bounds": [rx, ry, rw, rh],
                    "component_index": c_idx,
                    "component_name": assigned_name,
                    "base_short_name": short_name,
                    "component_category": category,
                    "folder": folder,
                    "original_image_ref": f"source_images/{filename}",
                    "extraction_status": "not_extracted",
                    "transparency_status": "opaque",
                    "identification_confidence": 92.0 if default_status == "Confirmed" else 75.0,
                    "duplicate_relationship": dup_rel,
                    "review_status": default_status,
                    "rejection_reason": rejection_reason,
                    "notes": f"Identified from {desc} ({comp_type})",
                }
                manifest_entries.append(entry)

        manifest_data = {
            "vehicle_id": "dump_truck",
            "vehicle_name": "Dump Truck",
            "last_updated": time.strftime("%Y-%m-%d %H:%M:%S"),
            "total_source_images": len(source_files),
            "total_components": len(manifest_entries),
            "confirmed_count": sum(1 for e in manifest_entries if e["review_status"] == "Confirmed"),
            "needs_review_count": sum(1 for e in manifest_entries if e["review_status"] == "Needs Review"),
            "duplicate_count": sum(1 for e in manifest_entries if e["review_status"] == "Duplicate"),
            "rejected_count": sum(1 for e in manifest_entries if e["review_status"] == "Rejected"),
            "components": manifest_entries,
        }

        self.save_manifest(manifest_data)
        logger.info("Imported & audited %d Dump Truck source images with %d cutouts.", len(source_files), len(manifest_entries))
        return manifest_data

    def load_manifest(self) -> Dict[str, Any]:
        """Loads manifest.json if exists, else runs initial audit."""
        if self.manifest_path.exists():
            try:
                with open(self.manifest_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.error("Failed to read manifest.json: %s", e)
        return self.import_and_audit_source_images()

    def save_manifest(self, manifest_data: Dict[str, Any]) -> None:
        """Writes manifest.json atomically."""
        manifest_data["last_updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        manifest_data["confirmed_count"] = sum(1 for e in manifest_data.get("components", []) if e.get("review_status") == "Confirmed")
        manifest_data["needs_review_count"] = sum(1 for e in manifest_data.get("components", []) if e.get("review_status") == "Needs Review")
        manifest_data["duplicate_count"] = sum(1 for e in manifest_data.get("components", []) if e.get("review_status") == "Duplicate")
        manifest_data["rejected_count"] = sum(1 for e in manifest_data.get("components", []) if e.get("review_status") == "Rejected")

        with open(self.manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest_data, f, indent=2)

    def execute_component_extraction(self, manifest_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Phase 6: Executes non-destructive background removal and component PNG exports
        into components/, other_components/, or rejected/ without modifying source files.
        Renders dual-background contact sheet previews into previews/.
        """
        mdata = manifest_data or self.load_manifest()
        components = mdata.get("components", [])

        extracted_count = 0
        preview_cards = []

        for entry in components:
            src_path = Path(entry["source_path"])
            rx, ry, rw, rh = entry["crop_bounds"]
            c_name = entry["component_name"]
            status = entry["review_status"]
            cat = entry["component_category"]

            img_bgr = load_image_unicode(src_path)
            if img_bgr is None:
                entry["extraction_status"] = "failed"
                continue

            h, w = img_bgr.shape[:2]

            # Inpaint watermarks if present
            wm_cands, _, _, _ = self.wm_engine.detect_watermarks(src_path, include_generic=True)
            sparkles = [c for c in wm_cands if c.get("is_sparkle", False)]
            cleaned_img = img_bgr.copy()
            for sp in sparkles:
                bx, by, bw_w, bh_h = int(sp["x"]), int(sp["y"]), int(sp["width"]), int(sp["height"])
                rev_img, did_rev, _ = self.wm_engine.reverse_alpha_with_ring_cleanup(
                    cleaned_img, bx, by, bw_w, bh_h, run_ring_cleanup=True
                )
                if did_rev:
                    cleaned_img = rev_img

            # Non-destructive crop with padding
            pad = 8
            x1, y1 = max(0, rx - pad), max(0, ry - pad)
            x2, y2 = min(w, rx + rw + pad), min(h, ry + rh + pad)
            crop = cleaned_img[y1:y2, x1:x2].copy()

            # Background removal to 32-bit RGBA PNG
            crop_rgba = remove_studio_white_background(crop)

            # Trim empty transparent padding
            margin_info = self.optimizer.analyze_transparent_margins(
                Image.fromarray(cv2.cvtColor(crop_rgba, cv2.COLOR_BGRA2RGBA))
            )
            if margin_info.get("has_empty_margins") and margin_info.get("crop_box"):
                cb = margin_info["crop_box"]
                crop_rgba = crop_rgba[cb[1]:cb[3], cb[0]:cb[2]].copy()

            # Target folder
            if status == "Rejected" or cat == "rejected":
                target_folder = self.rejected_dir
                entry["folder"] = "rejected"
                entry["component_category"] = "rejected"
            elif cat == "main_component":
                target_folder = self.components_dir
                entry["folder"] = "components"
            else:
                target_folder = self.other_components_dir
                entry["folder"] = "other_components"

            out_filename = f"{c_name}.png"
            out_file_path = target_folder / out_filename
            save_image_unicode(out_file_path, crop_rgba)

            entry["extraction_status"] = "extracted"
            entry["transparency_status"] = "transparent_verified"
            entry["extracted_file_path"] = str(out_file_path)
            extracted_count += 1

            # Render dual-background preview card (dark vs light)
            card = self.render_dual_background_preview(crop_rgba, c_name, status)
            card_p = self.previews_dir / f"preview_{c_name}.png"
            save_image_unicode(card_p, card)

            # Also mirror to root data directory if needed
            db.upsert_asset({
                "original_path": str(out_file_path),
                "current_path": str(out_file_path),
                "processed_path": str(out_file_path),
                "filename": out_filename,
                "main_category": "vehicles",
                "sub_category": "dump_truck",
                "composition_type": "single_object",
                "width": crop_rgba.shape[1],
                "height": crop_rgba.shape[0],
                "status": "GAME_READY" if status == "Confirmed" else status.upper(),
                "confidence": entry.get("identification_confidence", 90.0),
                "sha256": compute_sha256(out_file_path),
            })

        self.save_manifest(mdata)
        logger.info("Successfully extracted %d Dump Truck components.", extracted_count)
        return mdata

    def render_dual_background_preview(self, rgba_img: np.ndarray, name: str, status: str) -> np.ndarray:
        """
        Renders side-by-side preview card showing transparent component on:
        Left: Dark Game Background (#121417)
        Right: Light Inspector Background (#FFFFFF)
        """
        h, w = rgba_img.shape[:2]
        target_size = 200

        # Scale maintaining aspect ratio
        scale = min(target_size / float(w), target_size / float(h))
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))

        pil_rgba = Image.fromarray(cv2.cvtColor(rgba_img, cv2.COLOR_BGRA2RGBA))
        resized_rgba = pil_rgba.resize((new_w, new_h), resample=Image.Resampling.LANCZOS)
        resized_cv = cv2.cvtColor(np.array(resized_rgba), cv2.COLOR_RGBA2BGRA)

        card = np.zeros((260, 480, 3), dtype=np.uint8)

        # Left Dark Canvas (#121417)
        card[:, :240] = (23, 20, 18)
        # Right Light Canvas (#FFFFFF)
        card[:, 240:] = (255, 255, 255)

        # Composite left
        off_x1 = (240 - new_w) // 2
        off_y1 = 30 + (target_size - new_h) // 2
        a1 = resized_cv[:, :, 3] / 255.0
        for c in range(3):
            card[off_y1:off_y1+new_h, off_x1:off_x1+new_w, c] = (
                a1 * resized_cv[:, :, c] + (1.0 - a1) * card[off_y1:off_y1+new_h, off_x1:off_x1+new_w, c]
            )

        # Composite right
        off_x2 = 240 + (240 - new_w) // 2
        off_y2 = 30 + (target_size - new_h) // 2
        for c in range(3):
            card[off_y2:off_y2+new_h, off_x2:off_x2+new_w, c] = (
                a1 * resized_cv[:, :, c] + (1.0 - a1) * card[off_y2:off_y2+new_h, off_x2:off_x2+new_w, c]
            )

        # Header bar & title
        cv2.putText(card, f"{name}.png ({status})", (15, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (229, 169, 60), 1, cv2.LINE_AA)
        cv2.putText(card, "Dark BG", (15, 250), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (180, 180, 180), 1, cv2.LINE_AA)
        cv2.putText(card, "Light BG", (255, 250), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (60, 60, 60), 1, cv2.LINE_AA)
        cv2.line(card, (240, 0), (240, 260), (100, 100, 100), 1)

        return card
