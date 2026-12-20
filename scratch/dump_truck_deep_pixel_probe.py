"""Probe bottom-right alpha corner marks, #8 sub-components, #11 bounds, and #10/#15 rim fringes."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = Path(r"C:\Users\sk\Downloads\construction vehicle\new dump truck assets parts")
PREP_ROOT = ROOT / "output" / "prepared_sprites" / "dump_truck"

files = sorted([p for p in SRC_DIR.rglob("*") if p.is_file() and p.suffix.lower() == ".png"])

print("=== BOTTOM-RIGHT CORNER ALPHA PROBE (180x180 corner) ===")
corner_tiles = []
for idx, p in enumerate(files, start=1):
    with Image.open(p) as im:
        rgba = np.array(im.convert("RGBA"))
    h, w = rgba.shape[:2]
    # Check BR 180x180 corner far from center object
    cr = rgba[h - 180 : h, w - 180 : w]
    ca = cr[:, :, 3]
    nz = int(np.count_nonzero(ca > 0))
    max_a = int(ca.max())
    # Also check top-left, top-right, bottom-left 140x140 corners
    tl_nz = int(np.count_nonzero(rgba[:140, :140, 3] > 0))
    tr_nz = int(np.count_nonzero(rgba[:140, w - 140 :, 3] > 0))
    bl_nz = int(np.count_nonzero(rgba[h - 140 :, :140, 3] > 0))
    print(f"[{idx:2d}] {p.name[:44]:44s} | BR_nz={nz:5d} (max_a={max_a:3d}) | TL={tl_nz:4d} TR={tr_nz:4d} BL={bl_nz:4d}")

    # Render BR 180x180 alpha amplified on black so we can inspect exact sparkle location
    vis = np.zeros((180, 180, 3), dtype=np.uint8)
    vis[:, :, 1] = np.clip(ca.astype(np.float32) * 3.0, 0, 255).astype(np.uint8)
    vis[:, :, 2] = np.clip(ca.astype(np.float32) * 3.0, 0, 255).astype(np.uint8)
    cv2.putText(vis, f"#{idx} nz={nz} ma={max_a}", (4, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1)
    corner_tiles.append(vis)

rows = [np.hstack(corner_tiles[i : i + 5]) for i in range(0, len(corner_tiles), 5)]
cv2.imwrite(str(PREP_ROOT / "previews" / "phase2_br_corner_alpha_probe.png"), np.vstack(rows))

# Inspect #8 components carefully
p8 = files[7]
with Image.open(p8) as im:
    r8 = np.array(im.convert("RGBA"))
m8 = (r8[:, :, 3] > 10).astype(np.uint8) * 255
m8 = cv2.morphologyEx(m8, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
nl, _, st, _ = cv2.connectedComponentsWithStats(m8, connectivity=8)
print("\n=== #8 MULTI-PART SHEET COMPONENTS ===")
for li in range(1, nl):
    x, y, bw, bh, area = [int(v) for v in st[li]]
    if area > 1000:
        print(f"  part: x={x} y={y} w={bw} h={bh} area={area}")

# Inspect #11 fuel tank margin & #10/#15 halo alpha distribution
for fid in (10, 11, 15, 18, 19, 20):
    with Image.open(files[fid - 1]) as im:
        rf = np.array(im.convert("RGBA"))
    a = rf[:, :, 3]
    ys, xs = np.where(a > 10)
    h, w = rf.shape[:2]
    print(f"\n#{fid} ({files[fid-1].name}) canvas={w}x{h} bbox=({xs.min()},{ys.min()})->({xs.max()},{ys.max()})")
    semi = rf[(a > 0) & (a < 255)]
    if len(semi) > 0:
        bright_semi = int(np.count_nonzero((semi[:, 0] > 200) & (semi[:, 1] > 200) & (semi[:, 2] > 200)))
        print(f"  semi-transparent px={len(semi)}, bright(>200)={bright_semi} ({100.0*bright_semi/len(semi):.1f}%)")
