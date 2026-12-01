import sys, os
sys.path.insert(0, ".")
import cv2
import numpy as np
from core.database import db
from core.auto_check_engine import compute_dhash, hamming_distance

a29 = db.get_asset(29)
a159 = db.get_asset(159)

p29 = a29["original_path"]
p159 = a159["original_path"]

img29 = cv2.imread(p29)
img159 = cv2.imread(p159)

h29, w29 = img29.shape[:2]
h159, w159 = img159.shape[:2]

dh29 = compute_dhash(cv2.cvtColor(img29, cv2.COLOR_BGR2GRAY))
dh159 = compute_dhash(cv2.cvtColor(img159, cv2.COLOR_BGR2GRAY))
dist = hamming_distance(dh29, dh159)

print(f"Asset #29:")
print(f"  Filename: {a29['filename']}")
print(f"  Dimensions: {w29}x{h29}")
print(f"  Size: {os.path.getsize(p29)} bytes")
print(f"  dHash: {dh29}")

print(f"\nAsset #159:")
print(f"  Filename: {a159['filename']}")
print(f"  Dimensions: {w159}x{h159}")
print(f"  Size: {os.path.getsize(p159)} bytes")
print(f"  dHash: {dh159}")

print(f"\nHamming Distance (dHash): {dist}")

# Create side by side visual comparison image
# Resize both to same height for display
target_h = 600
scale29 = target_h / float(h29)
scale159 = target_h / float(h159)

disp29 = cv2.resize(img29, (int(w29 * scale29), target_h))
disp159 = cv2.resize(img159, (int(w159 * scale159), target_h))

# Draw labels on top
cv2.putText(disp29, f"Asset #29: {a29['filename']}", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
cv2.putText(disp159, f"Asset #159: {a159['filename']}", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)

side_by_side = np.hstack([disp29, disp159])
out_path = "reports/validation/comparison_29_vs_159.png"
cv2.imwrite(out_path, side_by_side)
print(f"\nSaved side-by-side visual comparison to: {out_path}")
