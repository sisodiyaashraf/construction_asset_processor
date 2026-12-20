"""Measure exact visual geometry of `full Mobile Crane for refernce.png` and compare
against the isolated connected-component candidates from source_images/.
"""

from __future__ import annotations

import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

V4_DIR = Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\mobile_crane_v4")
SRC_DIR = V4_DIR / "source_images"
REF_PATH = SRC_DIR / "full Mobile Crane for refernce.png"


def main() -> None:
    ref = np.array(Image.open(REF_PATH).convert("RGBA"))
    rh, rw = ref.shape[:2]
    ra = ref[:, :, 3]
    ys, xs = np.where(ra > 20)
    print(f"Reference image: {rw}x{rh}, crane bbox=[{xs.min()}, {ys.min()}, {xs.max()+1}, {ys.max()+1}], ground_y={ys.max()}")

    # Measure all 5 wheel circles near bottom y = [1140..1420] on reference using HoughCircles or connected dark rubber rings
    bottom_strip = ref[1150:1430, 450:2300]
    gray = cv2.cvtColor(bottom_strip[:, :, :3], cv2.COLOR_RGB2GRAY)
    circles = cv2.HoughCircles(
        cv2.GaussianBlur(gray, (5, 5), 1.5),
        cv2.HOUGH_GRADIENT,
        dp=1.2,
        minDist=200,
        param1=100,
        param2=45,
        minRadius=85,
        maxRadius=130,
    )
    if circles is not None:
        pts = sorted([(float(x + 450), float(y + 1150), float(r)) for x, y, r in circles[0]], key=lambda t: t[0])
        print("Detected Reference Wheels (x, y, r):")
        for p in pts:
            print(f"  cx={p[0]:.1f}, cy={p[1]:.1f}, r={p[2]:.1f} (diam={2*p[2]:.1f})")

    # Inspect axle hubs in COMPLETE MODULAR CARRIER CHASSIS.png comp #1
    cat_idx = json.loads((Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\v4_source_boxes\source_components_index.json")).read_text())
    ch_box = cat_idx["COMPLETE MODULAR CARRIER CHASSIS.png"][0]["bbox"]
    ch_img = np.array(Image.open(SRC_DIR / "COMPLETE MODULAR CARRIER CHASSIS.png").convert("RGBA"))
    ch_sub = ch_img[ch_box[1]:ch_box[3], ch_box[0]:ch_box[2]]
    # Detect the 5 small grey axle hub circles along lower chassis (y in 130..210)
    ch_gray = cv2.cvtColor(ch_sub[:, :, :3], cv2.COLOR_RGB2GRAY)
    ch_circles = cv2.HoughCircles(
        cv2.GaussianBlur(ch_gray, (5, 5), 1.0),
        cv2.HOUGH_GRADIENT,
        dp=1.0,
        minDist=95,
        param1=80,
        param2=22,
        minRadius=14,
        maxRadius=32,
    )
    print(f"\nChassis #1 size={ch_sub.shape[1]}x{ch_sub.shape[0]} (world offset={ch_box[:2]}):")
    if ch_circles is not None:
        cpts = sorted([(float(x), float(y), float(r)) for x, y, r in ch_circles[0] if y > ch_sub.shape[0] * 0.55], key=lambda t: t[0])
        for p in cpts:
            print(f"  chassis_hub local=({p[0]:.1f}, {p[1]:.1f}) r={p[2]:.1f}")


if __name__ == "__main__":
    main()
