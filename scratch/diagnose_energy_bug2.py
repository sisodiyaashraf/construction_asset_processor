import sys, os
sys.path.insert(0, os.path.abspath("."))
import hashlib, json, cv2, numpy as np
from pathlib import Path
from core.database import db

with open("reports/validation/pipeline_run_results.json") as f:
    res_data = json.load(f)

for aid in (51, 55):
    item = next(it for it in res_data if it['id'] == aid)
    print("=" * 60)
    print(f"ASSET {aid}: {item['filename']}")
    v_step = item['steps'].get('validate', {})
    print("Validate what_changed:", v_step.get('what_changed'))
    
    # Trace the pipeline execution for this asset
    # What was current_path when validate ran?
    # In run_validation_pass.py:
    # working_asset["current_path"] was passed to validate
    # Let's inspect the step results
    cur_p = item['current_path']
    print(f"Final current_path: {cur_p}")
    
    # In validate:
    # file_path = Path(asset.get("processed_path") or asset.get("current_path") or asset.get("original_path") or "")
    # before_path = asset.get("pipeline_before_path") or asset.get("original_path")
    # Let's test what cv2.imread(cur_p) and cv2.imread(before_path) give!
    asset_db = db.get_asset(aid)
    orig_p = asset_db['original_path']
    print(f"Original path: {orig_p}")
    
    img_after = cv2.imread(cur_p, cv2.IMREAD_UNCHANGED)
    img_before = cv2.imread(orig_p, cv2.IMREAD_UNCHANGED)
    print(f"img_after shape: {img_after.shape}, img_before shape: {img_before.shape}")
    
    gray_after = cv2.cvtColor(img_after[:, :, :3], cv2.COLOR_BGR2GRAY) if len(img_after.shape) >= 3 else img_after
    gray_before = cv2.cvtColor(img_before[:, :, :3], cv2.COLOR_BGR2GRAY) if len(img_before.shape) >= 3 else img_before
    
    # Now check what candidates were evaluated:
    # For 51: watermark_cleanup candidate at (2358, 1403)
    # Let's find candidate coordinates:
    if aid == 51:
        # In validate:
        bx, by, bw, bh = 2358, 1403, 30, 30 # let's check
        # Wait, let's find the exact candidate box from watermark_cleanup
        # Let's see what wm_res had:
        # In pipeline_run_results.json, does it have wm_candidates?
    # Let's check candidate box
