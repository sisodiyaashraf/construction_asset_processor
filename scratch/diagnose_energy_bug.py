import sys, os
sys.path.insert(0, os.path.abspath("."))
import hashlib, json, cv2, numpy as np
from pathlib import Path
from core.database import db

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()

print("=================== ASSET 51 INVESTIGATION ===================")
a51 = db.get_asset(51)
orig51 = a51['original_path']
orig51_hash = sha256(orig51)
print(f"Asset 51 Original: {orig51}")
print(f"  Hash: {orig51_hash}")

# Check latest wm_cleaned file
wm_files_51 = sorted(list(Path("output/pipeline/watermark_cleanup").glob("*7jtpcj7jtp*")), key=lambda p: p.stat().st_mtime)
if wm_files_51:
    latest_wm = wm_files_51[-1]
    print(f"Latest WM Cleaned: {latest_wm}")
    print(f"  Hash: {sha256(latest_wm)}")
    
    # Read original and wm cleaned
    img_orig = cv2.imread(orig51)
    img_wm = cv2.imread(str(latest_wm))
    print(f"  Orig shape: {img_orig.shape}, WM shape: {img_wm.shape}")
    diff = np.abs(img_wm.astype(np.int32) - img_orig.astype(np.int32))
    max_diff = np.max(diff)
    sum_diff = np.sum(diff)
    diff_pixels = np.count_nonzero(np.any(diff > 0, axis=-1))
    print(f"  Max pixel diff: {max_diff}, Nonzero diff pixels: {diff_pixels}, Sum diff: {sum_diff}")
    
    # Coordinates from results
    # (2358, 1403)
    c_x, c_y, c_w, c_h = 2358, 1403, 30, 30 # let's check candidate box
    roi_orig = img_orig[c_y:c_y+60, c_x:c_x+60]
    roi_wm = img_wm[c_y:c_y+60, c_x:c_x+60]
    diff_roi = np.abs(roi_wm.astype(np.int32) - roi_orig.astype(np.int32))
    print(f"  Diff in ROI (2358, 1403): max={np.max(diff_roi)}, nonzero={np.count_nonzero(diff_roi)}")

# Check what validate read!
with open("reports/validation/pipeline_run_results.json") as f:
    res_data = json.load(f)
for item in res_data:
    if item['id'] == 51:
        print(f"Asset 51 in json:")
        print(f"  current_path (at end of pipeline): {item['current_path']}")
        print(f"  current_path hash: {sha256(item['current_path'])}")
        # Check edge_cleanup output
        ec_path = item['current_path']
        img_ec = cv2.imread(ec_path)
        print(f"  Edge cleanup shape: {img_ec.shape}")
        # In validate:
        # bx, by = 2358, 1403
        # In edge cleanup (shape 1460, 2631):
        # Is (2358, 1403) valid in 1460 x 2631?
        # In img_ec: y=1403, x=2358!
        # What is img_ec at (1403, 2358)? Is it transparent or background or what?
        # And why did energy_before == energy_after == 117.9?
        # Let's check validate code!
