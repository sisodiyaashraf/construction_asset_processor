import hashlib
import json
import sqlite3
import subprocess
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V6_1 = ROOT / "output" / "prepared_sprites" / "mobile_crane_v6_1"
FLUTTER = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    comp_files = sorted((V6_1 / "components").glob("*.png"))
    print("V6.1 component PNGs:", len(comp_files))
    bad_rgba, bad_clip, bad_white_halo, holes_list, frags_list = [], [], [], [], []
    hashes = {}
    inv_rows = []
    for p in comp_files:
        im = Image.open(p)
        arr = np.array(im)
        if im.mode != "RGBA" or arr.ndim != 3 or arr.shape[2] != 4:
            bad_rgba.append((p.name, im.mode))
        a = arr[:, :, 3]
        if a[0, :].max() > 128 or a[-1, :].max() > 128 or a[:, 0].max() > 128 or a[:, -1].max() > 128:
            bad_clip.append(p.name)
        semi = (a > 10) & (a < 180)
        wh = int(np.sum(semi & (arr[:, :, 0] > 235) & (arr[:, :, 1] > 235) & (arr[:, :, 2] > 235)))
        if wh > 0:
            bad_white_halo.append((p.name, wh))
        fg_u8 = (a > 60).astype(np.uint8)
        inv = (1 - fg_u8).astype(np.uint8)
        nh, lblh, sth, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
        ext = int(lblh[0, 0])
        holes = [
            int(sth[i, 4])
            for i in range(1, nh)
            if i != ext and sth[i, 0] > 0 and sth[i, 1] > 0 and sth[i, 0] + sth[i, 2] < arr.shape[1] and sth[i, 1] + sth[i, 3] < arr.shape[0] and sth[i, 4] <= 18
        ]
        if holes:
            holes_list.append((p.name, holes))
        nf, _, stf, _ = cv2.connectedComponentsWithStats((a > 128).astype(np.uint8), connectivity=8)
        frags = [int(stf[i, 4]) for i in range(1, nf) if stf[i, 4] < 20]
        if frags:
            frags_list.append((p.name, frags))
        sh = sha(p)
        hashes.setdefault(sh, []).append(p.name)
        inv_rows.append({"file": p.name, "w": im.size[0], "h": im.size[1], "bytes": p.stat().st_size, "sha256": sh})

    dups = {k: v for k, v in hashes.items() if len(v) > 1}
    print("Non-RGBA:", bad_rgba)
    print("Border clipped:", bad_clip)
    print("White halo (>0):", bad_white_halo)
    print("Pinholes (<=18px):", holes_list)
    print("Tiny fragments (<20px):", frags_list)
    print("Duplicate SHA256:", dups)

    prevs = sorted((V6_1 / "previews").glob("*.png"))
    print("Previews count:", len(prevs))
    for p in prevs:
        im = Image.open(p)
        print(f"  {p.name}: {im.size[0]}x{im.size[1]} ({p.stat().st_size} bytes)")

    print("\nPreservation:")
    for ver in ("mobile_crane_v2", "mobile_crane_v3", "mobile_crane_v4", "mobile_crane_v5", "mobile_crane_v6"):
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

    (V6_1 / "manifests" / "v6_1_integrity_audit.json").write_text(
        json.dumps(
            {
                "component_count": len(inv_rows),
                "non_rgba": bad_rgba,
                "border_clipped": bad_clip,
                "white_halo": bad_white_halo,
                "pinholes_le_18px": holes_list,
                "tiny_frags_lt_20px": frags_list,
                "duplicate_sha256": dups,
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
