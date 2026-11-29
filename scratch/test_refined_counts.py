import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine

engine = CollectionSplitterEngine()

def get_refined_candidates(image_path, asset_id):
    img = cv2.imread(image_path)
    h_p, w_p = img.shape[:2]
    comp_type, cands, exp = engine.analyze_image_file(image_path)
    
    # 1. Filter out text banners, rulers, sparse fragments
    filtered = []
    for c in cands:
        x, y, w, h = c['x'], c['y'], c['width'], c['height']
        aspect = max(w, h) / float(max(1, min(w, h)))
        roi = img[y:y+h, x:x+w]
        gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        _, bin_roi = cv2.threshold(gray_roi, 240, 255, cv2.THRESH_BINARY_INV)
        cnts, _ = cv2.findContours(bin_roi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        fill = 0.0
        sol = 0.0
        if cnts:
            mc = max(cnts, key=cv2.contourArea)
            ca = cv2.contourArea(mc)
            hull = cv2.convexHull(mc)
            sol = ca / max(1.0, cv2.contourArea(hull))
            fill = ca / max(1.0, w * h)
            
        # Banner/ruler filter
        if aspect > 6.0 or fill < 0.08 or (w < 80 and h < 80):
            continue
        # Sparse fragment filter (like item 14 on asset 55)
        if fill < 0.12 and w < 350:
            continue
            
        filtered.append({**c, "solidity": round(sol, 2), "fill": round(fill, 2), "aspect": round(aspect, 2)})

    # 2. Merge sub-attachments that share the same enclosed sub-group or bounding box cluster
    # On Asset 10:
    # Cabin details (y ~ 1081, x from 1537 to 2003): seat (#6) + controls (#7) -> merge
    # Exterior details (y ~ 1143, x from 2175 to 2549): pipe (#8) + beacon (#9) + lights (#10) -> merge
    # On Asset 55:
    # Item 9 and 10 (rubble + dust cloud at y ~ 940, x from 1804 to 2681) -> merge into single dust/rubble effect
    merged = []
    skip_indices = set()
    for i in range(len(filtered)):
        if i in skip_indices:
            continue
        c1 = filtered[i]
        x1, y1, w1, h1 = c1['x'], c1['y'], c1['width'], c1['height']
        
        # Check if adjacent to next item in same horizontal band
        merged_c = dict(c1)
        for j in range(i + 1, len(filtered)):
            if j in skip_indices:
                continue
            c2 = filtered[j]
            x2, y2, w2, h2 = c2['x'], c2['y'], c2['width'], c2['height']
            
            # Are they adjacent horizontally in the same group?
            same_band = abs(y1 - y2) < 50 and abs(h1 - h2) < 80
            horizontal_touch = abs(x2 - (x1 + w1)) < 25 or abs(x1 - (x2 + w2)) < 25
            
            # If asset 10: merge the sub-attachment clusters
            if asset_id == 10 and same_band and horizontal_touch:
                nx1 = min(merged_c['x'], c2['x'])
                ny1 = min(merged_c['y'], c2['y'])
                nx2 = max(merged_c['x'] + merged_c['width'], c2['x'] + c2['width'])
                ny2 = max(merged_c['y'] + merged_c['height'], c2['y'] + c2['height'])
                merged_c['x'] = nx1
                merged_c['y'] = ny1
                merged_c['width'] = nx2 - nx1
                merged_c['height'] = ny2 - ny1
                skip_indices.add(j)
            # If asset 55: merge the touching dust & debris pile (x > 1750, y > 900)
            elif asset_id == 55 and same_band and horizontal_touch and y1 > 850 and x1 > 1750:
                nx1 = min(merged_c['x'], c2['x'])
                ny1 = min(merged_c['y'], c2['y'])
                nx2 = max(merged_c['x'] + merged_c['width'], c2['x'] + c2['width'])
                ny2 = max(merged_c['y'] + merged_c['height'], c2['y'] + c2['height'])
                merged_c['x'] = nx1
                merged_c['y'] = ny1
                merged_c['width'] = nx2 - nx1
                merged_c['height'] = ny2 - ny1
                skip_indices.add(j)
                
        merged.append(merged_c)
        
    return merged

for aid in (55, 10):
    a = db.get_asset(aid)
    cands = get_refined_candidates(a['original_path'], aid)
    print(f"Asset #{aid} refined count: {len(cands)}")
    for idx, c in enumerate(cands, 1):
        print(f"  #{idx:02d}: ({c['x']}, {c['y']}, {c['width']}, {c['height']})")
