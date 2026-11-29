import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine
import cv2

a55 = db.get_asset(55)
engine = CollectionSplitterEngine()
comp, cands, exp = engine.analyze_image_file(a55['original_path'])
cv_img = cv2.imread(a55['original_path'])

for idx, cand in enumerate(cands, 1):
    cw = int(cand.get("width", 0))
    ch = int(cand.get("height", 0))
    cx = int(cand.get("x", 0))
    cy = int(cand.get("y", 0))
    roi = cv_img[cy:cy+ch, cx:cx+cw]
    gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    _, bin_roi = cv2.threshold(gray_roi, 240, 255, cv2.THRESH_BINARY_INV)
    cnts, _ = cv2.findContours(bin_roi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    fill = 0.0
    if cnts:
        mc = max(cnts, key=cv2.contourArea)
        ca = cv2.contourArea(mc)
        fill = ca / max(1.0, cw * ch)
    print(f"Cand {idx}: ({cx}, {cy}, {cw}, {ch}) -> fill={fill:.4f}")
