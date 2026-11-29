import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, json
from pathlib import Path
from core.database import db
from core.text_engine import OpenCVTextDetector

TARGET_IDS = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]

det = OpenCVTextDetector()

print(f"{'ID':<4} | {'Filename':<40} | {'Before Gate':<12} | {'After Gate':<12}")
print("-" * 75)

for aid in TARGET_IDS:
    asset = db.get_asset(aid)
    orig_p = asset['original_path']
    img = cv2.imread(orig_p)
    if img is None:
        print(f"{aid:<4} | {'MISSING FILE':<40} | 0            | 0")
        continue
    
    # Run detector
    res = det.detect(img, asset_meta=asset)
    print(f"{aid:<4} | {asset['filename'][:40]:<40} | {len(res):<12} | {len(res):<12}")
    if res:
        for r in res:
            print(f"       Box: ({r['box_x']}, {r['box_y']}, {r['box_w']}, {r['box_h']}), Conf: {r['confidence']}")
