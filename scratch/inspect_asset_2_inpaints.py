import sys, os
sys.path.insert(0, ".")
import cv2
import numpy as np
from pathlib import Path
from core.database import db

a2 = db.get_asset(2)
orig_path = a2["original_path"]
inpaint_path = "output/pipeline/text_cleanup/excavator_excavation_site_background_02_text_cleaned_01.png"

img_orig = cv2.imread(orig_path)
img_inp = cv2.imread(inpaint_path)

diff = np.abs(img_orig.astype(int) - img_inp.astype(int))
diff_mask = np.any(diff > 5, axis=2).astype(np.uint8) * 255

num_cc, labels, stats, centroids = cv2.connectedComponentsWithStats(diff_mask)

print(f"Asset #2 Inpaint Analysis:")
print(f"Original: {orig_path}")
print(f"Inpainted: {inpaint_path}")
print(f"Total diff components: {num_cc - 1}")

# Generate machine mask (foreground excavator on white/studio background)
gray = cv2.cvtColor(img_orig, cv2.COLOR_BGR2GRAY)
_, machine_bin = cv2.threshold(gray, 245, 255, cv2.THRESH_BINARY_INV)

rep_dir = Path("reports/validation")
rep_dir.mkdir(parents=True, exist_ok=True)

for i in range(1, num_cc):
    x, y, w, h, area = stats[i]
    max_d = diff[y:y+h, x:x+w].max()
    mean_d = diff[y:y+h, x:x+w][diff_mask[y:y+h, x:x+w] > 0].mean()
    
    # Check if touches machine mask
    # A region touches machine if inside or within 5px of machine_bin pixels
    pad = 5
    y1, y2 = max(0, y - pad), min(img_orig.shape[0], y + h + pad)
    x1, x2 = max(0, x - pad), min(img_orig.shape[1], x + w + pad)
    touches_machine = np.any(machine_bin[y1:y2, x1:x2] > 0)
    
    # Save before / after crop
    crop_orig = img_orig[max(0, y-10):min(img_orig.shape[0], y+h+10), max(0, x-10):min(img_orig.shape[1], x+w+10)]
    crop_inp = img_inp[max(0, y-10):min(img_orig.shape[0], y+h+10), max(0, x-10):min(img_orig.shape[1], x+w+10)]
    
    # Combined side-by-side comparison
    comp = np.hstack([crop_orig, crop_inp])
    crop_file = rep_dir / f"asset_2_inpaint_region_{i}.png"
    cv2.imwrite(str(crop_file), comp)
    
    print(f"\nRegion #{i}:")
    print(f"  Box: x={x}, y={y}, w={w}, h={h}")
    print(f"  Altered pixels: {area}")
    print(f"  Max pixel diff: {max_d}, Mean diff: {mean_d:.1f}")
    print(f"  Touches machine body: {touches_machine}")
    print(f"  Saved comparison crop to: {crop_file}")
