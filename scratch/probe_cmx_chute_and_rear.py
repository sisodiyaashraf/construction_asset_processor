import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1 = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1"
master = np.array(Image.open(V1 / "master" / "cement_mixer_truck_master.png").convert("RGBA"))
manifest = json.loads((V1 / "metadata" / "cement_mixer_component_manifest.json").read_text(encoding="utf-8"))

print("COMPONENTS SUMMARY (id | size | world_xy | cc | tiny_cc):")
for c in manifest["components"]:
    print(f"  {c['component_id']:32s} | {c['width']:4d}x{c['height']:4d} | xy={str(c['world_placement_xy']):12s} | cc={c['cc_count']:3d} | tiny={c['tiny_stray_cc']:3d}")

def save_grid(arr_crop, x_off, y_off, scale, step, out_path):
    h, w = arr_crop.shape[:2]
    # Dark backdrop composite
    a = arr_crop[:, :, 3:4].astype(np.float32) / 255.0
    vis = np.clip(a * arr_crop[:, :, :3].astype(np.float32) + (1.0 - a) * np.array([28, 32, 40], np.float32), 0, 255).astype(np.uint8)
    big = Image.fromarray(vis).resize((w * scale, h * scale), Image.Resampling.NEAREST)
    d = ImageDraw.Draw(big)
    for x in range(0, w, step):
        gx = x_off + x
        col = (255, 110, 110) if gx % 100 == 0 else (90, 140, 180)
        d.line([(x * scale, 0), (x * scale, h * scale)], fill=col, width=1)
        d.text((x * scale + 2, 2), str(gx), fill=(255, 240, 160))
    for y in range(0, h, step):
        gy = y_off + y
        col = (255, 110, 110) if gy % 100 == 0 else (90, 140, 180)
        d.line([(0, y * scale), (w * scale, y * scale)], fill=col, width=1)
        d.text((2, y * scale + 2), str(gy), fill=(255, 240, 160))
    big.save(str(out_path))

save_grid(master[620:940, 200:490], 200, 620, 4, 20, ROOT / "scratch" / "cmx_v1_1_chute_zoom_grid.png")
save_grid(master[250:940, 320:760], 320, 250, 2, 40, ROOT / "scratch" / "cmx_v1_1_rear_zoom_grid.png")
print("Saved coordinate zoom grids.")
