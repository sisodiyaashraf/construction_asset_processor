import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine

engine = CollectionSplitterEngine()

for aid in (55, 10):
    asset = db.get_asset(aid)
    p = asset['original_path']
    img = cv2.imread(p)
    comp_type, cands, exp = engine.analyze_image_file(p)
    
    vis = img.copy()
    for idx, c in enumerate(cands, 1):
        x, y, w, h = c['x'], c['y'], c['width'], c['height']
        cv2.rectangle(vis, (x, y), (x+w, y+h), (0, 0, 255), 3)
        cv2.putText(vis, f"#{idx}", (x+10, y+35), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 3)
        
    cv2.imwrite(f"reports/validation/splitter_boxes_{aid}.png", vis)
    print(f"Saved reports/validation/splitter_boxes_{aid}.png")
