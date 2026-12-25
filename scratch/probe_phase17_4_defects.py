import cv2
import numpy as np
from pathlib import Path
from PIL import Image

r = Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\environment_assets_v2")
ld = np.array(Image.open(r / "backgrounds/bg_layer_d_distant_buildings_and_cranes.png").convert("RGBA"))
xs_r = np.where(ld[:, 3200:, 3] > 0)[1] + 3200
xs_l = np.where(ld[:, :200, 3] > 0)[1]
print("LayerD >3200:", int(xs_r.min()), "..", int(xs_r.max()), "| <200:", int(xs_l.min()) if len(xs_l) else None, "..", int(xs_l.max()) if len(xs_l) else None)

br = np.array(Image.open(r / "construction_materials/Individual bricks.png").convert("RGBA"))
nb, lb, sb, _ = cv2.connectedComponentsWithStats((br[:, :, 3] > 10).astype(np.uint8))
print("Bricks CCs:", nb - 1)
for i in range(1, nb):
    x, y, w, h, a = sb[i]
    # Check interior alpha holes using fillPoly / morphology or top-right corner
    patch = br[y : y + h, x : x + w, 3]
    tr = patch[:30, -30:]
    has_hole = int((tr == 0).sum()) > 120
    if has_hole:
        print(f"  Brick #{i}: xywh=({x},{y},{w},{h}), area={a}, tr_zero={int((tr==0).sum())}")

ma = np.array(Image.open(r / "rocks/Individual marble pieces.png").convert("RGBA"))
nm, lm, sm, _ = cv2.connectedComponentsWithStats((ma[:, :, 3] > 10).astype(np.uint8))
print("Marble CCs:", nm - 1)
for i in range(1, nm):
    x, y, w, h, a = sm[i]
    patch = ma[y : y + h, x : x + w, 3]
    tl = patch[:42, :42]
    has_hole = int((tl == 0).sum()) > 300
    if has_hole:
        print(f"  Marble #{i}: xywh=({x},{y},{w},{h}), area={a}, tl_zero={int((tl==0).sum())}")
