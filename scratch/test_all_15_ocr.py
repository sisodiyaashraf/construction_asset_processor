import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np
from core.database import db

TARGET_IDS = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]

def analyze_candidate_text(img, x, y, bw, bh):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if len(img.shape) == 3 else img
    roi = gray[y:y+bh, x:x+bw]
    h_img, w_img = gray.shape[:2]
    
    # Text line geometry rules:
    # 1. Height must be reasonable for text (12 to 85px)
    if bh < 12 or bh > 85 or bw < 18:
        return False, 0, 0.0, "Size out of text bounds"
    
    # 2. Aspect ratio: text words/sentences are wide
    aspect = bw / float(bh)
    if aspect < 0.8 or aspect > 20.0:
        return False, 0, 0.0, "Aspect out of text bounds"

    # 3. Structural edge check:
    # Check if a single connected line crosses through the box and extends continuously
    # into the machinery above or below.
    # Crop a margin of 10px around the box
    pad = 8
    y1, y2 = max(0, y - pad), min(h_img, y + bh + pad)
    x1, x2 = max(0, x - pad), min(w_img, x + bw + pad)
    expanded = gray[y1:y2, x1:x2]
    smooth_exp = cv2.bilateralFilter(expanded, 5, 40, 40)
    edges_exp = cv2.Canny(smooth_exp, 50, 150)
    
    # Check if a vertical edge spans the entire height of the expanded box (machine beam/track/hose)
    num_full_verticals = 0
    exp_h = edges_exp.shape[0]
    for col in range(edges_exp.shape[1]):
        if np.count_nonzero(edges_exp[:, col]) > 0.85 * exp_h:
            num_full_verticals += 1
    if num_full_verticals >= 2:
        return False, 0, 0.0, "Machine structural vertical edge crossing"

    # 4. Character extraction via connected components
    _, bin_otsu = cv2.threshold(roi, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    bin_adapt = cv2.adaptiveThreshold(roi, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, 3)
    
    best_chars = 0
    best_score = 0.0

    for b_img in [bin_otsu, cv2.bitwise_not(bin_otsu), bin_adapt, cv2.bitwise_not(bin_adapt)]:
        num_cc, _, stats, centroids = cv2.connectedComponentsWithStats(b_img)
        char_boxes = []
        for k in range(1, num_cc):
            cx, cy, cw, ch, ca = stats[k]
            # Height must be between 30% and 95% of box height
            # Width between 3px and 45% of box width
            if (0.30 * bh <= ch <= 0.95 * bh) and (3 <= cw <= bw * 0.40):
                fill = ca / float(max(1, cw * ch))
                if 0.12 <= fill <= 0.85:
                    char_boxes.append((cx, cy, cw, ch, centroids[k]))
                    
        if len(char_boxes) >= 3:
            char_boxes.sort(key=lambda b: b[0])
            y_centers = [b[4][1] for b in char_boxes]
            y_std = np.std(y_centers)
            median_h = np.median([b[3] for b in char_boxes])
            
            # Baseline horizontal alignment
            if y_std <= 0.38 * median_h:
                # Spacing regularity check
                x_starts = [b[0] for b in char_boxes]
                gaps = [x_starts[i+1] - (char_boxes[i][0] + char_boxes[i][2]) for i in range(len(char_boxes)-1)]
                valid_gaps = [g for g in gaps if -2 <= g <= 2.5 * median_h]
                if len(valid_gaps) >= len(char_boxes) * 0.6:
                    score = min(0.98, round(0.50 + len(char_boxes) * 0.03, 2))
                    if len(char_boxes) > best_chars:
                        best_chars = len(char_boxes)
                        best_score = score

    if best_chars >= 3 and best_score >= 0.50:
        return True, best_chars, best_score, f"Verified text ({best_chars} chars, conf {best_score:.2f})"
    return False, best_chars, best_score, f"Failed OCR character gate (valid chars: {best_chars})"

print(f"{'ID':<4} | {'Filename':<35} | {'Raw Boxes':<10} | {'OCR Gated':<10}")
print("-" * 75)
for aid in TARGET_IDS:
    asset = db.get_asset(aid)
    img = cv2.imread(asset['original_path'])
    if img is None:
        continue
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    
    # Candidate generator
    grad_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    grad_y = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    gradient = cv2.convertScaleAbs(cv2.addWeighted(cv2.absdiff(grad_x, 0), 0.7, cv2.absdiff(grad_y, 0), 0.3, 0))
    blurred = cv2.GaussianBlur(gradient, (3, 3), 0)
    _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    kernel_w = max(7, min(21, int(w * 0.008)))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_w, 3))
    connected = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel, iterations=1)
    contours, _ = cv2.findContours(connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    
    raw = 0
    passed = []
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        if 12 <= bh <= 85 and 18 <= bw <= int(w * 0.25):
            raw += 1
            ok, n_c, sc, r = analyze_candidate_text(img, x, y, bw, bh)
            if ok:
                passed.append((x, y, bw, bh, n_c, sc))
                
    print(f"{aid:<4} | {asset['filename'][:35]:<35} | {raw:<10} | {len(passed):<10}")
    for p in passed:
        print(f"       -> Box: ({p[0]}, {p[1]}, {p[2]}, {p[3]}), Chars: {p[4]}, Conf: {p[5]}")
