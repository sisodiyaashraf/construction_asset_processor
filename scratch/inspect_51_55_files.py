import sys, os
sys.path.insert(0, os.path.abspath("."))
import json, cv2, numpy as np
from pathlib import Path
from core.database import db

for aid in (51, 55):
    asset = db.get_asset(aid)
    print("=" * 60)
    print(f"ASSET {aid}: {asset['filename']}")
    orig_path = asset['original_path']
    print(f"Original Path: {orig_path}")
    
    # Check watermark cleanup outputs
    wm_dir = Path("output/pipeline/watermark_cleanup")
    wm_files = list(wm_dir.glob(f"*{Path(orig_path).stem}*"))
    print(f"WM cleanup files: {[f.name for f in wm_files]}")
    
    text_dir = Path("output/pipeline/text_cleanup")
    text_files = list(text_dir.glob(f"*{Path(orig_path).stem}*"))
    print(f"Text cleanup files: {[f.name for f in text_files]}")
    
    # Check reports/validation crops
    val_dir = Path("reports/validation")
    crops = list(val_dir.glob(f"*{Path(orig_path).stem}*"))
    print(f"Validation crops: {[f.name for f in crops]}")
