import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np
from core.database import db

for aid in [65, 54, 53]:
    a = db.get_asset(aid)
    img = cv2.imread(a['original_path'], cv2.IMREAD_UNCHANGED)
    print(f"Asset {aid}:")
    if img is not None and len(img.shape) == 3 and img.shape[2] == 4:
        alpha = img[:, :, 3]
        trans_count = np.count_nonzero(alpha < 240)
        print(f"  True transparent pixels: {trans_count} ({trans_count/alpha.size*100:.1f}%)")
    else:
        print("  No alpha channel")
