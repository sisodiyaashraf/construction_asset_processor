import pathlib
import numpy as np
from PIL import Image, ImageDraw

REF = pathlib.Path(r"C:\Users\sk\Downloads\construction vehicle\Cement Mixer Truck.png")
arr = np.array(Image.open(REF).convert("RGBA"), dtype=np.uint8)
H, W = arr.shape[:2]

# Dark bg composite for clear edge visibility
bg = np.full((H, W, 3), (26, 30, 38), dtype=np.uint8)
a = arr[:, :, 3:4].astype(np.float32) / 255.0
comp = np.clip(a * arr[:, :, :3].astype(np.float32) + (1.0 - a) * bg.astype(np.float32), 0, 255).astype(np.uint8)

out_dir = pathlib.Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\cmx_study")
out_dir.mkdir(parents=True, exist_ok=True)

crops = {
    "01_rear_hopper_chute_ladder.png": (200, 240, 960, 980, 50),
    "02_front_support_tank_exhaust.png": (1480, 410, 2020, 970, 50),
    "03_driver_cabin_front.png": (1940, 390, 2520, 1180, 50),
    "04_chassis_wheels_tanks.png": (340, 810, 2490, 1295, 100),
}

for name, (x0, y0, x1, y1, step) in crops.items():
    sub = Image.fromarray(comp[y0:y1, x0:x1].copy())
    draw = ImageDraw.Draw(sub)
    for gx in range((x0 // step) * step, x1, step):
        lx = gx - x0
        if 0 <= lx < (x1 - x0):
            draw.line([(lx, 0), (lx, y1 - y0)], fill=(255, 170, 50) if gx % 100 == 0 else (70, 85, 105), width=1)
            if gx % 100 == 0:
                draw.text((lx + 2, 2), str(gx), fill=(255, 220, 120))
    for gy in range((y0 // step) * step, y1, step):
        ly = gy - y0
        if 0 <= ly < (y1 - y0):
            draw.line([(0, ly), (x1 - x0, ly)], fill=(255, 170, 50) if gy % 100 == 0 else (70, 85, 105), width=1)
            if gy % 100 == 0:
                draw.text((2, ly + 2), str(gy), fill=(255, 220, 120))
    sub.save(str(out_dir / name))

# Check cab glass alpha inside window (x=2200..2360, y=550..660)
win = arr[560:640, 2220:2320]
print("Cab window alpha min/max/mean:", int(win[:, :, 3].min()), int(win[:, :, 3].max()), round(float(win[:, :, 3].mean()), 1))
# Check bright halo pixels along exterior edge
al = arr[:, :, 3]
fg = al > 15
import cv2
er = cv2.erode(fg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
eb = fg & (~er)
rgb = arr[:, :, :3]
we = eb & (rgb[:, :, 0] >= 242) & (rgb[:, :, 1] >= 242) & (rgb[:, :, 2] >= 242)
wys, wxs = np.where(we)
print("White border pixels sample coords:", list(zip(wxs[:10].tolist(), wys[:10].tolist())))
print("Saved study crops to", out_dir)
