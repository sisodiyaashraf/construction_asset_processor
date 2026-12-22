import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

REF_NEW = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane\full crane new.png")
OUT_DIR = Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\v6_study")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def save_grid_crop(bgr: np.ndarray, x0: int, y0: int, x1: int, y1: int, name: str, scale: int = 1):
    sub = bgr[y0:y1, x0:x1].copy()
    if scale > 1:
        sub = cv2.resize(sub, (sub.shape[1] * scale, sub.shape[0] * scale), interpolation=cv2.INTER_NEAREST)
    step = 50 * scale
    for gx in range(0, sub.shape[1], step):
        cv2.line(sub, (gx, 0), (gx, sub.shape[0]), (75, 95, 125), 1)
        cv2.putText(sub, str(x0 + gx // scale), (gx + 2, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (200, 225, 255), 1)
    for gy in range(0, sub.shape[0], step):
        cv2.line(sub, (0, gy), (sub.shape[1], gy), (75, 95, 125), 1)
        cv2.putText(sub, str(y0 + gy // scale), (2, gy + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (200, 225, 255), 1)
    cv2.imwrite(str(OUT_DIR / name), sub)


def main():
    rgb = np.array(Image.open(REF_NEW).convert("RGB"), dtype=np.uint8)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    H, W = rgb.shape[:2]

    # Sample background RGB in clean dark areas (e.g. x=50..200, y=100..400 and bottom x=2250..2350, y=1350..1450)
    bg_tl = rgb[100:400, 50:200]
    bg_tr = rgb[80:200, 1200:1400]
    bg_bl = rgb[1350:1480, 2200:2350]
    print("bg_tl median RGB:", np.median(bg_tl.reshape(-1, 3), axis=0).tolist(), "std:", np.std(bg_tl.reshape(-1, 3), axis=0).round(2).tolist())
    print("bg_tr median RGB:", np.median(bg_tr.reshape(-1, 3), axis=0).tolist(), "std:", np.std(bg_tr.reshape(-1, 3), axis=0).round(2).tolist())
    print("bg_bl median RGB:", np.median(bg_bl.reshape(-1, 3), axis=0).tolist(), "std:", np.std(bg_bl.reshape(-1, 3), axis=0).round(2).tolist())

    # Full 100px coordinate grid
    full_g = bgr.copy()
    for gx in range(0, W, 100):
        cv2.line(full_g, (gx, 0), (gx, H), (70, 90, 120) if gx % 500 else (60, 60, 210), 1)
        if gx % 200 == 0:
            cv2.putText(full_g, str(gx), (gx + 3, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (190, 220, 255), 2)
    for gy in range(0, H, 100):
        cv2.line(full_g, (0, gy), (W, gy), (70, 90, 120) if gy % 500 else (60, 60, 210), 1)
        if gy % 200 == 0:
            cv2.putText(full_g, str(gy), (6, gy + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (190, 220, 255), 2)
    cv2.imwrite(str(OUT_DIR / "ref_v6_grid.png"), full_g)

    save_grid_crop(bgr, 120, 640, 1460, 1120, "zoom_v6_upper.png", scale=1)
    save_grid_crop(bgr, 1020, 560, 1650, 940, "zoom_v6_hyd_cab.png", scale=2)
    save_grid_crop(bgr, 220, 660, 520, 880, "zoom_v6_rear_pulley_cw.png", scale=2)
    save_grid_crop(bgr, 2220, 120, 2460, 860, "zoom_v6_tip_hook.png", scale=2)
    save_grid_crop(bgr, 400, 1180, 2150, 1480, "zoom_v6_wheels.png", scale=1)
    print("Saved all V6 study images.")


if __name__ == "__main__":
    main()
