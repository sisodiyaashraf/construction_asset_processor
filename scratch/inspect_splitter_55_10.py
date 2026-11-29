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
    print(f"ASSET {aid}: {asset['filename']}")
    p = asset['original_path']
    img = cv2.imread(p)
    h_p, w_p = img.shape[:2]
    
    comp_type, cands, exp = engine.analyze_image_file(p)
    print(f"Splitter found {len(cands)} candidates (comp: {comp_type}):")
    
    for idx, c in enumerate(cands, 1):
        x, y, w, h = c['x'], c['y'], c['width'], c['height']
        aspect = max(w, h) / float(max(1, min(w, h)))
        
        # Solidity & fill ratio
        roi = img[y:y+h, x:x+w]
        gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        # Background threshold
        _, bin_roi = cv2.threshold(gray_roi, 240, 255, cv2.THRESH_BINARY_INV)
        cnts, _ = cv2.findContours(bin_roi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if cnts:
            main_cnt = max(cnts, key=cv2.contourArea)
            hull = cv2.convexHull(main_cnt)
            cnt_area = cv2.contourArea(main_cnt)
            hull_area = cv2.contourArea(hull)
            solidity = cnt_area / max(1.0, hull_area)
            fill_ratio = cnt_area / max(1.0, w * h)
        else:
            solidity = 0.0
            fill_ratio = 0.0
            
        # Touches parent border check (within 8px of parent image border)
        touches_border = (x <= 10 or y <= 10 or (x + w) >= (w_p - 10) or (y + h) >= (h_p - 10))
        
        print(f"  Item {idx:02d}: pos=({x:4d}, {y:4d}, {w:4d}, {h:4d}) | asp={aspect:4.2f} | sol={solidity:4.2f} | fill={fill_ratio:4.2f} | touches_border={touches_border}")
