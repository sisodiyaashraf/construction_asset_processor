import sys, os
sys.path.insert(0, os.path.abspath("."))
from pathlib import Path
import cv2, numpy as np
from core.database import db

def has_true_transparency(img_path: str) -> bool:
    img = cv2.imread(img_path, cv2.IMREAD_UNCHANGED)
    if img is None:
        return False
    if len(img.shape) == 3 and img.shape[2] == 4:
        alpha = img[:, :, 3]
        return bool(np.count_nonzero(alpha < 240) > (alpha.size * 0.03))
    return False

def is_studio_backdrop(img_path: str) -> bool:
    img = cv2.imread(img_path)
    if img is None:
        return False
    h, w = img.shape[:2]
    borders = np.concatenate([img[0:15, :].reshape(-1, 3), img[h-15:h, :].reshape(-1, 3), img[:, 0:15].reshape(-1, 3), img[:, w-15:w].reshape(-1, 3)])
    std_color = np.std(borders, axis=0)
    mean_std = float(np.mean(std_color))
    return mean_std < 15.0

for aid in [2, 10, 26, 27, 1]:
    a = db.get_asset(aid)
    path = a['original_path']
    print(f"Asset {aid} ({a['filename']}):")
    print(f"  has_true_trans: {has_true_transparency(path)}")
    print(f"  is_studio_backdrop: {is_studio_backdrop(path)}")
