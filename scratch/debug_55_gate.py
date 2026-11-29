import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2
from core.database import db
from scratch.test_enhanced_ocr_gate import enhanced_character_gate

a55 = db.get_asset(55)
img = cv2.imread(a55['original_path'])
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
smooth = cv2.bilateralFilter(gray, 7, 50, 50)
struct_edges = cv2.Canny(smooth, 50, 150)

passed, n_chars, conf, reason = enhanced_character_gate(gray, 49, 24, 520, 48, struct_edges)
print(f"Asset 55 (49, 24, 520, 48): passed={passed}, chars={n_chars}, conf={conf}, reason={reason}")
