import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import db
import cv2
import numpy as np

def split_touching_candidate(crop_bgr, orig_x, orig_y):
    h, w = crop_bgr.shape[:2]
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    
    # Border sampling of the crop to find background color
    top = gray[0:5, :].flatten()
    bot = gray[-5:, :].flatten()
    left = gray[:, 0:5].flatten()
    right = gray[:, -5:].flatten()
    border = np.concatenate([top, bot, left, right])
    bg_val = int(np.median(border))
    
    diff = cv2.absdiff(gray, bg_val)
    _, binary = cv2.threshold(diff, 18, 255, cv2.THRESH_BINARY)
    
    col_proj = np.sum(binary > 0, axis=0) # sum along Y
    kernel = np.ones(15) / 15.0
    smoothed = np.convolve(col_proj, kernel, mode='same')
    
    # Look for valleys in columns between 25% and 75% of width
    min_col = int(w * 0.20)
    max_col = int(w * 0.80)
    valley_thresh = max(30, int(h * 0.08)) # narrow neck threshold
    
    cuts = []
    in_valley = False
    valley_start = 0
    for c in range(min_col, max_col):
        if smoothed[c] < valley_thresh:
            if not in_valley:
                in_valley = True
                valley_start = c
        else:
            if in_valley:
                in_valley = False
                cuts.append((valley_start + c) // 2)
                
    if not cuts:
        return None
        
    sub_regions = []
    last_x = 0
    for cut_x in cuts:
        sub_w = cut_x - last_x
        if sub_w >= 40:
            sub_regions.append({
                "x": orig_x + last_x,
                "y": orig_y,
                "width": sub_w,
                "height": h,
            })
        last_x = cut_x
    if (w - last_x) >= 40:
        sub_regions.append({
            "x": orig_x + last_x,
            "y": orig_y,
            "width": w - last_x,
            "height": h,
        })
    return sub_regions

# Test on Asset #53
r53 = db.get_asset(53)
img53 = cv2.imread(r53["original_path"])
from core.collection_splitter_engine import CollectionSplitterEngine
engine = CollectionSplitterEngine()
comp, cands, exp, meth = engine.analyze_composition(r53)
print(f"Asset #53 before neck split: {len(cands)} candidates")

refined_cands = []
for c in cands:
    bw, bh = c["width"], c["height"]
    if bw > 380: # wide candidate that may contain touching objects
        crop = img53[c["y"]:c["y"]+bh, c["x"]:c["x"]+bw]
        split_res = split_touching_candidate(crop, c["x"], c["y"])
        if split_res and len(split_res) > 1:
            print(f"  Splitting wide candidate at ({c['x']}, {c['y']}, {bw}, {bh}) into {len(split_res)} parts")
            for sub in split_res:
                sub_dict = dict(c)
                sub_dict.update(sub)
                refined_cands.append(sub_dict)
            continue
    refined_cands.append(c)

print(f"Asset #53 after neck split: {len(refined_cands)} candidates")
