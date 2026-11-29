import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np
from core.database import db
from core.processors.background_processor import BackgroundProcessor

proc = BackgroundProcessor()
for aid in [2, 10, 26, 27, 1]:
    asset = db.get_asset(aid)
    path = asset.get('original_path')
    img = cv2.imread(path)
    h, w = img.shape[:2]
    border_t = img[0:15, :]
    border_b = img[h-15:h, :]
    border_l = img[:, 0:15]
    border_r = img[:, w-15:w]
    borders = np.concatenate([border_t.reshape(-1, 3), border_b.reshape(-1, 3), border_l.reshape(-1, 3), border_r.reshape(-1, 3)])
    mean_color = np.mean(borders, axis=0)
    std_color = np.std(borders, axis=0)
    applies = proc.applies_to(asset)
    print(f"Asset {aid} ({asset['filename']}):")
    print(f"   category: {asset.get('main_category')}, comp: {asset.get('composition_type')}, has_trans: {asset.get('has_transparency')}")
    print(f"   border mean BGR: {mean_color.round(1)}, std: {std_color.round(1)}, overall border std: {np.mean(std_color):.1f}")
    print(f"   applies_to: {applies}")
