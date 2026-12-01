import sys, os
sys.path.insert(0, ".")
import cv2
import numpy as np
from core.database import db

a1 = db.get_asset(1)
img_a1 = cv2.imread(a1["original_path"])
h, w = img_a1.shape[:2]

# Stamp "BOOM LABEL" at (1150, 650) with opacity 0.35
overlay = img_a1.copy()
cv2.putText(overlay, "BOOM LABEL", (1150, 650), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (20, 20, 20), 3)
stamped = cv2.addWeighted(overlay, 0.35, img_a1, 0.65, 0)

gray = cv2.cvtColor(stamped, cv2.COLOR_BGR2GRAY)
smooth = cv2.bilateralFilter(gray, 7, 50, 50)
structural_edges = cv2.Canny(smooth, 50, 150)

grad_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
grad_y = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
gradient = cv2.convertScaleAbs(cv2.addWeighted(cv2.absdiff(grad_x, 0), 0.7, cv2.absdiff(grad_y, 0), 0.3, 0))

blurred = cv2.GaussianBlur(gradient, (3, 3), 0)
_, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

kernel_w = max(7, min(21, int(w * 0.008)))
kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_w, 3))
connected = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel, iterations=1)

contours, _ = cv2.findContours(connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

print(f"Total contours found: {len(contours)}")
# Look for contour near (1150, 650)
found_near = []
for cnt in contours:
    x, y, bw, bh = cv2.boundingRect(cnt)
    if abs(x - 1150) < 150 and abs(y - 620) < 100:
        found_near.append((x, y, bw, bh))

print(f"Contours near (1150, 620): {found_near}")

if not found_near:
    # Check Otsu threshold value
    print(f"Otsu threshold value used: {np.mean(thresh[600:700, 1100:1400])}")
    print(f"Gradient stats in region: min={gradient[600:700, 1100:1400].min()}, max={gradient[600:700, 1100:1400].max()}, mean={gradient[600:700, 1100:1400].mean()}")
else:
    for x, y, bw, bh in found_near:
        print(f"\nEvaluating box x={x}, y={y}, w={bw}, h={bh}:")
        aspect = bw / float(bh)
        print(f"  aspect={aspect:.2f}, bw*bh={bw*bh}, w*h*0.015={w*h*0.015}")
        roi_gray = gray[y : y + bh, x : x + bw]
        roi_bin = cv2.adaptiveThreshold(roi_gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 11, 2)
        num_cc, _, stats, _ = cv2.connectedComponentsWithStats(roi_bin)
        valid_chars = 0
        char_boxes = []
        for k in range(1, num_cc):
            _, _, cw, ch, ca = stats[k]
            if (0.25 * bh <= ch <= 0.95 * bh) and (3 <= cw <= bw * 0.45) and ca >= 15:
                fill = ca / float(max(1, cw * ch))
                if 0.12 <= fill <= 0.88:
                    valid_chars += 1
                    char_boxes.append((stats[k][0], stats[k][1], cw, ch))
        print(f"  valid_chars={valid_chars}")
        if valid_chars >= 3:
            char_boxes.sort(key=lambda b: b[0])
            y_centers = [b[1] + b[3] / 2.0 for b in char_boxes]
            y_std = np.std(y_centers)
            med_h = np.median([b[3] for b in char_boxes])
            print(f"  y_std={y_std:.2f}, 0.45*med_h={0.45*med_h:.2f}")
            roi_struct = structural_edges[y : y + bh, x : x + bw]
            edge_density = np.count_nonzero(roi_struct) / float(roi_struct.size)
            print(f"  edge_density on structural edges={edge_density:.3f}")
