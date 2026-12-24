"""Phase 17.2 Complete Technical, Visual-Proxy & Preservation Validator."""

import hashlib
import json
import subprocess
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v1"
V2_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v2"
SRC_ROOT = Path(r"C:\Users\sk\Downloads\construction vehicle\background , environment,other materials and soil,")
FLUTTER_ROOT = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    asset_dirs = ("backgrounds", "ground", "soil", "rocks", "construction_materials", "environment", "vegetation", "other_materials")
    all_asset_pngs = []
    for d in asset_dirs:
        p = V2_ROOT / d
        if p.exists():
            all_asset_pngs.extend(sorted(p.rglob("*.png")))

    non_rgba = []
    halo_suspects = []
    stray_border_sprites = []
    duplicate_groups = defaultdict(list)

    for p in all_asset_pngs:
        rel = str(p.relative_to(V2_ROOT)).replace("\\", "/")
        im = Image.open(p)
        if im.mode != "RGBA":
            non_rgba.append((rel, im.mode))
            im = im.convert("RGBA")
        arr = np.array(im)
        h, w = arr.shape[:2]
        al = arr[:, :, 3]
        rgb = arr[:, :, :3]
        duplicate_groups[sha256_file(p)].append(rel)

        # Halo check on partially transparent edge pixels near isolated sprites (skip full-opaque backgrounds/ground)
        bg_frac = float(np.mean(al == 0))
        if bg_frac > 0.05:
            semi = (al > 0) & (al < 200)
            if np.any(semi):
                bright_semi = float(np.mean(np.min(rgb[semi], axis=1) > 235))
                if bright_semi > 0.35 and int(np.sum(semi)) > 150:
                    halo_suspects.append((rel, round(bright_semi, 3), int(np.sum(semi))))

        # Isolated sprite border clipping check for regenerated 13 files
        if rel.startswith(("construction_materials/", "rocks/", "environment/")) and p.name in {
            "Steel beam pile.png", "Individual steel pieces.png", "Individual bricks.png",
            "Individual marble pieces.png", "Individual timber pieces.png", "Individual asphalt pieces.png",
            "individual pieces.png", "Construction Debris & Waste.png", "DRAINAGE & UNDERGROUND UTILITIES.png",
            "CONSTRUCTION SITE DECORATION & BACKGROUND OBJECTS.png", "INDIVIDUAL BUILDING STRUCTURES.png",
            "INDUSTRIAL BUILDING DETAILS.png", "LADDERS, RAMPS & ACCESS EQUIPMENT.png",
        }:
            clipped = bool(np.any(al[0, :] > 20) or np.any(al[-1, :] > 20) or np.any(al[:, 0] > 20) or np.any(al[:, -1] > 20))
            if clipped:
                stray_border_sprites.append(rel)

    dups = [paths for paths in duplicate_groups.values() if len(paths) > 1]

    # Seamless wrap check on backgrounds and ground tiles
    bg_wraps = {}
    for p in sorted((V2_ROOT / "backgrounds").glob("*.png")):
        arr = np.array(Image.open(p).convert("RGBA")).astype(np.float32)
        bg_wraps[p.name] = round(float(np.mean(np.abs(arr[:, 0, :] - arr[:, -1, :]))), 4)

    ground_wraps = {}
    for p in sorted((V2_ROOT / "ground").glob("*.png")):
        arr = np.array(Image.open(p).convert("RGBA")).astype(np.float32)
        ground_wraps[p.name] = round(float(np.mean(np.abs(arr[:, 0, :] - arr[:, -1, :]))), 4)

    # Preservation checks
    v1_meta = json.loads((V1_ROOT / "metadata" / "sha256_integrity_manifest.json").read_text(encoding="utf-8"))
    orig_inv = json.loads((V1_ROOT / "metadata" / "original_inventory.json").read_text(encoding="utf-8"))
    v1_outputs = v1_meta.get("output_hashes", [])
    v1_untouched = len(v1_outputs) > 0
    v1_checked = 0
    for rec in v1_outputs:
        p = V1_ROOT / rec["output_path"]
        if not p.exists() or sha256_file(p) != rec["sha256"]:
            v1_untouched = False
        else:
            v1_checked += 1

    src_records = orig_inv.get("items", [])
    src_count = len(list(SRC_ROOT.rglob("*.*"))) if SRC_ROOT.exists() else 0
    src_checked = 0
    src_untouched = len(src_records) > 0
    for rec in src_records:
        sp = SRC_ROOT / rec["rel_path"]
        if not sp.exists() or sha256_file(sp) != rec["sha256"]:
            src_untouched = False
        else:
            src_checked += 1

    git_res = subprocess.run(
        ["git", "-C", str(FLUTTER_ROOT), "status", "--porcelain"],
        capture_output=True, text=True, check=False
    )

    report = {
        "total_v2_assets": len(all_asset_pngs),
        "preview_count": len(list((V2_ROOT / "previews").glob("*.png"))),
        "non_rgba": non_rgba,
        "halo_suspects": halo_suspects,
        "clipped_regenerated": stray_border_sprites,
        "duplicate_sha256_groups": dups,
        "unique_sha256_count": len(duplicate_groups),
        "background_wraps_mae": bg_wraps,
        "ground_wraps_mae": ground_wraps,
        "v1_preserved_count": v1_checked,
        "v1_expected_count": len(v1_outputs),
        "v1_100pct_untouched": v1_untouched,
        "source_total_files": src_count,
        "source_preserved_count": src_checked,
        "source_expected_count": len(src_records),
        "source_100pct_untouched": src_untouched,
        "flutter_git_status_porcelain": git_res.stdout.strip(),
    }
    out_p = V2_ROOT / "metadata" / "v2_technical_validation_report.json"
    out_p.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
