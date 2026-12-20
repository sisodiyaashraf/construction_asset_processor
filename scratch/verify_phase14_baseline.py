"""Phase 14.1 Step 1: Audit existing Backhoe Loader database records, wheel checksums,
and legacy folders without modifying any existing file or DB record.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Dict

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
BACKHOE_DIR = ROOT / "output" / "prepared_sprites" / "backhoe_loader"
DB_PATH = ROOT / "data" / "assets.db"
STYLE_REF = Path(r"C:\Users\sk\Downloads\construction vehicle\Backhoe Loader.png")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_wheel(path: Path, name: str) -> Dict[str, object]:
    pil = Image.open(path)
    arr = np.array(pil.convert("RGBA"))
    a = arr[:, :, 3]
    ys, xs = np.where(a > 20)
    cx, cy = float(xs.mean()), float(ys.mean())
    bbox = [int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)]
    fg_w = bbox[2] - bbox[0]
    fg_h = bbox[3] - bbox[1]

    # Measure rim (warm yellow/orange pixels) centroid vs tyre centroid
    rgb = arr[:, :, :3].astype(np.float32)
    warm_rim = (a >= 200) & (rgb[:, :, 0] > 160) & (rgb[:, :, 1] > 100) & (rgb[:, :, 2] < 95)
    ry, rx = np.where(warm_rim)
    rim_cx = float(rx.mean()) if rx.size else cx
    rim_cy = float(ry.mean()) if ry.size else cy

    edge = (a > 15) & (a < 240)
    halo = float(np.mean(np.all(arr[:, :, :3][edge] >= 238, axis=1)) * 100.0) if np.any(edge) else 0.0

    # Sample dominant rim RGB for palette lock
    rim_rgb_med = np.median(rgb[warm_rim], axis=0).round(1).tolist() if rx.size else None

    return {
        "name": name,
        "path": str(path),
        "dimensions": [arr.shape[1], arr.shape[0]],
        "fg_size": [fg_w, fg_h],
        "mode": pil.mode,
        "file_size_bytes": int(path.stat().st_size),
        "sha256": sha256_file(path),
        "alpha_0_pct": round(float(np.mean(a == 0) * 100.0), 2),
        "white_halo_pct": round(halo, 2),
        "tyre_centroid": [round(cx, 2), round(cy, 2)],
        "rim_centroid_offset_px": [round(rim_cx - cx, 2), round(rim_cy - cy, 2)],
        "median_rim_rgb": rim_rgb_med,
    }


def main() -> None:
    conn = sqlite3.connect(str(DB_PATH))
    total_rows = conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
    cat_161 = conn.execute("SELECT COUNT(*) FROM assets WHERE id <= 161").fetchone()[0]
    bh_rows = conn.execute(
        "SELECT COUNT(*) FROM assets WHERE lower(original_path) LIKE '%backhoe%' OR lower(filename) LIKE '%backhoe%' OR lower(main_category) LIKE '%backhoe%'"
    ).fetchone()[0]
    conn.close()

    legacy_counts = {
        sub: len(list((BACKHOE_DIR / sub).glob("*"))) if (BACKHOE_DIR / sub).exists() else 0
        for sub in ["cutouts", "game_ready", "masters", "reports"]
    }

    w_rear = inspect_wheel(
        BACKHOE_DIR / "game_ready" / "backhoe_loader_backhoe_loader_wheel_tyre_and_driving_animation_system_cutout_01.png",
        "rear_wheel_cutout_01",
    )
    w_front = inspect_wheel(
        BACKHOE_DIR / "game_ready" / "backhoe_loader_backhoe_loader_wheel_tyre_and_driving_animation_system_cutout_08.png",
        "front_wheel_cutout_08",
    )

    style_info = {
        "path": str(STYLE_REF),
        "exists": STYLE_REF.exists(),
        "size_bytes": int(STYLE_REF.stat().st_size),
        "sha256": sha256_file(STYLE_REF),
        "dimensions": list(Image.open(STYLE_REF).size),
    }

    report = {
        "db_total_rows": total_rows,
        "db_catalog_161": cat_161,
        "db_backhoe_rows": bh_rows,
        "legacy_folder_counts": legacy_counts,
        "rear_wheel": w_rear,
        "front_wheel": w_front,
        "style_reference": style_info,
    }
    print(json.dumps(report, indent=2))
    meta_out = BACKHOE_DIR / "metadata"
    meta_out.mkdir(parents=True, exist_ok=True)
    (meta_out / "phase14_1_baseline_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
