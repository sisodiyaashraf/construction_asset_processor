"""Probe and annotate every connected component across the 8 V4 source sheets
so we can cleanly isolate every required Mobile Crane part (zero sheet dumps!).
"""

from __future__ import annotations

import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

V4_DIR = Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\mobile_crane_v4")
SRC_DIR = V4_DIR / "source_images"
OUT_TMP = Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\v4_source_boxes")
OUT_TMP.mkdir(parents=True, exist_ok=True)

SHEETS = [
    "COMPLETE MODULAR CARRIER CHASSIS.png",
    "DRIVER CABIN AND UPPER OPERATOR CABIN.png",
    "MODULAR ROTATING UPPER SUPERSTRUCTURE.png",
    "COMPLETE TELESCOPIC BOOM SYSTEM.png",
    "HYDRAULIC ARTICULATION SYSTEM.png",
    "COMPLETE WINCH AND HOISTING ASSEMBLY.png",
    "MODULAR OUTRIGGER AND STABILIZER SYSTEM.png",
    "EXTERIOR DETAIL AND MECHANICAL ACCESSORIES.png",
]


def main() -> None:
    catalog = {}
    for sname in SHEETS:
        p = SRC_DIR / sname
        arr = np.array(Image.open(p).convert("RGBA"))
        h, w = arr.shape[:2]
        a = arr[:, :, 3]
        fg = (a > 15).astype(np.uint8)
        n, lbl, st, _ = cv2.connectedComponentsWithStats(fg, 8)
        # Keep significant components (exclude small <1500px noise/sparkles unless >500)
        comps = []
        vis = np.where(a[:, :, None] > 0, arr[:, :, :3], 244).astype(np.uint8).copy()
        idx_c = 0
        for l in range(1, n):
            area = int(st[l, cv2.CC_STAT_AREA])
            if area < 1500:
                continue
            x, y, cw, ch = int(st[l, 0]), int(st[l, 1]), int(st[l, 2]), int(st[l, 3])
            # Exclude BR corner Gemini sparkle (~48x48 at bottom right)
            if x > w * 0.85 and y > h * 0.85 and area < 5000 and int(np.max(a[lbl == l])) < 140:
                continue
            idx_c += 1
            comps.append({"id": idx_c, "bbox": [x, y, x + cw, y + ch], "size": [cw, ch], "area": area})
            cv2.rectangle(vis, (x, y), (x + cw, y + ch), (220, 30, 30), 4)
            cv2.putText(vis, f"#{idx_c} ({cw}x{ch})", (x, max(28, y - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (10, 10, 210), 2, cv2.LINE_AA)
        catalog[sname] = comps
        out_vis = cv2.resize(vis, (1360, int(round(1360 * h / w))), interpolation=cv2.INTER_AREA)
        Image.fromarray(out_vis).save(str(OUT_TMP / f"{p.stem}_boxes.png"))
        print(f"{sname}: {len(comps)} parts -> saved boxes image")
    (OUT_TMP / "source_components_index.json").write_text(json.dumps(catalog, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
