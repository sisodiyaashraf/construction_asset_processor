import sys, os
sys.path.insert(0, ".")
import cv2
import numpy as np
from core.database import db

a1 = db.get_asset(1)
img_a1 = cv2.imread(a1["original_path"])
h, w = img_a1.shape[:2]

overlay = img_a1.copy()
cv2.putText(overlay, "BOOM LABEL", (1150, 650), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (20, 20, 20), 3)
stamped = cv2.addWeighted(overlay, 0.35, img_a1, 0.65, 0)

# MSER on grayscale
gray = cv2.cvtColor(stamped, cv2.COLOR_BGR2GRAY)
mser = cv2.MSER_create(delta=5, min_area=30, max_area=5000, max_variation=0.35)
regions, bboxes = mser.detectRegions(gray)
print(f"Total MSER bboxes: {len(bboxes)}")

# Check bboxes near boom label
boom_bboxes = [b for b in bboxes if abs(b[0] - 1150) < 250 and abs(b[1] - 650) < 100]
print(f"MSER bboxes near (1150, 650): {len(boom_bboxes)}")
for b in boom_bboxes[:10]:
    print(f"  x={b[0]}, y={b[1]}, w={b[2]}, h={b[3]}")
