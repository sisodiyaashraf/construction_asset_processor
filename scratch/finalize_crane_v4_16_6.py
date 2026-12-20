import hashlib
import json
import os
import sqlite3
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V4_DIR = ROOT / "output" / "prepared_sprites" / "mobile_crane_v4"
COMP_DIR = V4_DIR / "components"
BACKUP_DIR = V4_DIR / "components_pre_16_4_6_backup"
META_DIR = V4_DIR / "metadata"
PREV_DIR = V4_DIR / "previews"
SRC_V4_DIR = V4_DIR / "source_images"
DL_CRANE_DIR = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_png(path: Path) -> dict:
    with Image.open(path) as im:
        mode = im.mode
        w, h = im.size
        rgba = np.array(im.convert("RGBA"))
    alpha = rgba[:, :, 3]
    has_a0 = bool(np.any(alpha == 0))
    has_a255 = bool(np.any(alpha == 255))
    ys, xs = np.where(alpha > 0)
    bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else [0, 0, 0, 0]
    border_clipped = bool(
        np.any(alpha[0, :] > 20)
        or np.any(alpha[-1, :] > 20)
        or np.any(alpha[:, 0] > 20)
        or np.any(alpha[:, -1] > 20)
    )
    # Near-white translucent/edge halo check: visible pixels near background with near-white neutral color
    fg = alpha > 15
    eroded = cv2.erode(fg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    edge_band = fg & (~eroded)
    rgb = rgba[:, :, :3]
    is_white = (rgb[:, :, 0] >= 242) & (rgb[:, :, 1] >= 242) & (rgb[:, :, 2] >= 242)
    edge_n = int(edge_band.sum())
    white_edge_n = int((edge_band & is_white).sum())
    white_halo_pct = round(100.0 * white_edge_n / max(1, edge_n), 2)
    return {
        "filename": path.name,
        "width": w,
        "height": h,
        "mode": mode,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "has_alpha_0": has_a0,
        "has_alpha_255": has_a255,
        "bbox": bbox,
        "border_clipped": border_clipped,
        "white_halo_pct": white_halo_pct,
    }


def main() -> None:
    comp_files = sorted(COMP_DIR.glob("*.png"))
    results = [inspect_png(p) for p in comp_files]

    wheel_names = [
        "crane_rear_wheel_01.png",
        "crane_rear_wheel_02.png",
        "crane_front_wheel.png",
        "crane_front_wheel_02.png",
    ]
    wheel_matches = {}
    for name in wheel_names:
        cur = COMP_DIR / name
        bak = BACKUP_DIR / name
        wheel_matches[name] = {
            "exists_cur": cur.exists(),
            "exists_bak": bak.exists(),
            "sha256_cur": sha256_file(cur) if cur.exists() else None,
            "sha256_bak": sha256_file(bak) if bak.exists() else None,
            "exact_match": (sha256_file(cur) == sha256_file(bak)) if (cur.exists() and bak.exists()) else False,
        }

    previews_required = [
        "v4_16_6_carrier_connection_check.png",
        "v4_16_6_upper_crane_connection_check.png",
        "v4_16_6_FINAL_COMPLETE_CONNECTED_CRANE.png",
    ]
    preview_info = {}
    for name in previews_required:
        p = PREV_DIR / name
        if p.exists():
            with Image.open(p) as im:
                w, h = im.size
                mode = im.mode
            preview_info[name] = {
                "path": str(p),
                "width": w,
                "height": h,
                "mode": mode,
                "bytes": p.stat().st_size,
                "sha256": sha256_file(p),
            }
        else:
            preview_info[name] = {"missing": True}

    all_v4_16_6_previews = sorted([p.name for p in PREV_DIR.glob("v4_16_6_*")])

    # Preserved V2 / V3 check
    prep_root = ROOT / "output" / "prepared_sprites"
    preserved_dirs = {}
    for dname in ["mobile_crane_v2", "mobile_crane_v3", "mobile_crane"]:
        dp = prep_root / dname
        preserved_dirs[dname] = {
            "exists": dp.exists(),
            "file_count": sum(1 for _ in dp.rglob("*") if _.is_file()) if dp.exists() else 0,
        }

    dl_files = sorted([p.name for p in DL_CRANE_DIR.iterdir() if p.is_file()]) if DL_CRANE_DIR.exists() else []
    src_v4_files = sorted([p.name for p in SRC_V4_DIR.iterdir() if p.is_file()]) if SRC_V4_DIR.exists() else []

    # Verify 161/161 catalog originals in SQLite DB
    db_path = ROOT / "data" / "assets.db"
    catalog_ok = 0
    catalog_total = 0
    catalog_missing = []
    catalog_mismatch = []
    if db_path.exists():
        con = sqlite3.connect(str(db_path))
        cur = con.cursor()
        cols = [r[1] for r in cur.execute("PRAGMA table_info(assets)").fetchall()]
        hash_col = "file_hash" if "file_hash" in cols else ("sha256" if "sha256" in cols else None)
        path_col = "original_path" if "original_path" in cols else None
        if hash_col and path_col:
            if "parent_asset_id" in cols:
                rows = cur.execute(
                    f"SELECT id, {path_col}, {hash_col} FROM assets WHERE parent_asset_id IS NULL ORDER BY id"
                ).fetchall()
            else:
                rows = cur.execute(f"SELECT id, {path_col}, {hash_col} FROM assets ORDER BY id").fetchall()
            # Filter to primary 161 catalog source rows (non-NULL file_hash on original source files)
            orig_rows = [r for r in rows if r[1] and r[2] and not str(r[1]).lower().endswith("_child")]
            catalog_total = len(orig_rows)
            for aid, opath, ohash in orig_rows:
                op = Path(opath)
                if not op.exists():
                    catalog_missing.append((aid, opath))
                elif sha256_file(op) != ohash:
                    catalog_mismatch.append((aid, opath))
                else:
                    catalog_ok += 1
        con.close()

    conn_json_path = META_DIR / "v4_16_6_corrected_connections.json"
    conn_data = json.loads(conn_json_path.read_text(encoding="utf-8")) if conn_json_path.exists() else {}

    out_payload = {
        "component_count": len(results),
        "components": results,
        "wheel_backup_matches": wheel_matches,
        "previews_required": preview_info,
        "all_v4_16_6_previews_in_dir": all_v4_16_6_previews,
        "preserved_dirs": preserved_dirs,
        "downloads_new_mobile_crane_count": len(dl_files),
        "downloads_new_mobile_crane_files": dl_files,
        "v4_source_images_count": len(src_v4_files),
        "v4_source_images_files": src_v4_files,
        "catalog_originals_check": {
            "total": catalog_total,
            "ok": catalog_ok,
            "missing": catalog_missing,
            "mismatch": catalog_mismatch,
        },
        "backup_component_count": len(list(BACKUP_DIR.glob("*.png"))) if BACKUP_DIR.exists() else 0,
    }
    hash_out = META_DIR / "v4_16_6_component_hashes.json"
    hash_out.write_text(json.dumps(out_payload, indent=2), encoding="utf-8")

    print(f"COMPONENTS_TOTAL={len(results)}")
    bad = [r for r in results if not (r["mode"] == "RGBA" and r["has_alpha_0"] and r["has_alpha_255"] and not r["border_clipped"] and r["white_halo_pct"] == 0.0)]
    print(f"COMPONENTS_NONPERFECT={len(bad)}")
    for b in bad:
        print("  ISSUE:", b)
    for r in results:
        print(f"  {r['filename']}: {r['width']}x{r['height']} {r['mode']} bytes={r['bytes']} halo={r['white_halo_pct']}% sha256={r['sha256'][:12]}...")
    print("WHEEL_MATCHES:", json.dumps(wheel_matches, indent=2))
    print("PREVIEWS:", json.dumps(preview_info, indent=2))
    print("ALL_V4_16_6_PREVIEWS:", all_v4_16_6_previews)
    print("PRESERVED_DIRS:", preserved_dirs)
    print(f"DOWNLOADS_COUNT={len(dl_files)} SOURCE_IMAGES_COUNT={len(src_v4_files)} BACKUP_COUNT={out_payload['backup_component_count']}")
    print("CATALOG_CHECK:", out_payload["catalog_originals_check"])
    print("CONNECTIONS_JSON_KEYS:", list(conn_data.keys()))
    print("CONNECTIONS_JSON:", json.dumps(conn_data, indent=2))


if __name__ == "__main__":
    main()
