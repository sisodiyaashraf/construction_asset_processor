from pathlib import Path
import cv2
import numpy as np
from PIL import Image

MASTER_PATH = Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\mobile_crane_v5\master\mobile_crane_v5_master_vehicle.png")
OUT_DIR = Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\v5_study")


def save_crop(rgba, x0, y0, x1, y1, name, scale=2):
    sub = rgba[y0:y1, x0:x1]
    a = sub[:, :, 3:4].astype(np.float32) / 255.0
    bg = np.full((sub.shape[0], sub.shape[1], 3), (32, 36, 44), dtype=np.float32)
    comp = np.clip(a * sub[:, :, :3] + (1.0 - a) * bg, 0, 255).astype(np.uint8)
    bgr = cv2.cvtColor(comp, cv2.COLOR_RGB2BGR)
    if scale > 1:
        bgr = cv2.resize(bgr, (bgr.shape[1] * scale, bgr.shape[0] * scale), interpolation=cv2.INTER_NEAREST)
    # draw subtle coordinate grid every 50 src px
    step = 50 * scale
    for gx in range(0, bgr.shape[1], step):
        cv2.line(bgr, (gx, 0), (gx, bgr.shape[0]), (70, 90, 120), 1)
        cv2.putText(bgr, str(x0 + gx // scale), (gx + 2, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 220, 255), 1)
    for gy in range(0, bgr.shape[0], step):
        cv2.line(bgr, (0, gy), (bgr.shape[1], gy), (70, 90, 120), 1)
        cv2.putText(bgr, str(y0 + gy // scale), (2, gy + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 220, 255), 1)
    cv2.imwrite(str(OUT_DIR / name), bgr)


def main():
    rgba = np.array(Image.open(MASTER_PATH).convert("RGBA"), dtype=np.uint8)
    save_crop(rgba, 150, 640, 1360, 1080, "zoom_upper_superstructure.png", scale=1)
    save_crop(rgba, 1200, 560, 1620, 900, "zoom_luffing_and_cab.png", scale=2)
    save_crop(rgba, 1850, 75, 2560, 400, "zoom_boom_telescopic_head.png", scale=2)
    save_crop(rgba, 2390, 495, 2560, 815, "zoom_hook_block.png", scale=2)
    save_crop(rgba, 180, 1020, 500, 1420, "zoom_rear_outrigger_ladder.png", scale=2)
    save_crop(rgba, 1730, 880, 2500, 1420, "zoom_front_outrigger_cab.png", scale=1)
    print("Saved all 6 zoom inspection crops.")


if __name__ == "__main__":
    main()
