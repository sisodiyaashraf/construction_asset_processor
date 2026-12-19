"""
Stage 13 Approved Export Engine
Construction Asset Processor

Transfers approved excavator components to the Flutter + Flame game project:
Target Directory: C:\\Users\\sk\\Desktop\\ashrafprojects\\construction_simulator\\assets\\images
Subfolders:
- excavator/
- components/
- environment/
- terrain/
- metadata/

Safety & Project Separation Guarantees:
- Never modifies original source images.
- Only exports user-approved components (approval_status == 'Approved').
- Strictly preserves Flutter Dart code, architecture, and pubspec.yaml (ZERO modifications).
- Generates structured export manifest: stage13_export_manifest.json.
- Verifies every exported file by re-opening and validating PNG integrity.
"""

from __future__ import annotations

import json
import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from app.config import ROOT_DIR
from core.database import db
from core.excavator_component_extractor import (
    CANONICAL_COMPONENT_FILENAMES,
    EXCAVATOR_TARGET_COMPONENTS,
    build_component_availability_table,
)
from core.excavator_prep_engine import compute_sha256

logger = logging.getLogger("AssetProcessor.Stage13ExportEngine")

DEFAULT_FLUTTER_ASSETS_DIR = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator\assets\images")
DEFAULT_FLUTTER_COMPONENTS_DIR = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator\assets\images\excavator\components")
DEFAULT_FLUTTER_METADATA_DIR = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator\assets\metadata\excavator_components")

# Subfolder category mapping
COMPONENT_SUBFOLDER_MAP: Dict[str, str] = {
    "complete_excavator": "excavator",
    "undercarriage": "excavator",
    "chassis": "excavator",
    "cabin": "excavator",
    "boom": "components",
    "stick": "components",
    "bucket": "components",
    "hydraulic_cylinder": "components",
    "hydraulic_rod": "components",
    "background": "environment",
    "terrain": "terrain",
    "other": "components",
}


