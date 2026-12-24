import hashlib
import json
import sqlite3
import subprocess
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V6_1_1 = ROOT / "output" / "prepared_sprites" / "mobile_crane_v6_1_1"
FLUTTER = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    comp_files = sorted((V6_1_1 / "components").glob("*.png"))
    print("V6.1.1 component PNGs:", len(comp_files))
    bad_rgba, dups_dict, inv_rows = [], {}, []
    for p in comp_files:
        im = Image.open(p)
        arr = np.array(im)
        if im.mode != "RGBA" or arr.ndim != 3 or arr.shape[2] != 4:
            bad_rgba.append((p.name, im.mode))
        sh = sha(p)
        dups_dict.setdefault(sh, []).append(p.name)
        inv_rows.append({"file": p.name, "w": im.size[0], "h": im.size[1], "bytes": p.stat().st_size, "sha256": sh})

    dups = {k: v for k, v in dups_dict.items() if len(v) > 1}
    print("Non-RGBA:", bad_rgba)
    print("Duplicate SHA256:", dups)

    # Check zero unwanted yellow pixels in rear outrigger/beam/chassis region & standalone beam
    beam = np.array(Image.open(V6_1_1 / "components" / "v6_1_1_outrigger_beam.png").convert("RGBA"))
    bhsv = cv2.cvtColor(beam[:, :, :3], cv2.COLOR_RGB2HSV)
    beam_yel = int(np.sum((beam[:, :, 3] > 20) & (bhsv[:, :, 0] >= 8) & (bhsv[:, :, 0] <= 34) & (bhsv[:, :, 1] > 40)))
    print("Yellow pixels inside v6_1_1_outrigger_beam.png:", beam_yel)

    kin = json.loads((V6_1_1 / "metadata" / "v6_1_1_kinematics_and_connections.json").read_text(encoding="utf-8"))
    print("Yellow rear side assembly pixels (stowed / deployed):", kin["yellow_side_hydraulic_pixels_stowed_x_ge_215"], "/", kin["yellow_side_hydraulic_pixels_deployed_non_lamp"])
    print("Reassembly IoU:", kin["reassembly_iou_vs_master"], "| RGB Diff:", kin["mean_rgb_diff_inside_mask"])

    prevs = sorted((V6_1_1 / "previews").glob("*.png"))
    print("Previews count:", len(prevs))
    for p in prevs:
        im = Image.open(p)
        print(f"  {p.name}: {im.size[0]}x{im.size[1]} ({p.stat().st_size} bytes)")

    print("\nPreservation:")
    for ver in ("mobile_crane_v2", "mobile_crane_v3", "mobile_crane_v4", "mobile_crane_v5", "mobile_crane_v6", "mobile_crane_v6_1"):
        vp = ROOT / "output" / "prepared_sprites" / ver
        cnt = sum(1 for _ in vp.rglob("*") if _.is_file())
        print(f"  {ver}: {cnt} files")
    con = sqlite3.connect(ROOT / "data" / "assets.db")
    r161 = con.execute("SELECT id, original_path, file_hash FROM assets WHERE id <= 161 ORDER BY id").fetchall()
    ok161 = sum(1 for _, op, h in r161 if Path(op).exists() and sha(Path(op)) == h)
    print(f"  DB originals (id<=161): {ok161}/{len(r161)}")
    gs = subprocess.run(["git", "-C", str(FLUTTER), "status", "-s"], capture_output=True, text=True)
    gd = subprocess.run(["git", "-C", str(FLUTTER), "diff", "--name-only"], capture_output=True, text=True)
    print("  Flutter git diff --name-only:", repr(gd.stdout.strip()))
    print("  Flutter git status -s:", repr(gs.stdout.strip()))

    (V6_1_1 / "manifests" / "v6_1_1_technical_audit.json").write_text(
        json.dumps(
            {
                "component_count": len(inv_rows),
                "non_rgba": bad_rgba,
                "duplicate_sha256": dups,
                "beam_yellow_pixels": beam_yel,
                "rear_side_yellow_stowed": kin["yellow_side_hydraulic_pixels_stowed_x_ge_215"],
                "rear_side_yellow_deployed": kin["yellow_side_hydraulic_pixels_deployed_non_lamp"],
                "reassembly_iou": kin["reassembly_iou_vs_master"],
                "previews_count": len(prevs),
                "db_originals_intact": f"{ok161}/{len(r161)}",
                "flutter_git_diff_empty": (gd.stdout.strip() == ""),
                "components": inv_rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
