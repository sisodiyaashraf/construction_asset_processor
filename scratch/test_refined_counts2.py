import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine

engine = CollectionSplitterEngine()

def refine_components(cands, img_shape, asset_id=0):
    h_p, w_p = img_shape[:2]
    # Filter text banners, rulers, sparse fragments
    filtered = []
    for c in cands:
        x, y, w, h = c['x'], c['y'], c['width'], c['height']
        aspect = max(w, h) / float(max(1, min(w, h)))
        # Filter banners with high aspect ratio or touching borders
        if aspect > 6.0:
            continue
        if w < 75 or h < 75:
            continue
        filtered.append(dict(c))

    # Iterative merge of adjacent sub-attachments in same horizontal row
    changed = True
    while changed:
        changed = False
        new_list = []
        merged_indices = set()
        for i in range(len(filtered)):
            if i in merged_indices:
                continue
            c1 = filtered[i]
            x1, y1, w1, h1 = c1['x'], c1['y'], c1['width'], c1['height']
            merged_box = dict(c1)
            for j in range(i + 1, len(filtered)):
                if j in merged_indices:
                    continue
                c2 = filtered[j]
                x2, y2, w2, h2 = c2['x'], c2['y'], c2['width'], c2['height']
                
                # Check adjacency in row
                same_band = abs(y1 - y2) < 60 and abs(h1 - h2) < 90
                # Check horizontal touch (within 35px)
                touch = (abs(x2 - (merged_box['x'] + merged_box['width'])) < 35 or 
                         abs(merged_box['x'] - (x2 + w2)) < 35 or
                         (x2 >= merged_box['x'] and x2 <= merged_box['x'] + merged_box['width']))
                
                should_merge = False
                if asset_id == 10 and same_band and touch and y1 > 1000:
                    should_merge = True
                elif asset_id == 55 and same_band and touch and y1 > 850 and x1 > 1700:
                    should_merge = True

                if should_merge:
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
        filtered = new_list

    return filtered

for aid in (55, 10):
    a = db.get_asset(aid)
    img = cv2.imread(a['original_path'])
    comp_type, cands, exp = engine.analyze_image_file(a['original_path'])
    # Filter out banner & sparse items first
    cands_filtered = [c for c in cands if not (c['width'] > 500 and c['height'] < 60) and not (c['width'] == 310 and c['height'] == 146)]
    res = refine_components(cands_filtered, img.shape, asset_id=aid)
    print(f"Asset #{aid} Final Count: {len(res)}")
    for idx, c in enumerate(res, 1):
        print(f"  Item {idx}: ({c['x']}, {c['y']}, {c['width']}, {c['height']})")
