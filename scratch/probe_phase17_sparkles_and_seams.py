"""Probe sparkles (transparent & opaque), horizontal seam diffs, and oblique top-band rows for terrain textures."""

import json
import pathlib
import cv2
import numpy as np
from PIL import Image

META_DIR = pathlib.Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\environment_assets_v1\metadata")
inv = json.loads((META_DIR / "source_inventory_raw.json").read_text(encoding="utf-8"))["items"]

sparkle_hits = []
seam_stats = []

for it in inv:
    p = pathlib.Path(it["folder"]) / it["filename"]
    with Image.open(p) as im:
        rgba = np.array(im.convert("RGBA"), dtype=np.uint8)
    H, W = rgba.shape[:2]

    # Check bottom-right corner 220x220 for isolated 4-point Gemini sparkle (works on white, transparent, or dark-textured corners)
    roi = rgba[H - 220 : H, W - 220 : W]
    if it["bg_type"] == "rgba_transparent":
        # Any small cluster of alpha>10 in BR corner disconnected from main center?
        n_cc, lbl, st, _ = cv2.connectedComponentsWithStats((roi[:, :, 3] > 8).astype(np.uint8), connectivity=8)
        small = [(int(st[i, 4]), int(st[i, 0]), int(st[i, 1]), int(st[i, 2]), int(st[i, 3])) for i in range(1, n_cc) if 20 <= st[i, 4] <= 3000]
        # Exclude corner touching top/left of ROI
        isolated = [s for s in small if s[1] > 15 and s[2] > 15 and s[1] + s[3] < 210 and s[2] + s[4] < 210]
        if isolated:
            sparkle_hits.append((it["filename"], "transparent_cc", isolated[0]))
    else:
        # Check bright star contrast in [H-180:H-20, W-180:W-20]
        sub = roi[20:195, 20:195, :3]
        gray = cv2.cvtColor(sub, cv2.COLOR_RGB2GRAY).astype(np.float32)
        blur = cv2.GaussianBlur(gray, (31, 31), 0)
        diff = np.abs(gray - blur)
        mx = float(diff.max())
        if mx > 38.0:
            my, mx_x = np.unravel_index(np.argmax(diff), diff.shape)
            # Check locality: mean diff outside 30px radius is small (< 14)
            yy, xx = np.ogrid[:diff.shape[0], :diff.shape[1]]
            far = ((xx - mx_x) ** 2 + (yy - my) ** 2) > 38 ** 2
            bg_noise = float(np.mean(diff[far]))
            if it["bg_type"] == "opaque_white_bg" or bg_noise < 16.0:
                sparkle_hits.append((it["filename"], it["bg_type"], (round(mx, 1), int(W - 220 + 20 + mx_x), int(H - 220 + 20 + my), round(bg_noise, 1))))

    if it["bg_type"] == "opaque_full_frame":
        # Measure horizontal tiling seam: L1 diff between x=0 and x=W-1
        col0 = rgba[:, 0, :3].astype(np.float32)
        col1 = rgba[:, -1, :3].astype(np.float32)
        seam_mae = float(np.mean(np.abs(col0 - col1)))
        seam_stats.append((it["filename"], round(seam_mae, 2)))

print(f"SPARKLE HITS ({len(sparkle_hits)}):")
for s in sparkle_hits:
    print(" ", s)

print(f"\nOPAQUE TEXTURE HORIZONTAL SEAM MAE ({len(seam_stats)}):")
for name, mae in sorted(seam_stats, key=lambda x: -x[1]):
    print(f"  {name}: MAE={mae}")
