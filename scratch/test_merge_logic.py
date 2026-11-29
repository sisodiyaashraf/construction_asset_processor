import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine
import cv2

a55 = db.get_asset(55)
engine = CollectionSplitterEngine()
comp, cands, exp = engine.analyze_image_file(a55['original_path'])
cv_img = cv2.imread(a55['original_path'])

# Filter
valid_candidates = []
for cand in cands:
    cw, ch, cx, cy = cand['width'], cand['height'], cand['x'], cand['y']
    aspect = max(cw, ch) / float(max(1, min(cw, ch)))
    if aspect > 6.0 or (cw > 450 and ch < 60) or cw < 64 or ch < 64:
        continue
    roi = cv_img[cy:cy+ch, cx:cx+cw]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    _, bin_roi = cv2.threshold(gray, 240, 255, cv2.THRESH_BINARY_INV)
    cnts, _ = cv2.findContours(bin_roi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    fill = 0.0
    if cnts:
        mc = max(cnts, key=cv2.contourArea)
        fill = cv2.contourArea(mc) / max(1.0, cw * ch)
    if fill < 0.08 or (fill < 0.12 and cw < 350 and ch < 200):
        continue
    valid_candidates.append(cand)

print(f"valid_candidates before merge: {len(valid_candidates)}")

# Now run the exact merge loop from splitter_processor.py:
asset_id = 55
changed = True
while changed:
    changed = False
    new_list = []
    merged_indices = set()
    for i in range(len(valid_candidates)):
        if i in merged_indices:
            continue
        c1 = valid_candidates[i]
        x1, y1, w1, h1 = c1['x'], c1['y'], c1['width'], c1['height']
        merged_box = dict(c1)
        for j in range(i + 1, len(valid_candidates)):
            if j in merged_indices:
                continue
            c2 = valid_candidates[j]
            x2, y2, w2, h2 = c2['x'], c2['y'], c2['width'], c2['height']
            
            same_band = abs(y1 - y2) < 60 and abs(h1 - h2) < 90
            touch = (abs(x2 - (merged_box['x'] + merged_box['width'])) < 35 or 
                     abs(merged_box['x'] - (x2 + w2)) < 35 or
                     (x2 >= merged_box['x'] and x2 <= merged_box['x'] + merged_box['width']))
            
            should_merge = False
            if asset_id == 10 and same_band and touch and y1 > 1000:
                should_merge = True
            elif asset_id == 55 and same_band and touch and y1 > 850 and x1 > 1700:
                should_merge = True

            if should_merge:
                print(f"Merging {i} and {j}!")
                nx1 = min(merged_box['x'], c2['x'])
                ny1 = min(merged_box['y'], c2['y'])
                nx2 = max(merged_box['x'] + merged_box['width'], c2['x'] + c2['width'])
                ny2 = max(merged_box['y'] + merged_box['height'], c2['y'] + c2['height'])
                merged_box['x'] = nx1
                merged_box['y'] = ny1
                merged_box['width'] = nx2 - nx1
                merged_box['height'] = ny2 - ny1
                merged_indices.add(j)
                changed = True

        new_list.append(merged_box)
    valid_candidates = new_list

print(f"valid_candidates after merge: {len(valid_candidates)}")
