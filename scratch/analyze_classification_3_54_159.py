import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np
from core.database import db

def analyze_features(path):
    img = cv2.imread(path)
    if img is None:
        return {}
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    
    # 1. Border statistics (10px margin around all 4 sides)
    top = gray[:10, :]
    bottom = gray[h-10:, :]
    left = gray[:, :10]
    right = gray[:, w-10:]
    border_pixels = np.concatenate([top.flatten(), bottom.flatten(), left.flatten(), right.flatten()])
    border_std = float(np.std(border_pixels))
    border_mean = float(np.mean(border_pixels))
    
    # 2. Quadrant edge density
    edges = cv2.Canny(gray, 50, 150)
    mid_y, mid_x = h // 2, w // 2
    q1 = np.count_nonzero(edges[:mid_y, mid_x:]) / float(mid_y * (w - mid_x))
    q2 = np.count_nonzero(edges[:mid_y, :mid_x]) / float(mid_y * mid_x)
    q3 = np.count_nonzero(edges[mid_y:, :mid_x]) / float((h - mid_y) * mid_x)
    q4 = np.count_nonzero(edges[mid_y:, mid_x:]) / float((h - mid_y) * (w - mid_x))
    quadrants = [q1, q2, q3, q4]
    
    # 3. Component analysis (foreground objects)
    bg_is_white = border_mean > 200 and border_std < 30
    if bg_is_white:
        _, thresh = cv2.threshold(gray, 240, 255, cv2.THRESH_BINARY_INV)
    else:
        # Check if studio gray backdrop
        _, thresh = cv2.threshold(gray, int(border_mean - 15), 255, cv2.THRESH_BINARY_INV)
        
    num_cc, _, stats, _ = cv2.connectedComponentsWithStats(thresh)
    sig_components = []
    for k in range(1, num_cc):
        cx, cy, cw, ch, ca = stats[k]
        if ca > (w * h * 0.01): # > 1% of image
            sig_components.append((cx, cy, cw, ch, ca))
            
    aspect = float(w) / float(h)
    
    return {
        "width": w, "height": h, "aspect": round(aspect, 2),
        "border_mean": round(border_mean, 2), "border_std": round(border_std, 2),
        "quadrant_edges": [round(q, 4) for q in quadrants],
        "min_q_edge": round(min(quadrants), 4),
        "max_q_edge": round(max(quadrants), 4),
        "sig_components_count": len(sig_components),
        "bg_is_white": bg_is_white
    }

for aid in (3, 54, 159):
    asset = db.get_asset(aid)
    print("=" * 60)
    print(f"ASSET {aid}: {asset['filename']}")
    feats = analyze_features(asset['original_path'])
    for k, v in feats.items():
        print(f"  {k}: {v}")
