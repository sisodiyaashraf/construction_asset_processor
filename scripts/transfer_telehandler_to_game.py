"""
Transfer Telehandler Assets to Construction Simulator (Flutter Game Project)
Construction Asset Processor

Transfers clean master RGBA images, split component cutouts, and metadata manifest
from output/prepared_sprites/telehandler/ to:
C:\\Users\\sk\\Desktop\\ashrafprojects\\construction_simulator\\assets
"""

import json
import logging
import os
import shutil
import sys
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("TransferTelehandler")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PREPARED_DIR = PROJECT_ROOT / "output" / "prepared_sprites" / "telehandler"

FLUTTER_PROJECT_DIR = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")
FLUTTER_ASSETS_DIR = FLUTTER_PROJECT_DIR / "assets"
PUBSPEC_PATH = FLUTTER_PROJECT_DIR / "pubspec.yaml"


def transfer_assets() -> None:
    if not PREPARED_DIR.exists():
        logger.error("Prepared telehandler output directory not found: %s", PREPARED_DIR)
        return

    if not FLUTTER_PROJECT_DIR.exists():
        logger.error("Flutter project directory not found: %s", FLUTTER_PROJECT_DIR)
        return

    # Target directories inside construction_simulator
    target_masters_dir = FLUTTER_ASSETS_DIR / "images" / "vehicles" / "telehandler" / "masters"
    target_components_dir = FLUTTER_ASSETS_DIR / "images" / "vehicles" / "telehandler" / "components"
    target_metadata_dir = FLUTTER_ASSETS_DIR / "metadata" / "vehicles" / "telehandler"

    for d in [target_masters_dir, target_components_dir, target_metadata_dir]:
        d.mkdir(parents=True, exist_ok=True)

    # 1. Transfer Master RGBA Assets
    src_masters_dir = PREPARED_DIR / "masters"
    master_files = list(src_masters_dir.glob("*.png")) if src_masters_dir.exists() else []
    logger.info("Transferring %d master RGBA assets to %s...", len(master_files), target_masters_dir)

    copied_masters = 0
    for mf in master_files:
        dest = target_masters_dir / mf.name
        shutil.copy2(mf, dest)
        copied_masters += 1

    # 2. Transfer Component Cutouts
    src_cutouts_dir = PREPARED_DIR / "cutouts"
    cutout_files = list(src_cutouts_dir.glob("*.png")) if src_cutouts_dir.exists() else []
    logger.info("Transferring %d component cutouts to %s...", len(cutout_files), target_components_dir)

    copied_cutouts = 0
    for cf in cutout_files:
        dest = target_components_dir / cf.name
        shutil.copy2(cf, dest)
        copied_cutouts += 1

    # 3. Transfer Metadata Manifest & Report
    src_reports_dir = PREPARED_DIR / "reports"
    manifest_src = src_reports_dir / "telehandler_manifest.json"
    if manifest_src.exists():
        shutil.copy2(manifest_src, target_metadata_dir / "telehandler_manifest.json")
        logger.info("Transferred metadata manifest to %s", target_metadata_dir / "telehandler_manifest.json")

    report_src = src_reports_dir / "TELEHANDLER_ASSET_REPORT.md"
    if report_src.exists():
        shutil.copy2(report_src, target_metadata_dir / "TELEHANDLER_ASSET_REPORT.md")

    # 4. Update pubspec.yaml in construction_simulator if needed
    update_pubspec_yaml()

    logger.info("=" * 60)
    logger.info("SUCCESSFULLY TRANSFERRED TELEHANDLER ASSETS TO CONSTRUCTER SIMULATER!")
    logger.info("Masters: %d | Cutouts/Components: %d", copied_masters, copied_cutouts)
    logger.info("Flutter Assets Target: %s", target_components_dir.parent)
    logger.info("=" * 60)


def update_pubspec_yaml() -> None:
    if not PUBSPEC_PATH.exists():
        logger.warning("pubspec.yaml not found at %s", PUBSPEC_PATH)
        return

    with open(PUBSPEC_PATH, "r", encoding="utf-8") as f:
        content = f.read()

    new_asset_entries = [
        "    - assets/images/vehicles/telehandler/",
        "    - assets/images/vehicles/telehandler/masters/",
        "    - assets/images/vehicles/telehandler/components/",
        "    - assets/metadata/vehicles/telehandler/",
    ]

    added_count = 0
    lines = content.splitlines()
    updated_lines = []

    in_assets_sec = False
    inserted = False

    for line in lines:
        updated_lines.append(line)
        if line.strip() == "assets:":
            in_assets_sec = True
        elif in_assets_sec and not inserted:
            # Check entries to add
            for entry in new_asset_entries:
                if entry.strip() not in content:
                    updated_lines.append(entry)
                    added_count += 1
            inserted = True

    if added_count > 0:
        with open(PUBSPEC_PATH, "w", encoding="utf-8") as f:
            f.write("\n".join(updated_lines) + "\n")
        logger.info("Updated pubspec.yaml with %d new Telehandler asset folder entries.", added_count)
    else:
        logger.info("pubspec.yaml already includes all Telehandler asset folder entries.")


if __name__ == "__main__":
    transfer_assets()
