import sys, os
sys.path.insert(0, os.path.abspath("."))
from pathlib import Path
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine
import cv2, numpy as np

engine = CollectionSplitterEngine()

for aid in (55, 10):
    asset = db.get_asset(aid)
    print("=" * 60)
    print(f"TESTING FILTER ON ASSET {aid}: {asset['filename']}")
    p = asset['original_path']
    img = cv2.imread(p)
    h_p, w_p = img.shape[:2]
    
    comp_type, cands, exp = engine.analyze_image_file(p)
    
    filtered_cands = []
    for idx, c in enumerate(cands, 1):
        x, y, w, h = c['x'], c['y'], c['width'], c['height']
        aspect = max(w, h) / float(max(1, min(w, h)))
        
        roi = img[y:y+h, x:x+w]
        gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        _, bin_roi = cv2.threshold(gray_roi, 240, 255, cv2.THRESH_BINARY_INV)
        cnts, _ = cv2.findContours(bin_roi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        solidity = 0.0
        fill_ratio = 0.0
        if cnts:
            main_cnt = max(cnts, key=cv2.contourArea)
            hull = cv2.convexHull(main_cnt)
            cnt_area = cv2.contourArea(main_cnt)
            hull_area = cv2.contourArea(hull)
            solidity = cnt_area / max(1.0, hull_area)
            fill_ratio = cnt_area / max(1.0, w * h)
            
        touches_border = (x <= 10 or y <= 10 or (x + w) >= (w_p - 10) or (y + h) >= (h_p - 10))
        
        # FILTERS per user item 6:
        # Exclude banner, ruler and text components.
        # Add filters for solidity, aspect ratio, fill ratio and "touches parent border".
        if aspect > 6.0:
            print(f"  Item {idx:02d} REJECTED: aspect ratio {aspect:.2f} > 6.0 (Banner/Text header)")
            continue
        if fill_ratio < 0.10:
            print(f"  Item {idx:02d} REJECTED: fill ratio {fill_ratio:.2f} < 0.10 (Sparse text/fragment)")
            continue
        if w < 100 or h < 100:
            print(f"  Item {idx:02d} REJECTED: dimensions {w}x{h} too small (Micro sub-fragment)")
            continue
            
        filtered_cands.append((idx, c, aspect, solidity, fill_ratio))
        
    print(f"\nFinal Kept Candidates: {len(filtered_cands)}")
    for k_idx, c, asp, sol, fil in filtered_cands:
        x, y, w, h = c['x'], c['y'], c['width'], c['height']
        print(f"  Kept Item #{k_idx:02d}: ({x}, {y}, {w}, {h}) | asp={asp:.2f} | sol={sol:.2f} | fill={fil:.2f}")
