import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np
from core.database import db

ids = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]

for aid in ids:
    a = db.get_asset(aid)
    im = cv2.imread(a['original_path'])
    h, w = im.shape[:2]
    gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    
    # Check background: sample corners
    bg_val = int(np.median([gray[0, 0], gray[0, -1], gray[-1, 0], gray[-1, -1]]))
    diff = cv2.absdiff(gray, bg_val)
    _, fg_mask = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
    
    # Connected components of foreground
    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(fg_mask)
    
    # Identify large main components
    isolated_corner_marks = []
    for i in range(1, num_labels):
        bx, by, bw, bh, area = stats[i]
        # Check if inside any corner zone
        is_corner = (
            (bx >= w * 0.85 and by >= h * 0.82) or # BR
            (bx + bw <= w * 0.15 and by >= h * 0.82) or # BL
            (bx >= w * 0.85 and by + bh <= h * 0.18) or # TR
            (bx + bw <= w * 0.15 and by + bh <= h * 0.18)   # TL
        )
        if is_corner:
            # Check compact size (<= 6% of image width and height)
            if bw <= w * 0.06 and bh <= h * 0.06 and area >= 50:
                isolated_corner_marks.append((bx, by, bw, bh, area))
    
    fn = a['filename'][:30]
    print(f"Asset {aid} ({fn}): {len(isolated_corner_marks)} isolated corner components")
    for m in isolated_corner_marks:
        print("  ", m)
