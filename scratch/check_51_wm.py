import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2
from core.database import db

a51 = db.get_asset(51)
img = cv2.imread(a51['original_path'])
crop = img[1345:1345+53, 2339:2339+50]
cv2.imwrite("reports/validation/inspect_51_2339.png", crop)
print("Saved reports/validation/inspect_51_2339.png")
