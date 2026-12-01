import sys, os
sys.path.insert(0, ".")
import cv2
import numpy as np
from core.database import db

a29 = db.get_asset(29)
a159 = db.get_asset(159)

img29 = cv2.imread(a29["original_path"])
img159 = cv2.imread(a159["original_path"])

diff = np.abs(img29.astype(int) - img159.astype(int))
diff_gray = np.max(diff, axis=2).astype(np.uint8)

# Find where diff is high (>30)
_, thresh = cv2.threshold(diff_gray, 30, 255, cv2.THRESH_BINARY)
num_cc, labels, stats, centroids = cv2.connectedComponentsWithStats(thresh)

print(f"Significant diff clusters: {num_cc - 1}")
for i in range(1, min(10, num_cc)):
    x, y, w, h, area = stats[i]
    if area > 100:
        print(f"  Cluster #{i}: x={x}, y={y}, w={w}, h={h}, area={area} px")

# Check border pixels
print("Border [0, :] diff max:", diff_gray[0, :].max(), "mean:", diff_gray[0, :].mean())
print("Border [-1, :] diff max:", diff_gray[-1, :].max(), "mean:", diff_gray[-1, :].mean())
print("Center diff mean:", diff_gray[500:1000, 1000:1500].mean())
