"""
Dump Truck Export Package Verifier & Package Builder (Phase 8 Preparation)
Construction Asset Processor

Prepares a verified export package containing ONLY approved, extracted, transparent PNG components:
output/prepared_sprites/dump_truck/export_package/
├── components/         (Main vehicle components: chassis, cabin, dump_bed, tailgate, wheel_front, etc.)
├── other_components/   (Auxiliary parts: engine_block, radiator, transmission, air_tank, lights, etc.)
└── manifest.json       (Verified export manifest)

STRICT RESTRICTION: Does NOT transfer assets into Flutter project until explicit user approval.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image

from app.config import OUTPUT_DIR, ROOT_DIR
from core.dump_truck_organizer_engine import DumpTruckOrganizerEngine

logger = logging.getLogger("AssetProcessor.DumpTruckExportPackager")


class DumpTruckExportPackager:
    """Prepares and verifies export package for Dump Truck assets."""

    def __init__(self):
        self.engine = DumpTruckOrganizerEngine()
        self.output_base = OUTPUT_DIR / "prepared_sprites" / "dump_truck"
        self.export_package_dir = self.output_base / "export_package"
        self.pkg_components_dir = self.export_package_dir / "components"
        self.pkg_other_components_dir = self.export_package_dir / "other_components"
        self.pkg_manifest_path = self.export_package_dir / "manifest.json"

        for d in [self.pkg_components_dir, self.pkg_other_components_dir]:
            d.mkdir(parents=True, exist_ok=True)

    def verify_and_build_package(self) -> Dict[str, Any]:
        """
        Filters manifest for ONLY confirmed/approved components with verified transparency.
        Copies approved files to export_package/ structure ready for Flutter transfer.
        """
        manifest_data = self.engine.load_manifest()
        all_components = manifest_data.get("components", [])

        # Filter ONLY approved / confirmed components
        approved_components = []
        verified_components_count = 0
        verified_other_count = 0

        for comp in all_components:
            status = comp.get("review_status")
            cat = comp.get("component_category")
            ext_status = comp.get("extraction_status")

            # Must be Confirmed and extracted
            if status != "Confirmed" or ext_status != "extracted":
                continue

            c_name = comp.get("component_name")
            folder = comp.get("folder")
            src_file_path = Path(comp.get("extracted_file_path") or (self.output_base / folder / f"{c_name}.png"))

            if not src_file_path.exists():
                logger.warning("Extracted component file missing: %s", src_file_path)
                continue

            # Verify image opens & transparency exists
            img = cv2.imdecode(np.fromfile(str(src_file_path), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
            if img is None or len(img.shape) != 3 or img.shape[2] != 4:
                logger.warning("Extracted component lacks 32-bit RGBA transparency: %s", src_file_path)
                continue

            alpha = img[:, :, 3]
            if np.count_nonzero(alpha < 240) < (alpha.size * 0.02):
                logger.warning("Extracted component lacks transparent background: %s", src_file_path)
                continue

            # Copy to verified export_package directory
            if cat == "main_component":
                dest_p = self.pkg_components_dir / f"{c_name}.png"
                verified_components_count += 1
            else:
                dest_p = self.pkg_other_components_dir / f"{c_name}.png"
                verified_other_count += 1

            shutil.copy2(src_file_path, dest_p)

            clean_entry = dict(comp)
            clean_entry["export_package_path"] = str(dest_p.relative_to(self.export_package_dir))
            approved_components.append(clean_entry)

        export_manifest = {
            "vehicle_id": "dump_truck",
            "vehicle_name": "Dump Truck",
            "package_created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "verified_main_components_count": verified_components_count,
            "verified_other_components_count": verified_other_count,
            "total_verified_export_components": len(approved_components),
            "target_flutter_path": r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator\assets\images\vehicles\dump_truck",
            "components": approved_components,
        }

        with open(self.pkg_manifest_path, "w", encoding="utf-8") as f:
            json.dump(export_manifest, f, indent=2)

        logger.info(
            "Built verified Dump Truck export package with %d main components and %d other components.",
            verified_components_count, verified_other_count
        )
        return export_manifest
