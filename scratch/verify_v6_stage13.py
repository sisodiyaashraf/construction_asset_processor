import hashlib
import json
import sqlite3
import subprocess
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V6 = ROOT / "output" / "prepared_sprites" / "mobile_crane_v6"
FLUTTER = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")
SRC = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane")


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    print("=== 1. V6 COMPONENT & QUALITY AUDIT ===")
    comp_files = sorted((V6 / "components").glob("*.png"))
    print(f"Component PNG count: {len(comp_files)}")
    hashes = {}
    bad_rgba, bad_halo, touches_list = [], [], []
    rows = []
    for p in comp_files:
        im = Image.open(p)
        arr = np.array(im)
        if im.mode != "RGBA" or arr.ndim != 3 or arr.shape[2] != 4:
            bad_rgba.append((p.name, im.mode))
        a = arr[:, :, 3]
        touches = []
        if a[0, :].max() > 128: touches.append("T")
        if a[-1, :].max() > 128: touches.append("B")
        if a[:, 0].max() > 128: touches.append("L")
        if a[:, -1].max() > 128: touches.append("R")
        if touches:
            touches_list.append((p.name, "".join(touches)))
        semi = (a > 10) & (a < 180)
        white_halo = int(np.sum(semi & (arr[:, :, 0] > 235) & (arr[:, :, 1] > 235) & (arr[:, :, 2] > 235)))
        dark_studio_halo = int(np.sum(semi & (np.abs(arr[:, :, 0].astype(float) - 19.5) < 4) & (np.abs(arr[:, :, 1].astype(float) - 22.0) < 4) & (np.abs(arr[:, :, 2].astype(float) - 27.0) < 4)))
        if white_halo > 0 or dark_studio_halo > 0:
            bad_halo.append((p.name, white_halo, dark_studio_halo))
        sh = sha(p)
        hashes.setdefault(sh, []).append(p.name)
        rows.append({"file": p.name, "w": im.size[0], "h": im.size[1], "sha256": sh, "bytes": p.stat().st_size, "white_halo": white_halo, "studio_halo": dark_studio_halo, "border_touches": "".join(touches)})

    dups = {k: v for k, v in hashes.items() if len(v) > 1}
    print(f"Non-RGBA: {bad_rgba}")
    print(f"Halo issues: {bad_halo}")
    print(f"Border-touching files: {touches_list}")
    print(f"Duplicate hashes: {dups}")

    print("\n=== 2. WHEEL CIRCULARITY & PIVOTS ===")
    for i in range(1, 6):
        im = np.array(Image.open(V6 / "components" / f"v6_wheel_axle_{i}.png"))
        fg = im[:, :, 3] > 128
        ys, xs = np.where(fg)
        bw, bh = int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)
        sh = sha(V6 / "components" / f"v6_wheel_axle_{i}.png")
        print(f"  v6_wheel_axle_{i}.png: {im.shape[1]}x{im.shape[0]} fg_bbox={bw}x{bh} aspect={bw/bh:.4f} sha={sh[:16]}")

    print("\n=== 3. MASTER, REASSEMBLED & CAB GLASS CHECK ===")
    mas = np.array(Image.open(V6 / "master" / "mobile_crane_v6_master_vehicle.png"))
    res = np.array(Image.open(V6 / "master" / "mobile_crane_v6_reassembled.png"))
    win = mas[800:856, 1132:1202]  # clear main front glass region between vertical mullion and steering dash
    w_hsv = (win[:, :, 3] > 200)
    dark_ghost_px = int(np.sum(w_hsv & (win[:, :, 0] < 85) & (win[:, :, 1] < 85) & (win[:, :, 2] < 85)))
    print(f"  Master: {mas.shape[1]}x{mas.shape[0]} sha={sha(V6/'master'/'mobile_crane_v6_master_vehicle.png')[:16]}")
    print(f"  Reassembled: {res.shape[1]}x{res.shape[0]} sha={sha(V6/'master'/'mobile_crane_v6_reassembled.png')[:16]}")
    print(f"  Master cab front-glass ghost px (<85 RGB inside [1132..1202, 800..856]): {dark_ghost_px}")

    print("\n=== 4. METADATA & PREVIEWS ===")
    kin = json.loads((V6 / "metadata" / "v6_kinematics_and_connections.json").read_text(encoding="utf-8"))
    man = json.loads((V6 / "metadata" / "v6_component_manifest.json").read_text(encoding="utf-8"))
    print(f"  Manifest components: {man['component_count']} | Connections: {len(kin['connections'])} (all PASS={all(c['status']=='PASS' for c in kin['connections'])})")
    print(f"  Reassembly IoU vs master: {kin['reassembly_iou_vs_master']} | Mean RGB diff: {kin['mean_rgb_diff_inside_mask']}")
    print(f"  Counterweight tray removed: {kin['counterweight_mount']['counterweight_tray_removed']}")
    print(f"  Telescopic max added reach: {kin['telescopic_extension']['total_additional_reach_px']} px | min overlap: {kin['telescopic_extension']['minimum_structural_overlap_px']} px")
    prevs = sorted((V6 / "previews").glob("*.png"))
    print(f"  Previews count: {len(prevs)}")
    for p in prevs:
        im = Image.open(p)
        print(f"    {p.name}: {im.size[0]}x{im.size[1]} ({p.stat().st_size} bytes)")

    print("\n=== 5. PRESERVATION AUDIT ===")
    for ver in ("mobile_crane_v2", "mobile_crane_v3", "mobile_crane_v4", "mobile_crane_v5"):
        vp = ROOT / "output" / "prepared_sprites" / ver
        cnt = sum(1 for _ in vp.rglob("*") if _.is_file()) if vp.exists() else 0
        print(f"  {ver}: {cnt} files")
    src_files = sorted(SRC.glob("*"))
    print(f"  Downloads 'new Mobile Crane' files: {len(src_files)}")
    con = sqlite3.connect(ROOT / "data" / "assets.db")
    db_rows = con.execute("SELECT id, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()
    ok_orig = sum(1 for _, op, os_h in db_rows if Path(op).exists() and sha(Path(op)) == os_h)
    print(f"  Catalog DB originals verified intact: {ok_orig}/{len(db_rows)}")
    gs = subprocess.run(["git", "-C", str(FLUTTER), "status", "-s"], capture_output=True, text=True)
    gd = subprocess.run(["git", "-C", str(FLUTTER), "diff", "--name-only"], capture_output=True, text=True)
    print(f"  Flutter git status -s: {repr(gs.stdout.strip())}")
    print(f"  Flutter git diff --name-only: {repr(gd.stdout.strip())}")

    # Save machine inventory JSON inside manifests
    (V6 / "manifests" / "v6_stage13_verification_audit.json").write_text(
        json.dumps(
            {
                "component_count": len(rows),
                "non_rgba_count": len(bad_rgba),
                "halo_issues_count": len(bad_halo),
                "duplicate_sha256_groups": dups,
                "master_sha256": sha(V6 / "master" / "mobile_crane_v6_master_vehicle.png"),
                "reassembly_iou_vs_master": kin["reassembly_iou_vs_master"],
                "mean_rgb_diff": kin["mean_rgb_diff_inside_mask"],
                "preview_count": len(prevs),
                "catalog_originals_intact": f"{ok_orig}/{len(db_rows)}",
                "flutter_git_clean": (gs.stdout.strip() == "" and gd.stdout.strip() == ""),
                "components": rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
