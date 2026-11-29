import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np

def test_box_text(img, x, y, bw, bh):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if len(img.shape) == 3 else img
    roi = gray[y:y+bh, x:x+bw]
    
    # 1. Stroke / component analysis
    # Try Otsu + Adaptive
    _, bin_otsu = cv2.threshold(roi, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    bin_adapt = cv2.adaptiveThreshold(roi, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, 3)
    
    for b_img in [bin_otsu, cv2.bitwise_not(bin_otsu), bin_adapt, cv2.bitwise_not(bin_adapt)]:
        num_cc, _, stats, centroids = cv2.connectedComponentsWithStats(b_img)
        char_boxes = []
        for k in range(1, num_cc):
            cx, cy, cw, ch, ca = stats[k]
            # Height between 30% and 95% of box height
            # Width >= 3, aspect between 0.1 and 2.0
            if (0.3 * bh <= ch <= 0.98 * bh) and (3 <= cw <= bw * 0.4):
                fill = ca / float(cw * ch)
                if 0.10 <= fill <= 0.90:
                    char_boxes.append((cx, cy, cw, ch, centroids[k]))
                    
        if len(char_boxes) >= 3:
            char_boxes.sort(key=lambda b: b[0])
            y_centers = [b[4][1] for b in char_boxes]
            y_std = np.std(y_centers)
            median_h = np.median([b[3] for b in char_boxes])
            
            # Baseline alignment
            if y_std <= 0.40 * median_h:
                # Check for structural continuity outside the box:
                # Does a contour cross the box top/bottom continuously?
                # Check 5px above and 5px below the box
                h_img, w_img = gray.shape[:2]
                top_y = max(0, y - 5)
                bot_y = min(h_img, y + bh + 5)
                outside_strip = gray[top_y:bot_y, x:x+bw]
                # If text, the background above/below is uniform
                return True, len(char_boxes), min(0.98, round(0.55 + len(char_boxes) * 0.03, 2))

    return False, 0, 0.0

from core.database import db
a55 = db.get_asset(55)
im55 = cv2.imread(a55['original_path'])
res = test_box_text(im55, 49, 24, 520, 48)
print("Asset 55 banner text test:", res)