class Stage13ExportEngine:
    """Safely deploys approved assets into the Flutter + Flame game project directory."""

    def __init__(self, target_base_dir: Optional[Path | str] = None):
        self.target_base_dir = Path(target_base_dir) if target_base_dir else DEFAULT_FLUTTER_ASSETS_DIR

    def prepare_export_plan(
        self,
        approved_components: List[Dict[str, Any]],
        destination_override: Optional[Path | str] = None
    ) -> List[Dict[str, Any]]:
        """
        Generate preview plan of proposed exports without touching disk.
        """
        target_dir = Path(destination_override) if destination_override else self.target_base_dir
        plan = []

        for comp in approved_components:
            comp_type = comp.get("component_type", "other")
            subfolder = COMPONENT_SUBFOLDER_MAP.get(comp_type, "components")
            dest_folder = target_dir / subfolder

            source_file = comp.get("export_path") or comp.get("source_path")
            src_p = Path(source_file) if source_file else Path("unknown.png")

            target_filename = src_p.name if src_p.name else f"excavator_{comp_type}_{comp.get('id')}.png"
            dest_path = dest_folder / target_filename

            plan.append({
                "component_id": comp.get("id"),
                "component_name": comp.get("component_name", target_filename),
                "component_type": comp_type,
                "subfolder": subfolder,
                "source_file": str(src_p),
                "dest_path": str(dest_path),
                "pivot_norm": (comp.get("pivot_norm_x", 0.5), comp.get("pivot_norm_y", 0.5)),
                "dimensions": (comp.get("export_width", 0), comp.get("export_height", 0)),
                "approval_status": comp.get("approval_status", "Pending"),
                "already_exists": dest_path.exists(),
            })

        return plan

    def execute_export(
        self,
        approved_components: List[Dict[str, Any]],
        destination_override: Optional[Path | str] = None
    ) -> Tuple[bool, Dict[str, Any], str]:
        """
        Execute export of approved components:
        1. Validate approval status (reject unapproved).
        2. Create canonical mobile folders.
        3. Copy image files.
        4. Validate every copied file.
        5. Write stage13_export_manifest.json to metadata/ subfolder.
        6. Record export job in SQLite database.
        """
        target_dir = Path(destination_override) if destination_override else self.target_base_dir

        # Filter strictly for approved components
        valid_items = [c for c in approved_components if c.get("approval_status") == "Approved"]
        if not valid_items:
            return False, {}, "No approved components to export. Only approved components may be exported."

        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            for sub in ("excavator", "components", "environment", "terrain", "metadata"):
                (target_dir / sub).mkdir(parents=True, exist_ok=True)

            exported_records: List[Dict[str, Any]] = []
            errors: List[str] = []

            for comp in valid_items:
                comp_type = comp.get("component_type", "other")
                subfolder = COMPONENT_SUBFOLDER_MAP.get(comp_type, "components")
                dest_folder = target_dir / subfolder

                src_str = comp.get("export_path") or comp.get("source_path")
                if not src_str or not Path(src_str).is_file():
                    errors.append(f"Component {comp.get('id')} source file missing: {src_str}")
                    continue

                src_p = Path(src_str)
                dest_filename = src_p.name
                dest_p = dest_folder / dest_filename

                # Avoid destructive overwrites by appending suffix if not identical
                if dest_p.exists() and dest_p.resolve() != src_p.resolve():
                    dest_hash = compute_sha256(dest_p)
                    src_hash = compute_sha256(src_p)
                    if dest_hash != src_hash:
                        stem = src_p.stem
                        suffix = src_p.suffix
                        idx = 1
                        while (dest_folder / f"{stem}_{idx:02d}{suffix}").exists():
                            idx += 1
                        dest_p = dest_folder / f"{stem}_{idx:02d}{suffix}"

                # Copy file if source and dest are different paths
                if dest_p.resolve() != src_p.resolve():
                    shutil.copy2(src_p, dest_p)

                # Validate copied file opens successfully
                try:
                    with Image.open(dest_p) as pil_test:
                        w, h = pil_test.size
                        pil_test.verify()
                except Exception as e:
                    errors.append(f"Export validation failed on {dest_p.name}: {str(e)}")
                    continue

                # Relative asset path for Flame loader
                rel_path = f"images/{subfolder}/{dest_p.name}"

                exported_records.append({
                    "component_id": comp.get("id"),
                    "component_name": comp.get("component_name", dest_p.stem),
                    "component_type": comp_type,
                    "subfolder": subfolder,
                    "filename": dest_p.name,
                    "relative_asset_path": rel_path,
                    "export_path": str(dest_p),
                    "source_path": comp.get("source_path", ""),
                    "source_hash": comp.get("source_hash", ""),
                    "file_hash": compute_sha256(dest_p),
                    "dimensions": {"width": w, "height": h},
                    "pivot": {
                        "normalized_x": comp.get("pivot_norm_x", 0.5),
                        "normalized_y": comp.get("pivot_norm_y", 0.5),
                        "pixel_x": comp.get("pivot_pixel_x", 0),
                        "pixel_y": comp.get("pivot_pixel_y", 0),
                        "status": comp.get("pivot_status", "Verified"),
                    },
                    "flame_loading_code": f"final sprite = await Sprite.load('{rel_path}');",
                })

            # Generate export manifest
            manifest = {
                "manifest_version": "1.0.0",
                "export_stage": "Stage 13 Excavator Asset Preparation",
                "export_timestamp": datetime.now().isoformat(),
                "destination_dir": str(target_dir),
                "total_components_exported": len(exported_records),
                "components": exported_records,
                "subfolder_summary": {
                    "excavator": sum(1 for r in exported_records if r["subfolder"] == "excavator"),
                    "components": sum(1 for r in exported_records if r["subfolder"] == "components"),
                    "environment": sum(1 for r in exported_records if r["subfolder"] == "environment"),
                    "terrain": sum(1 for r in exported_records if r["subfolder"] == "terrain"),
                }
            }

            manifest_path = target_dir / "metadata" / "stage13_export_manifest.json"
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=2)

            # Record job in database
            job_id = db.record_stage13_export_job({
                "destination_path": str(target_dir),
                "components_count": len(exported_records),
                "manifest_path": str(manifest_path),
                "status": "completed" if not errors else "completed_with_warnings",
                "details_json": json.dumps({
                    "exported_count": len(exported_records),
                    "error_count": len(errors),
                    "errors": errors,
                })
            })

            summary = {
                "job_id": job_id,
                "exported_count": len(exported_records),
                "manifest_path": str(manifest_path),
                "target_directory": str(target_dir),
                "errors": errors,
            }

            msg = f"Export completed: {len(exported_records)} approved components deployed to {target_dir}."
            if errors:
                msg += f" ({len(errors)} warnings encountered)."

            return True, summary, msg

        except Exception as e:
            logger.error("Stage 13 Export execution error: %s", e, exc_info=True)
            return False, {}, f"Export execution failed: {str(e)}"

    def export_excavator_components(
        self,
        components: List[Dict[str, Any]],
        images_dest: Optional[Path | str] = None,
        metadata_dest: Optional[Path | str] = None,
        allow_overwrite: bool = False,
        manual_confirmation: bool = False,
        metadata_by_type: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Tuple[bool, Dict[str, Any], str]:
        """
        Stage 13.3 Canonical Excavator Component Export:
        - Requires explicit manual confirmation (`manual_confirmation=True`).
        - Exports ONLY approved and available components (never exports Pending/Rejected/Unavailable).
        - Uses canonical portable filenames (`excavator_undercarriage.png`, ..., `excavator_piston_rod.png`).
        - Writes PNGs to `assets/images/excavator/components/` and individual JSONs +
          `excavator_components_manifest.json` to `assets/metadata/excavator_components/`.
        - Refuses to overwrite existing files unless `allow_overwrite=True`.
        - Never touches Flutter Dart files or `pubspec.yaml`.
        """
        if not manual_confirmation:
            return (
                False,
                {},
                "Export blocked: explicit manual user confirmation is required before deploying to Flutter.",
            )

        img_dir = Path(images_dest) if images_dest else DEFAULT_FLUTTER_COMPONENTS_DIR
        meta_dir = Path(metadata_dest) if metadata_dest else DEFAULT_FLUTTER_METADATA_DIR
        meta_map = metadata_by_type or {}

        valid_items = [
            c for c in components
            if c.get("approval_status") == "Approved" and not c.get("is_unavailable")
        ]
        rejected_or_unapproved = [
            c.get("component_type", "unknown")
            for c in components
            if c.get("approval_status") != "Approved" or c.get("is_unavailable")
        ]

        if not valid_items:
            return (
                False,
                {"skipped": rejected_or_unapproved},
                "Export aborted: zero approved, available components selected.",
            )

        try:
            img_dir.mkdir(parents=True, exist_ok=True)
            meta_dir.mkdir(parents=True, exist_ok=True)

            exported: List[Dict[str, Any]] = []
            skipped: List[Dict[str, str]] = []
            errors: List[str] = []

            for ctype in rejected_or_unapproved:
                skipped.append({"component_type": ctype, "reason": "Unapproved or Unavailable"})

            for comp in valid_items:
                ctype = comp.get("component_type", "other")
                canonical_name = CANONICAL_COMPONENT_FILENAMES.get(
                    ctype, comp.get("output_filename") or f"excavator_{ctype}.png"
                )
                src_str = comp.get("export_path") or comp.get("source_path")
                if not src_str or not Path(src_str).is_file():
                    errors.append(f"Source PNG missing for '{ctype}': {src_str}")
                    continue

                src_p = Path(src_str)
                dest_img = img_dir / canonical_name
                if dest_img.exists() and not allow_overwrite:
                    skipped.append({
                        "component_type": ctype,
                        "reason": f"Destination already exists without overwrite confirmation: {dest_img.name}",
                    })
                    continue

                # Copy PNG
                if dest_img.resolve() != src_p.resolve():
                    shutil.copy2(src_p, dest_img)

                # Verify copied PNG integrity & RGBA alpha
                try:
                    with Image.open(dest_img) as pil_test:
                        img_format = pil_test.format
                        img_mode = pil_test.mode
                        w, h = pil_test.size
                        pil_test.verify()
                    if img_format != "PNG" or img_mode not in ("RGBA", "LA"):
                        errors.append(f"Exported file {dest_img.name} invalid PNG/alpha ({img_format}, {img_mode}).")
                        continue
                except Exception as exc:
                    errors.append(f"Export validation failed for {dest_img.name}: {exc}")
                    continue

                # Build portable per-component metadata JSON
                rich_meta = dict(meta_map.get(ctype, {}))
                if not rich_meta:
                    json_candidate = Path(str(src_p)).with_suffix(".json")
                    if json_candidate.is_file():
                        try:
                            with open(json_candidate, "r", encoding="utf-8") as mf:
                                rich_meta = json.load(mf)
                        except Exception:
                            rich_meta = {}

                exported_hash = compute_sha256(dest_img)
                src_orig_path = comp.get("source_path") or rich_meta.get("source_image_path", "")
                comp_meta = {
                    **rich_meta,
                    "component_name": comp.get("component_name", rich_meta.get("component_name", ctype)),
                    "component_type": ctype,
                    "source_image_id": comp.get("asset_id", rich_meta.get("source_image_id")),
                    "source_filename": Path(src_orig_path).name if src_orig_path else rich_meta.get("source_filename", ""),
                    "output_filename": canonical_name,
                    "flutter_asset_path": f"assets/images/excavator/components/{canonical_name}",
                    "flame_load_path": f"excavator/components/{canonical_name}",
                    "width": w,
                    "height": h,
                    "pivot_norm_x": round(float(comp.get("pivot_norm_x", rich_meta.get("pivot_norm_x", 0.5))), 4),
                    "pivot_norm_y": round(float(comp.get("pivot_norm_y", rich_meta.get("pivot_norm_y", 0.5))), 4),
                    "pivot_pixel_x": int(comp.get("pivot_pixel_x", rich_meta.get("pivot_pixel_x", round(w * 0.5)))),
                    "pivot_pixel_y": int(comp.get("pivot_pixel_y", rich_meta.get("pivot_pixel_y", round(h * 0.5)))),
                    "facing_direction": comp.get("facing_direction", rich_meta.get("facing_direction", "right")),
                    "component_status": comp.get("component_status", rich_meta.get("component_status", "Available (Clean)")),
                    "qa_status": comp.get("qa_status", rich_meta.get("qa_status", "Pass")),
                    "approval_status": "Approved",
                    "exported_sha256": exported_hash,
                    "exported_at": datetime.now().isoformat(),
                }

                meta_file = meta_dir / f"{Path(canonical_name).stem}.json"
                if meta_file.exists() and not allow_overwrite:
                    skipped.append({
                        "component_type": ctype,
                        "reason": f"Metadata already exists without overwrite confirmation: {meta_file.name}",
                    })
                    continue

                with open(meta_file, "w", encoding="utf-8") as mf:
                    json.dump(comp_meta, mf, indent=2)

                exported.append({
                    "component_type": ctype,
                    "output_filename": canonical_name,
                    "metadata_filename": meta_file.name,
                    "flutter_asset_path": f"assets/images/excavator/components/{canonical_name}",
                    "dimensions": {"width": w, "height": h},
                    "pivot_norm_x": comp_meta["pivot_norm_x"],
                    "pivot_norm_y": comp_meta["pivot_norm_y"],
                    "pivot_pixel_x": comp_meta["pivot_pixel_x"],
                    "pivot_pixel_y": comp_meta["pivot_pixel_y"],
                    "secondary_pivots": comp_meta.get("secondary_pivots", {}),
                    "source_image_id": comp_meta["source_image_id"],
                    "source_filename": comp_meta["source_filename"],
                    "qa_status": comp_meta["qa_status"],
                    "component_status": comp_meta["component_status"],
                    "sha256": exported_hash,
                })

            availability = build_component_availability_table(components)
            manifest = {
                "manifest_version": "13.3.0",
                "export_stage": "Stage 13.3 Excavator Component Extraction & Flutter Asset Preparation",
                "export_timestamp": datetime.now().isoformat(),
                "images_directory": str(img_dir),
                "metadata_directory": str(meta_dir),
                "reference_complete_excavator": "assets/images/excavator/excavator_custom_manual_name.png",
                "target_component_order": EXCAVATOR_TARGET_COMPONENTS,
                "exported_count": len(exported),
                "components": exported,
                "availability_table": availability,
                "skipped": skipped,
                "errors": errors,
            }

            manifest_path = meta_dir / "excavator_components_manifest.json"
            with open(manifest_path, "w", encoding="utf-8") as mf:
                json.dump(manifest, mf, indent=2)

            job_id = db.record_stage13_export_job({
                "destination_path": str(img_dir),
                "components_count": len(exported),
                "manifest_path": str(manifest_path),
                "status": "completed" if not errors and exported else ("blocked" if not exported else "completed_with_warnings"),
                "details_json": json.dumps({
                    "exported_count": len(exported),
                    "skipped_count": len(skipped),
                    "errors": errors,
                }),
            })

            summary = {
                "job_id": job_id,
                "exported_count": len(exported),
                "exported": exported,
                "skipped": skipped,
                "errors": errors,
                "images_directory": str(img_dir),
                "metadata_directory": str(meta_dir),
                "manifest_path": str(manifest_path),
            }
            if not exported and errors:
                return False, summary, f"Export failed: {'; '.join(errors)}"
            msg = f"Stage 13.3 Export: {len(exported)} approved component(s) exported, {len(skipped)} skipped."
            return True, summary, msg

        except Exception as exc:
            logger.error("Stage 13.3 Component Export error: %s", exc, exc_info=True)
            return False, {}, f"Export execution failed: {exc}"
