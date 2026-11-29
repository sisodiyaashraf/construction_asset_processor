import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2
from pathlib import Path
from core.database import db

a51 = db.get_asset(51)
im51 = cv2.imread(a51['original_path'])
crop51 = im51[1403-20:1403+27+20, 2358-20:2358+27+20]
Path("reports/validation").mkdir(parents=True, exist_ok=True)
cv2.imwrite("reports/validation/inspect_mark_51.png", crop51)
print("Saved reports/validation/inspect_mark_51.png")

a55 = db.get_asset(55)
im55 = cv2.imread(a55['original_path'])
crop55 = im55[24-10:24+48+10, 49-10:49+520+10]
cv2.imwrite("reports/validation/inspect_mark_55.png", crop55)
print("Saved reports/validation/inspect_mark_55.png")
