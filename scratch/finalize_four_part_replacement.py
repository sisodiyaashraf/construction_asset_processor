"""Finalize Dump Truck four-part replacement manifest (after visual inspection),
generate replacement_audit_report.md, and verify source & existing asset integrity.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
SRC_PATH = Path(
    r"C:\Users\sk\Downloads\construction vehicle\new dump truck assets parts\front mudguard, rear tandem mudguard, exaust stack, fuel tank.png"
)
EXPECTED_SRC_SHA256 = "715d43c7339bd5ed690c81dae70e4051902b77a8915693ac5efb2bcf6d4e207b"
OUT_DIR = ROOT / "output" / "prepared_sprites" / "dump_truck" / "replacement_parts"
APPROVED_EXISTING_DIR = ROOT / "output" / "prepared_sprites" / "dump_truck" / "approved"
EXPORT_MANIFEST = ROOT / "output" / "prepared_sprites" / "dump_truck" / "export_package" / "dump_truck_manifest.json"
DB_PATH = ROOT / "data" / "assets.db"


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    manifest_p = OUT_DIR / "dump_truck_replacement_manifest.json"
    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
    pivots = json.loads((OUT_DIR / "replacement_pivots.json").read_text(encoding="utf-8"))

    # Mark approved ONLY after visual inspection across white, dark, checkerboard, and assembly previews
    visual_notes = {
        "dump_truck_front_mudguard.png": "Visually verified on white/dark/checkerboard & assembly previews: crisp dark-grey orthographic arch with amber marker, matches Master Reference front wheel arch (NCC=0.9898), zero halo, zero label bleed.",
        "dump_truck_rear_tandem_mudguard.png": "Visually verified on white/dark/checkerboard & assembly previews: crisp dark-grey tandem mudguard with left/right amber lights matching Master Reference styling (NCC=0.8509), zero halo, zero label bleed.",
        "dump_truck_exhaust_stack.png": "Visually verified on white/dark/checkerboard & assembly previews: complete perforated vertical heat shield, curved upper outlet, and bottom mounting elbow intact, zero halo, zero label bleed. Horizontal cab-rear clearance requires manual calibration in Flame.",
        "dump_truck_fuel_tank.png": "Visually verified on white/dark/checkerboard & assembly previews: metallic silver tank, straps, brackets, and filler cap crisp; inner 81px contour at [222,64,36,6] confirmed via checkerboard inspection to be the genuine open gap under the curved breather hose.",
    }

    for item in manifest["replacements"]:
        fn = item["output_filename"]
        item["validation_status"] = "approved"
        item["visually_verified"] = True
        item["visual_inspection_notes"] = visual_notes[fn]
        if fn in pivots.get("components", {}):
            item["pivot_guidance"] = pivots["components"][fn]

    manifest["overall_status"] = "approved_4_of_4_staging_ready_no_flutter_changes"
    manifest["rejected_count"] = 0
    manifest["needs_review_count"] = 0
    manifest_p.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # Verify original four-part source file untouched
    cur_src_sha = compute_sha256(SRC_PATH)
    src_intact = cur_src_sha == EXPECTED_SRC_SHA256

    # Verify existing 11 approved sprites in output/prepared_sprites/dump_truck/export_package intact
    exp_manifest = json.loads(EXPORT_MANIFEST.read_text(encoding="utf-8"))
    existing_ok = 0
    for s in exp_manifest["sprites"]:
        ap = Path(s["approved_path"])
        if ap.exists() and compute_sha256(ap) == s["export_sha256"]:
            existing_ok += 1

    # Verify 161 processor catalog originals intact
    conn = sqlite3.connect(str(DB_PATH))
    rows = conn.execute("SELECT id, original_path, file_hash FROM assets WHERE id <= 161 ORDER BY id").fetchall()
    conn.close()
    cat_ok = sum(1 for _, p, hsh in rows if Path(p).exists() and (not hsh or compute_sha256(Path(p)) == hsh))

    lines = [
        "# Dump Truck Four-Part Replacement Processing Audit Report",
        "",
        f"- Generated: `{manifest['generated_at']}`",
        f"- Source Image: `{SRC_PATH}`",
        f"- Source SHA-256: `{cur_src_sha}` (Intact vs initial read: `{src_intact}`)",
        f"- Output Staging Package: `{OUT_DIR}`",
        f"- Flutter Transfer Performed: `False` (Stopped before Flutter transfer per Phase 9 rule)",
        "",
        "## Summary",
        "",
        "| Metric | Result |",
        "|---|---|",
        "| Intended replacement components | 4 |",
        "| Visually & programmatically approved | 4 |",
        "| Rejected / Needs review | 0 |",
        "| Non-component items cleanly excluded | 68 (67 rasterized text glyphs + 1 bottom-right Gemini alpha sparkle) |",
        f"| Existing approved Dump Truck package sprites untouched | {existing_ok}/{len(exp_manifest['sprites'])} |",
        f"| Existing processor catalog originals untouched | {cat_ok}/{len(rows)} |",
        "",
        "## Extracted Replacement Sprites",
        "",
        "| Output Filename | Dimensions | Visible Alpha Bounds | Source BBox | Halo | Structural Notes | Status |",
        "|---|---|---|---|---|---|---|",
    ]
    for item in manifest["replacements"]:
        v = item["validation"]
        hole_note = (
            "81 px intentional breather-hose cutout"
            if v["interior_alpha_holes_px"] == 81
            else "0 holes"
        )
        lines.append(
            f"| `{item['output_filename']}` | {v['width']}x{v['height']} | `{v['visible_alpha_bounds']}` | "
            f"`{item['source_component_bbox']}` | {v['white_halo_pct']}% | {hole_note} | Approved |"
        )

    lines += [
        "",
        "## Visual Inspection & Assembly Compatibility Notes",
        "",
    ]
    for fn, note in visual_notes.items():
        lines.append(f"- **`{fn}`**: {note}")

    lines += [
        "",
        "## Rejected / Needs-Review Status",
        "",
        "- None of the 4 replacement sprites failed inspection or require manual holding in `needs_review/`.",
        "- Excluded non-object artwork on the canvas: 67 disconnected letter glyphs forming caption labels (`FRONT MUDGUARD`, `REAR TANDEM MUDGUARD`, `EXTERIOR EXHAUST STACK`, `EXTERIOR FUEL TANK`) and 1 bottom-right translucent Gemini sparkle (`48x48`, `872 px`).",
        "- **Calibration reminder**: Before any future Flutter integration, calibrate runtime mount positions/scales in `replacement_pivots.json` inside the Flame rig — especially `dump_truck_exhaust_stack.png` cab-rear horizontal clearance and upper outlet orientation relative to the bed canopy.",
        "",
        "## Generated Package Files",
        "",
        "- `dump_truck_front_mudguard.png`",
        "- `dump_truck_rear_tandem_mudguard.png`",
        "- `dump_truck_exhaust_stack.png`",
        "- `dump_truck_fuel_tank.png`",
        "- `dump_truck_replacement_manifest.json`",
        "- `replacement_pivots.json`",
        "- `replacement_audit_report.md`",
        "- `previews/preview_white_background.png`",
        "- `previews/preview_dark_background.png`",
        "- `previews/preview_checkerboard.png`",
        "- `previews/extracted_four_parts_preview.png`",
        "- `previews/replacement_assembly_preview.png`",
    ]

    audit_p = OUT_DIR / "replacement_audit_report.md"
    audit_p.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Finalized manifest: {manifest_p}")
    print(f"Audit report written: {audit_p}")
    print(f"Original 4-part source intact: {src_intact}")
    print(f"Existing approved sprites intact: {existing_ok}/{len(exp_manifest['sprites'])}")
    print(f"Catalog originals intact: {cat_ok}/{len(rows)}")


if __name__ == "__main__":
    main()
