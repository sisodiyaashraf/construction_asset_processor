import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import db
import cv2

r51 = db.get_asset(51)
img51 = cv2.imread(r51["original_path"])
h, w = img51.shape[:2]
# Crop corner at (2358, 1403, 27, 27)
x, y, cw, ch = 2358, 1403, 27, 27
crop = img51[max(0, y-20):min(h, y+ch+20), max(0, x-20):min(w, x+cw+20)]
cv2.imwrite("reports/validation/asset_51_corner_mark_crop.png", crop)
print(f"Asset 51 corner mark crop saved. Image size: {w}x{h}, crop shape: {crop.shape}")
