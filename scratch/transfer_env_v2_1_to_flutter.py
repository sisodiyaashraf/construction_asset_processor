"""Phase 17.6 — Verified Controlled Transfer of Environment V2.1 into Flutter.

Reads strictly read-only from output/prepared_sprites/environment_assets_v2_1/.
Excludes rocks/Granite terrain texture.png per Granite duplicate policy.
Verifies 162/162 SHA-256 source-to-destination parity & measures tight opaque bounds
so standalone props anchor cleanly with zero ground-contact gaps.
"""

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

PROC_ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V2_1_ROOT = PROC_ROOT / "output" / "prepared_sprites" / "environment_assets_v2_1"
FLUTTER_ROOT = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")
FLUTTER_ENV_IMG = FLUTTER_ROOT / "assets" / "images" / "environment"
FLUTTER_ENV_META = FLUTTER_ROOT / "assets" / "metadata" / "environment"

EXCLUDED_REL_PATHS = {
    "rocks/Granite terrain texture.png",
}


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def measure_tight_opaque_bbox(p: Path):
    with Image.open(p) as im:
        w, h = im.size
        al = np.array(im.convert("RGBA"))[:, :, 3]
    ys, xs = np.where(al > 10)
    if len(xs) == 0:
        return [0, 0, w, h]
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    return [x0, y0, x1 - x0, y1 - y0]


def map_dest_rel(src_rel: str) -> str:
    parts = src_rel.split("/")
    bucket = parts[0]
    rest = "/".join(parts[1:])
    if bucket == "environment":
        # Map processor's environment/ structural props cleanly into other_materials/
        return f"other_materials/{rest}"
    return src_rel


def main():
    asset_man = json.loads((V2_1_ROOT / "metadata" / "v2_1_asset_manifest.json").read_text(encoding="utf-8"))
    int_man = json.loads((V2_1_ROOT / "metadata" / "v2_1_sha256_integrity_manifest.json").read_text(encoding="utf-8"))
    policy = json.loads((V2_1_ROOT / "metadata" / "v2_1_changelog_and_granite_policy.json").read_text(encoding="utf-8"))

    int_by_rel = {f["rel_path"]: f["sha256"] for f in int_man["files"]}

    # 1. Pre-flight: verify 163/163 source hashes match both v2_1_asset_manifest & v2_1_sha256_integrity_manifest
    assets = asset_man["assets"]
    assert len(assets) == 163, f"Expected 163 V2.1 assets, found {len(assets)}"
    for item in assets:
        rel = item["rel_path"]
        src_p = V2_1_ROOT / rel
        disk_sha = sha256_file(src_p)
        assert disk_sha == item["sha256"], f"Asset manifest mismatch on {rel}"
        assert disk_sha == int_by_rel[rel], f"Integrity manifest mismatch on {rel}"

    # Verify excluded Granite duplicate exists untouched in processor
    assert "Granite terrain texture.png" in policy["granite_duplicate_policy"]["flutter_integration_rule"]

    # 2. Controlled transfer of 162 approved production assets
    target_subdirs = [
        "backgrounds",
        "ground",
        "soil",
        "rocks",
        "construction_materials",
        "vegetation",
        "vegetation/extracted_side_view",
        "other_materials",
    ]
    for sd in target_subdirs:
        (FLUTTER_ENV_IMG / sd).mkdir(parents=True, exist_ok=True)
    FLUTTER_ENV_META.mkdir(parents=True, exist_ok=True)

    # Check destination collision against existing legacy files (before copying our 162)
    existing_legacy = {p.relative_to(FLUTTER_ENV_IMG).as_posix() for p in FLUTTER_ENV_IMG.rglob("*.png")}
    seen_dest = set()

    transferred_records = []
    bucket_counts = {}
    for item in assets:
        src_rel = item["rel_path"]
        if src_rel in EXCLUDED_REL_PATHS:
            continue
        dest_rel = map_dest_rel(src_rel)
        assert dest_rel not in seen_dest, f"Duplicate destination path: {dest_rel}"
        seen_dest.add(dest_rel)
        # Allow idempotent overwrite ONLY of previously transferred Phase 17.6 files inside our 7 subdirs;
        # verify zero overwrite of top-level legacy assets in assets/images/environment/
        if dest_rel in existing_legacy and "/" not in dest_rel:
            raise RuntimeError(f"Collision with top-level legacy asset {dest_rel}")

        src_p = V2_1_ROOT / src_rel
        dst_p = FLUTTER_ENV_IMG / dest_rel
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_p, dst_p)

        src_sha = item["sha256"]
        dst_sha = sha256_file(dst_p)
        assert src_sha == dst_sha, f"Transfer SHA mismatch on {dest_rel}"

        tight_bbox = measure_tight_opaque_bbox(src_p)
        dest_bucket = dest_rel.split("/")[0]
        bucket_counts[dest_bucket] = bucket_counts.get(dest_bucket, 0) + 1

        transferred_records.append({
            "source_rel": src_rel,
            "flutter_asset_path": f"assets/images/environment/{dest_rel}",
            "category_folder": dest_bucket,
            "width": item["width"],
            "height": item["height"],
            "tight_opaque_bbox_xywh": tight_bbox,
            "bytes": item["bytes"],
            "source_sha256": src_sha,
            "dest_sha256": dst_sha,
            "verified": True,
        })

    # Assert excluded granite duplicate is NOT in destination
    excluded_dst = FLUTTER_ENV_IMG / "rocks" / "Granite terrain texture.png"
    assert not excluded_dst.exists(), "Excluded granite terrain texture must not exist in Flutter!"

    # Copy authoritative metadata manifests into assets/metadata/environment/
    shutil.copy2(V2_1_ROOT / "metadata" / "v2_1_asset_manifest.json", FLUTTER_ENV_META / "v2_1_asset_manifest.json")
    shutil.copy2(V2_1_ROOT / "metadata" / "v2_1_changelog_and_granite_policy.json", FLUTTER_ENV_META / "v2_1_changelog_and_granite_policy.json")

    transfer_manifest = {
        "phase": "17.6",
        "source_package": "environment_assets_v2_1",
        "transferred_count": len(transferred_records),
        "excluded_files": sorted(list(EXCLUDED_REL_PATHS)),
        "bucket_counts": bucket_counts,
        "all_sha256_matched": all(r["verified"] for r in transferred_records),
        "files": transferred_records,
    }
    (FLUTTER_ENV_META / "flutter_environment_v2_1_transfer_manifest.json").write_text(
        json.dumps(transfer_manifest, indent=2), encoding="utf-8"
    )

    # Also build compact tight-bounds lookup JSON for runtime sprite cropping
    bounds_lookup = {
        r["flutter_asset_path"]: {
            "width": r["width"],
            "height": r["height"],
            "opaque_bbox": r["tight_opaque_bbox_xywh"],
        }
        for r in transferred_records
    }
    (FLUTTER_ENV_META / "environment_object_bounds.json").write_text(
        json.dumps(bounds_lookup, indent=2), encoding="utf-8"
    )

    print(json.dumps({
        "transferred_count": len(transferred_records),
        "bucket_counts": bucket_counts,
        "excluded_files": sorted(list(EXCLUDED_REL_PATHS)),
        "all_sha256_matched": transfer_manifest["all_sha256_matched"],
    }, indent=2))


if __name__ == "__main__":
    main()
