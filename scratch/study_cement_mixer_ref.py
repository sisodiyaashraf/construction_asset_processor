import pathlib
import cv2
import numpy as np
from PIL import Image

REF = pathlib.Path(r"C:\Users\sk\Downloads\construction vehicle\Cement Mixer Truck.png")
arr = np.array(Image.open(REF).convert("RGBA"), dtype=np.uint8)
H, W = arr.shape[:2]
alpha = arr[:, :, 3]
rgb = arr[:, :, :3]
print(f"Shape: {W}x{H}, alpha min={alpha.min()} max={alpha.max()}, a==0 pct={(alpha==0).mean()*100:.2f}%, a==255 pct={(alpha==255).mean()*100:.2f}%")
print("Corner pixels TL, TR, BL, BR:")
for name, (y, x) in [("TL", (10, 10)), ("TR", (10, W-10)), ("BL", (H-10, 10)), ("BR", (H-10, W-10))]:
    print(f"  {name}: RGBA={arr[y, x].tolist()}")

# Check bottom-right corner sparkle region
br = arr[H-250:H, W-250:W]
nonwhite_br = np.any(br[:, :, :3] < 245, axis=2) & (br[:, :, 3] > 0)
ys, xs = np.where(nonwhite_br)
if len(ys):
    print(f"BR non-white/non-transparent count={len(ys)}, x=[{W-250+xs.min()}..{W-250+xs.max()}], y=[{H-250+ys.min()}..{H-250+ys.max()}]")
else:
    print("BR clean")

# Find truck bounding box (pixels darker than 240 with alpha > 20)
fg_rough = (np.min(rgb, axis=2) < 240) & (alpha > 20)
# exclude BR corner sparkle
fg_rough[H-250:H, W-250:W] = False
ys, xs = np.where(fg_rough)
print(f"Rough truck bbox: x=[{xs.min()}..{xs.max()}] (w={xs.max()-xs.min()+1}), y=[{ys.min()}..{ys.max()}] (h={ys.max()-ys.min()+1})")

# Check if interior white enclosed pockets exist (e.g. ladder rungs, rear frame, cab windows, between axles)
white_bg = (np.min(rgb, axis=2) > 245) & (alpha > 200)
n_lbl, lbl, stats, cents = cv2.connectedComponentsWithStats(white_bg.astype(np.uint8), connectivity=4)
print(f"White (a>200) connected components: {n_lbl}")
big_whites = []
for i in range(1, n_lbl):
    x, y, w, h, area = stats[i]
    if area >= 15:
        big_whites.append((area, int(x), int(y), int(w), int(h), round(float(cents[i][0]),1), round(float(cents[i][1]),1)))
big_whites.sort(reverse=True)
print("Top 40 white regions (area, x, y, w, h, cx, cy):")
for row in big_whites[:40]:
    print(" ", row)
