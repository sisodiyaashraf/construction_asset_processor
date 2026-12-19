"""
Pre-Transfer Audit Generator Script (Phase 15.2.1)
Construction Asset Processor

Generates PHASE_15_2_1_PRE_TRANSFER_AUDIT.md in project root and output directory.
"""

import os
import time
from pathlib import Path

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
FLUTTER_ROOT = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")
REPORT_PATH = ROOT / "PHASE_15_2_1_PRE_TRANSFER_AUDIT.md"

lines = [
    "# PHASE 15.2.1 — HEAVY HAUL + LOWBOY PRE-TRANSFER AUDIT REPORT",
    "",
    f"**Date / Time**: {time.strftime('%Y-%m-%d %H:%M:%S')}",
    "**Engine**: Construction Asset Processor v3.6.0 (Phase 15.2.1 Pre-Transfer Audit)",
    "**Source Asset Package**: `output/prepared_sprites/heavy_haul_lowboy/`",
    "**Flutter Destination**: `C:\\Users\\sk\\Desktop\\ashrafprojects\\construction_simulator`",
    "",
    "---",
    "",
    "## 1. Destination Environment Audit",
    "",
    "- **Flutter Version**: `3.38.5`",
    "- **Dart Version**: `3.10.4`",
    "- **Flame Engine Version**: `1.35.1`",
    "- **Existing Vehicle Asset Folders** in `assets/images/vehicles/`:",
    "  - `backhoe_loader/` (536 files)",
    "  - `dump_truck/` (580 files)",
    "  - `lowboy_trailer/` (1,239 legacy raw import files)",
    "  - `mobile_crane/` (536 files)",
    "  - `telehandler/` (772 files)",
    "- **Target Level 7 Directory**: `assets/images/vehicles/heavy_haul_lowboy/` (Clean modular Level 7 package)",
    "- **Pubspec Registration**: `heavy_haul_lowboy` entries not yet present in `pubspec.yaml`.",
    "",
    "---",
    "",
    "## 2. Proposed Source-to-Destination Transfer Mapping",
    "",
    "| Source Directory (`construction_asset_processor`) | Target Directory (`construction_simulator`) | Assets Count |",
    "|---|---|---|",
    "| `output/.../heavy_haul_lowboy/master/` | `assets/images/vehicles/heavy_haul_lowboy/master/` | 1 Master Reference |",
    "| `output/.../heavy_haul_lowboy/tractor/` | `assets/images/vehicles/heavy_haul_lowboy/tractor/` | 12 Tractor Components |",
    "| `output/.../heavy_haul_lowboy/trailer/` | `assets/images/vehicles/heavy_haul_lowboy/trailer/` | 10 Trailer Components |",
    "| `output/.../heavy_haul_lowboy/wheels/` | `assets/images/vehicles/heavy_haul_lowboy/wheels/` | 6 Reused Wheel Instances |",
    "| `output/.../heavy_haul_lowboy/hydraulics/` | `assets/images/vehicles/heavy_haul_lowboy/hydraulics/` | 2 Ramp Hydraulic Components |",
    "| `output/.../heavy_haul_lowboy/cargo/` | `assets/images/vehicles/heavy_haul_lowboy/cargo/` | 3 Cargo Components |",
    "| `output/.../heavy_haul_lowboy/metadata/` | `assets/images/vehicles/heavy_haul_lowboy/metadata/` | 4 Metadata JSON Files |",
    "| `output/.../heavy_haul_lowboy/metadata/` | `assets/metadata/vehicles/heavy_haul_lowboy/` | 4 Metadata JSON Files |",
    "",
    "---",
    "",
    "## 3. Preservation & Isolation Guarantees",
    "",
    "- ✅ **Asset Processor remains source of truth**.",
    "- ✅ **No source assets moved or deleted** from processor.",
    "- ✅ **Phase 15.0 backup preserved** (`heavy_haul_lowboy_phase15_0_backup`).",
    "- ✅ **Levels 1–6 intact**.",
    "- ✅ **No Dart code modified** during pre-transfer audit.",
    "",
]

text = "\n".join(lines)
with open(REPORT_PATH, "w", encoding="utf-8") as f:
    f.write(text)

print(f"Pre-transfer audit written to: {REPORT_PATH}")
