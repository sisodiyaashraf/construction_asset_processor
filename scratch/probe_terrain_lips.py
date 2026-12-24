"""Inspect vertical row structure of the 7 oblique-top terrain textures before side-view flattening."""

import pathlib
import numpy as np
from PIL import Image, ImageDraw

SRC_DIR = pathlib.Path(r"C:\Users\sk\Downloads\construction vehicle\background , environment,other materials and soil,")
STUDY_DIR = pathlib.Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\phase17_study")

targets = [
    "Asphalt terrain texture.png",
    "Concrete terrain texture.png",
    "Limestone terrain texture.png",
    "Marble terrain texture.png",
    "Reinforced concrete terrain.png",
    "Rubble terrain texture.png",
    "Rebar terrain texture.png",
]

rows_vis = []
for name in targets:
    im = Image.open(SRC_DIR / name).convert("RGB")
    w, h = im.size
    sm = im.resize((680, 382), Image.Resampling.LANCZOS)
    d = ImageDraw.Draw(sm)
    for gy in range(0, h, 100):
        ly = int(gy * 382 / h)
        col = (255, 220, 60) if gy % 500 == 0 else (255, 110, 90)
        d.line([(0, ly), (680, ly)], fill=col, width=1)
        d.text((6, ly + 2), str(gy), fill=(255, 240, 120))
    d.text((80, 8), name, fill=(255, 255, 255))
    rows_vis.append(np.array(sm))

# Stack into 2-col grid
while len(rows_vis) % 2:
    rows_vis.append(np.full_like(rows_vis[0], 26))
grid = np.vstack([np.hstack([rows_vis[i], rows_vis[i + 1]]) for i in range(0, len(rows_vis), 2)])
out = STUDY_DIR / "terrain_oblique_cut_lines.png"
Image.fromarray(grid).save(str(out))
print("Saved:", out)
