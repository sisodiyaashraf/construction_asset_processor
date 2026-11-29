import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2
from core.database import db

gemini_ids = [51, 52, 53, 54, 55]

for aid in gemini_ids:
    asset = db.get_asset(aid)
    img = cv2.imread(asset['original_path'])
    h, w = img.shape[:2]
    # Check extreme bottom right 120x120 corner:
    br_corner = img[h-120:h, w-120:w]
    cv2.imwrite(f"reports/validation/gemini_br_corner_{aid}.png", br_corner)
    print(f"Saved corner for #{aid}")
