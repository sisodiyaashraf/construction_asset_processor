import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np
from core.database import db

TARGET_IDS = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]

def enhanced_character_gate(gray, x, y, bw, bh, structural_edges):
    roi = gray[y:y+bh, x:x+bw]
    if roi.size == 0 or bw < 16 or bh < 10:
        return False, 0, 0.0, "Too small"

    # Pre-check: if structural edges dominate this box, it's a machine edge
    roi_struct = structural_edges[y:y+bh, x:x+bw]
    if roi_struct.size > 0:
        edge_density = np.count_nonzero(roi_struct) / float(roi.size)
        if edge_density > 0.35:
            return False, 0, 0.0, "Structural edge density too high"
        vert_proj = np.sum(roi_struct > 0, axis=1)
        if np.count_nonzero(vert_proj > 0) > (bh * 0.80):
            return False, 0, 0.0, "Continuous structural edge"

    # Adaptive binarization (test both polarities: dark-on-light and light-on-dark)
    bin_inv = cv2.adaptiveThreshold(roi, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 15, 3)
    bin_norm = cv2.bitwise_not(bin_inv)
    
    best_chars = 0
    best_score = 0.0
    
    for b_img in [bin_inv, bin_norm]:
        num_cc, _, stats, centroids = cv2.connectedComponentsWithStats(b_img)
        char_boxes = []
        for k in range(1, num_cc):
            cx, cy, cw, ch, ca = stats[k]
            # Real characters in a text box:
            # - Height between 25% and 90% of box height
            # - Aspect ratio (width/height) between 0.15 and 1.8
            # - Area fill (solidity) between 0.15 and 0.85
            if (0.25 * bh <= ch <= 0.95 * bh) and (cw >= 3) and (0.15 <= cw / float(ch) <= 1.8):
                fill = ca / float(cw * ch)
                if 0.15 <= fill <= 0.85:
                    char_boxes.append((cx, cy, cw, ch, centroids[k]))
                    
        if len(char_boxes) >= 3:
            # Sort by x coordinate
            char_boxes.sort(key=lambda b: b[0])
            # Check baseline alignment: y-centers should be roughly on the same horizontal line
            y_centers = [b[4][1] for b in char_boxes]
            y_std = np.std(y_centers)
            median_h = np.median([b[3] for b in char_boxes])
            
            if y_std <= (0.35 * median_h):
                # Check horizontal spacing consistency
                x_starts = [b[0] for b in char_boxes]
                gaps = [x_starts[i+1] - (char_boxes[i][0] + char_boxes[i][2]) for i in range(len(char_boxes)-1)]
                # Gaps shouldn't be negative (huge overlap) or massively varied
                valid_gaps = [g for g in gaps if -2 <= g <= 2.5 * median_h]
                if len(valid_gaps) >= 2:
                    score = min(0.95, round(0.50 + len(char_boxes) * 0.05, 2))
                    if len(char_boxes) > best_chars:
                        best_chars = len(char_boxes)
                        best_score = score

    if best_chars >= 3 and best_score >= 0.50:
        return True, best_chars, best_score, "Valid text characters"
    return False, best_chars, best_score, f"Failed OCR gate (chars: {best_chars})"

print("TESTING ENHANCED OCR GATE ON RAW DETECTIONS:")
print("-" * 75)
for aid in TARGET_IDS:
    asset = db.get_asset(aid)
    orig_p = asset['original_path']
    img = cv2.imread(orig_p)
    if img is None:
        continue
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    smooth = cv2.bilateralFilter(gray, 7, 50, 50)
    struct_edges = cv2.Canny(smooth, 50, 150)
    
    # Run base OpenCV detector contours:
    # Morphological gradient
    grad_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    grad_y = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    gradient = cv2.convertScaleAbs(cv2.addWeighted(cv2.absdiff(grad_x, 0), 0.7, cv2.absdiff(grad_y, 0), 0.3, 0))
    blurred = cv2.GaussianBlur(gradient, (3, 3), 0)
    _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    kernel_w = max(7, min(21, int(w * 0.008)))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_w, 3))
    connected = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel, iterations=1)
    contours, _ = cv2.findContours(connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    
    raw_cands = []
    gated_cands = []
    
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        if 10 <= bh <= 85 and 14 <= bw <= int(w * 0.25) and (0.6 <= bw/float(bh) <= 15.0):
            raw_cands.append((x, y, bw, bh))
            passed, n_chars, conf, reason = enhanced_character_gate(gray, x, y, bw, bh, struct_edges)
            if passed:
                gated_cands.append((x, y, bw, bh, n_chars, conf))
                
    print(f"Asset #{aid:<3} | {asset['filename'][:35]:<35} | Raw: {len(raw_cands):<2} | Gated: {len(gated_cands):<2}")
    if gated_cands:
        for c in gated_cands:
            print(f"   -> Box: ({c[0]}, {c[1]}, {c[2]}, {c[3]}), Chars: {c[4]}, Conf: {c[5]}")
