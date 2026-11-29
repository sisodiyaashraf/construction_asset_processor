import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np
from core.database import db

a51 = db.get_asset(51)
p_path = a51['processed_path']
orig_path = a51['original_path']

img_p = cv2.imread(p_path)
img_orig = cv2.imread(orig_path)

print(f"img_p shape: {img_p.shape}, img_orig shape: {img_orig.shape}")
bx, by, bw, bh = 2358, 1403, 27, 27
roi_p = img_p[by:by+bh, bx:bx+bw]
roi_orig = img_orig[by:by+bh, bx:bx+bw]

diff = np.abs(roi_p.astype(int) - roi_orig.astype(int))
print(f"Diff between img_p and img_orig in ROI: max={np.max(diff)}, sum={np.sum(diff)}")

g_p = cv2.cvtColor(roi_p, cv2.COLOR_BGR2GRAY)
g_orig = cv2.cvtColor(roi_orig, cv2.COLOR_BGR2GRAY)

e_p = float(np.mean(np.abs(cv2.Sobel(g_p, cv2.CV_32F, 1, 0, ksize=3))))
e_orig = float(np.mean(np.abs(cv2.Sobel(g_orig, cv2.CV_32F, 1, 0, ksize=3))))

print(f"Energy p: {e_p:.4f}, Energy orig: {e_orig:.4f}")
