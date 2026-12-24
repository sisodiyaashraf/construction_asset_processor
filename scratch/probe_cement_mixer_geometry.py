import pathlib
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

REF = pathlib.Path(r"C:\Users\sk\Downloads\construction vehicle\Cement Mixer Truck.png")
arr = np.array(Image.open(REF).convert("RGBA"), dtype=np.uint8)
H, W = arr.shape[:2]
al = arr[:, :, 3]
rgb = arr[:, :, :3]

# 1. Connected components of alpha > 5
n_cc, lbl, st, cent = cv2.connectedComponentsWithStats((al > 5).astype(np.uint8), connectivity=8)
print(f"Total alpha>5 CCs: {n_cc - 1}")
ccs = []
for i in range(1, n_cc):
    x, y, w, h, area = [int(v) for v in st[i]]
    ccs.append((area, x, y, w, h))
ccs.sort(reverse=True)
for row in ccs[:20]:
    print("  CC:", row)

# Check semi-transparent boundary edge white halo
fg = al > 15
er = cv2.erode(fg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
eb = fg & (~er)
we = eb & (rgb[:, :, 0] >= 242) & (rgb[:, :, 1] >= 242) & (rgb[:, :, 2] >= 242)
print(f"Border halo pixels (>=242): {int(we.sum())} / {int(eb.sum())} ({100.0*we.sum()/max(1,eb.sum()):.2f}%)")

# 2. Detect yellow-orange inner wheel rims (4 wheels) to get exact centers & tyre radii
# Inner orange hub mask below y=1000
hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
# Orange: H in [10..28], S > 100, V > 100
orange_wheels = (hsv[:, :, 0] >= 10) & (hsv[:, :, 0] <= 28) & (hsv[:, :, 1] > 100) & (hsv[:, :, 2] > 100) & (al > 200)
orange_wheels[:1010, :] = False
n_w, _, st_w, cent_w = cv2.connectedComponentsWithStats(orange_wheels.astype(np.uint8), connectivity=8)
wheels = []
for i in range(1, n_w):
    x, y, w, h, area = [int(v) for v in st_w[i]]
    if area > 2000:
        cx, cy = float(cent_w[i][0]), float(cent_w[i][1])
        # Compute full tyre bounding box by checking bottommost dark tyre pixels around cx +/- 170
        sub_al = al[970:1300, max(0, x-75):min(W, x+w+75)] > 128
        ys_t, xs_t = np.where(sub_al)
        ty0, ty1 = 970 + int(ys_t.min()), 970 + int(ys_t.max())
        # bottom radius from cy to ty1 -> full tyre check
        r_est = ty1 - cy
        wheels.append((cx, cy, w, h, area, ty0, ty1, r_est))
wheels.sort()
print("Detected 4 wheels:")
for idx, (cx, cy, rw, rh, area, ty0, ty1, r_est) in enumerate(wheels, 1):
    # Refine horizontal span along y = int(cy)
    row_a = al[int(round(cy)), max(0, int(cx)-200):min(W, int(cx)+200)] > 128
    xs_row = np.where(row_a)[0]
    tx0 = max(0, int(cx)-200) + int(xs_row.min())
    tx1 = max(0, int(cx)-200) + int(xs_row.max())
    w_diam = tx1 - tx0 + 1
    cx_true = 0.5 * (tx0 + tx1)
    print(f"  Axle {idx}: hub_center=({cx:.1f},{cy:.1f}) rim=({rw}x{rh}) x=[{tx0}..{tx1}] w_diam={w_diam} y_bot={ty1} cx_true={cx_true:.1f}")

# 3. Draw dark-background coordinate grid overlay
bg = np.full((H, W, 3), (22, 26, 32), dtype=np.uint8)
a_f = al[:, :, None].astype(np.float32) / 255.0
comp = np.clip(a_f * rgb.astype(np.float32) + (1.0 - a_f) * bg.astype(np.float32), 0, 255).astype(np.uint8)
im = Image.fromarray(comp)
draw = ImageDraw.Draw(im)
for gx in range(0, W, 100):
    col = (255, 180, 40) if gx % 500 == 0 else (70, 85, 105)
    draw.line([(gx, 0), (gx, H)], fill=col, width=2 if gx % 500 == 0 else 1)
    if gx % 100 == 0:
        draw.text((gx + 4, 8), str(gx), fill=(255, 220, 120))
for gy in range(0, H, 100):
    col = (255, 180, 40) if gy % 500 == 0 else (70, 85, 105)
    draw.line([(0, gy), (W, gy)], fill=col, width=2 if gy % 500 == 0 else 1)
    draw.text((8, gy + 4), str(gy), fill=(255, 220, 120))

out_grid = pathlib.Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\cement_mixer_grid.png")
im.save(str(out_grid))
print("Saved grid:", out_grid)
