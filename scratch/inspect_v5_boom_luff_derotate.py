from pathlib import Path
import math
import cv2
import numpy as np
from PIL import Image

MASTER_PATH = Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\mobile_crane_v5\master\mobile_crane_v5_master_vehicle.png")
OUT_DIR = Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\v5_study")


def rotate_about(arr: np.ndarray, angle_deg_ccw: float, center_xy):
    h, w = arr.shape[:2]
    diag = int(math.ceil(math.hypot(w, h))) + 80
    pad = np.zeros((diag, diag, 4), dtype=np.uint8)
    ox, oy = (diag - w) // 2, (diag - h) // 2
    pad[oy : oy + h, ox : ox + w] = arr
    cx, cy = ox + center_xy[0], oy + center_xy[1]
    rot = np.array(
        Image.fromarray(pad, mode="RGBA").rotate(angle_deg_ccw, resample=Image.Resampling.BICUBIC, center=(cx, cy)),
        dtype=np.uint8,
    )
    return rot, (cx, cy)


def main():
    m = np.array(Image.open(MASTER_PATH).convert("RGBA"), dtype=np.uint8)

    # 1. De-rotate boom clockwise by -17.2936 around pivot (548.0, 741.9)
    # Pillow rotate(+angle) is CCW, so rotate(-17.2936) brings top chord horizontal!
    boom_rot, piv_rot = rotate_about(m, -17.2936, (548.0, 741.9))
    ys, xs = np.where(boom_rot[:, :, 3] > 20)
    # Crop generous band around piv_rot
    px, py = int(round(piv_rot[0])), int(round(piv_rot[1]))
    x0, x1 = max(0, px - 250), min(boom_rot.shape[1], px + 2100)
    y0, y1 = max(0, py - 240), min(boom_rot.shape[0], py + 240)
    sub_b = boom_rot[y0:y1, x0:x1]
    a = sub_b[:, :, 3:4].astype(np.float32) / 255.0
    vis_b = np.clip(a * sub_b[:, :, :3] + (1 - a) * np.array([28, 32, 40]), 0, 255).astype(np.uint8)
    bgr_b = cv2.cvtColor(vis_b, cv2.COLOR_RGB2BGR)
    for gx in range(0, bgr_b.shape[1], 100):
        cv2.line(bgr_b, (gx, 0), (gx, bgr_b.shape[0]), (80, 100, 130), 1)
        cv2.putText(bgr_b, str(gx), (gx + 3, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (210, 230, 255), 1)
    for gy in range(0, bgr_b.shape[0], 50):
        cv2.line(bgr_b, (0, gy), (bgr_b.shape[1], gy), (80, 100, 130), 1)
        cv2.putText(bgr_b, str(gy), (3, gy + 15), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (210, 230, 255), 1)
    cv2.drawMarker(bgr_b, (px - x0, py - y0), (0, 255, 0), cv2.MARKER_CROSS, 24, 2)
    cv2.imwrite(str(OUT_DIR / "boom_derotated_grid.png"), bgr_b)

    # 2. De-rotate luffing hydraulic cylinder & piston clockwise by -32.8676 around lug (1525.0, 618.0)
    luff_rot, lpiv = rotate_about(m, -32.8676, (1525.0, 618.0))
    lpx, lpy = int(round(lpiv[0])), int(round(lpiv[1]))
    lx0, lx1 = max(0, lpx - 420), min(luff_rot.shape[1], lpx + 140)
    ly0, ly1 = max(0, lpy - 110), min(luff_rot.shape[0], lpy + 110)
    sub_l = luff_rot[ly0:ly1, lx0:lx1]
    al = sub_l[:, :, 3:4].astype(np.float32) / 255.0
    vis_l = np.clip(al * sub_l[:, :, :3] + (1 - al) * np.array([28, 32, 40]), 0, 255).astype(np.uint8)
    bgr_l = cv2.cvtColor(vis_l, cv2.COLOR_RGB2BGR)
    for gx in range(0, bgr_l.shape[1], 50):
        cv2.line(bgr_l, (gx, 0), (gx, bgr_l.shape[0]), (80, 100, 130), 1)
        cv2.putText(bgr_l, str(gx), (gx + 2, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (210, 230, 255), 1)
    for gy in range(0, bgr_l.shape[0], 50):
        cv2.line(bgr_l, (0, gy), (bgr_l.shape[1], gy), (80, 100, 130), 1)
        cv2.putText(bgr_l, str(gy), (2, gy + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (210, 230, 255), 1)
    cv2.drawMarker(bgr_l, (lpx - lx0, lpy - ly0), (0, 255, 0), cv2.MARKER_CROSS, 24, 2)
    cv2.imwrite(str(OUT_DIR / "luff_derotated_grid.png"), bgr_l)
    print(f"boom_rot crop origin=({x0},{y0}) piv=({px-x0},{py-y0}) | luff_rot origin=({lx0},{ly0}) piv=({lpx-lx0},{lpy-ly0})")


if __name__ == "__main__":
    main()
