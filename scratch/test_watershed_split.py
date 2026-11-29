import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import db
import cv2
import numpy as np

r53 = db.get_asset(53)
img = cv2.imread(r53["original_path"])
h, w = img.shape[:2]
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

# Box 3: x=639, y=46, w=632, h=710
x, y, bw, bh = 639, 46, 632, 710
crop = img[y:y+bh, x:x+bw]
crop_gray = gray[y:y+bh, x:x+bw]

# Threshold from background (background is white ~255)
_, binary = cv2.threshold(crop_gray, 240, 255, cv2.THRESH_BINARY_INV)

# Distance transform
dist = cv2.distanceTransform(binary, cv2.DIST_L2, 5)
print(f"Crop shape: {crop.shape}, binary foreground: {np.count_nonzero(binary)}")
print(f"Dist max: {np.max(dist)}")

# Check vertical projection of foreground pixels across columns
col_proj = np.sum(binary > 0, axis=0) # sum along Y
print(f"Col proj shape: {col_proj.shape}")
# Find local minima / valleys in col_proj where tools connect with a narrow neck
# Smoothing the column projection
kernel = np.ones(15) / 15
smoothed_proj = np.convolve(col_proj, kernel, mode='same')

# Find valleys (where smoothed_proj drops significantly between peaks)
peaks = []
valleys = []
for col_idx in range(20, len(smoothed_proj)-20):
    val = smoothed_proj[col_idx]
    if val < 50: # Empty column or very narrow neck
        valleys.append(col_idx)

print(f"Columns with valley/neck (<50 px fg): {len(valleys)}")
# Find distinct separation points
cuts = []
if valleys:
    in_gap = False
    gap_start = 0
    for v in range(len(smoothed_proj)):
        if smoothed_proj[v] < 40:
            if not in_gap:
                in_gap = True
                gap_start = v
        else:
            if in_gap:
                in_gap = False
                cuts.append((gap_start + v) // 2)

print(f"Identified vertical cut columns inside Box 3: {cuts}")
