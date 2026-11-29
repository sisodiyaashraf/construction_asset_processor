import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np
from core.database import db

TARGET_IDS = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]

def is_valid_watermark_mark(img_bgr, abs_x, abs_y, bw, bh, cname):
    roi = img_bgr[abs_y:abs_y+bh, abs_x:abs_x+bw]
    if roi.size == 0 or bw < 14 or bh < 14:
        return False, "Too small"

    # Convert to HSV
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    h_chan, s_chan, v_chan = cv2.split(hsv)
    
    mean_sat = np.mean(s_chan)
    mean_val = np.mean(v_chan)
    
    # 1. Real digital watermarks / Gemini sparkle logos:
    # They are either:
    # (a) Semi-transparent white/gray overlay (saturation is low: < 45, or brightness is high: > 200)
    # (b) Uniform thin strokes with high contrast against the local background
    
    # Natural dirt, soil, gravel pebbles:
    # They are dark brown / saturated orange-brown (mean_sat > 60 and mean_val < 150)
    if mean_sat > 65 and mean_val < 160:
        return False, f"Opaque soil/gravel texture (sat={mean_sat:.1f}, val={mean_val:.1f})"
        
    # Check stroke uniformity / edge structure:
    # Watermark contours have stroke thickness < 6px
    gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray_roi, 50, 150)
    edge_ratio = np.count_nonzero(edges) / float(bw * bh)
    if edge_ratio < 0.05:
        return False, "No distinct stroke edges"
        
    return True, "Valid watermark signature"

print("TESTING WATERMARK FILTER ON CORNER CANDIDATES:")
print("-" * 75)

for aid in TARGET_IDS:
    asset = db.get_asset(aid)
    img = cv2.imread(asset['original_path'])
    if img is None:
        continue
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    
    corner_zones = [
        ("Bottom-Right Corner", int(w * 0.85), int(h * 0.82), w, h, True),
        ("Bottom-Left Corner", 0, int(h * 0.82), int(w * 0.15), h, False),
        ("Top-Right Corner", int(w * 0.85), 0, w, int(h * 0.18), False),
        ("Top-Left Corner", 0, 0, int(w * 0.15), int(h * 0.18), False),
    ]
    
    raw_cands = []
    gated_cands = []
    
    for cname, cx1, cy1, cx2, cy2, is_br in corner_zones:
        roi = gray[cy1:cy2, cx1:cx2]
        if roi.size == 0:
            continue
        grad_x = cv2.Sobel(roi, cv2.CV_32F, 1, 0, ksize=3)
        grad_y = cv2.Sobel(roi, cv2.CV_32F, 0, 1, ksize=3)
        grad_mag = cv2.magnitude(grad_x, grad_y)
        _, thresh = cv2.threshold(grad_mag.astype(np.uint8), 60, 255, cv2.THRESH_BINARY)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)
        cnts, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        for cnt in cnts:
            bx, by, bw, bh = cv2.boundingRect(cnt)
            if 14 <= bw <= int(w * 0.06) and 14 <= bh <= int(h * 0.06):
                aspect = bw / float(bh)
                if 0.5 <= aspect <= 2.0:
                    abs_x, abs_y = cx1 + bx, cy1 + by
                    raw_cands.append((abs_x, abs_y, bw, bh))
                    ok, reason = is_valid_watermark_mark(img, abs_x, abs_y, bw, bh, cname)
                    if ok:
                        gated_cands.append((abs_x, abs_y, bw, bh, reason))

    print(f"Asset #{aid:<3} | {asset['filename'][:35]:<35} | Raw: {len(raw_cands):<2} | Gated: {len(gated_cands):<2}")
    for g in gated_cands:
        print(f"   -> Box: ({g[0]}, {g[1]}, {g[2]}, {g[3]}), {g[4]}")
