import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine
from core.processors.background_processor import BackgroundProcessor
from core.processors.edge_cleanup_processor import EdgeCleanupProcessor
from core.processors.validation_processor import ValidationProcessor
from core.processors.renaming_processor import RenamingProcessor
import cv2
import numpy as np

bg_proc = BackgroundProcessor()
edge_proc = EdgeCleanupProcessor()
val_proc = ValidationProcessor()
rename_proc = RenamingProcessor()

engine = CollectionSplitterEngine()

for aid in [52, 53, 55, 10]:
    row = db.get_asset(aid)
    if not row:
        continue
    path = row.get("current_path") or row.get("original_path")
    comp_type, candidates, explanation, method = engine.analyze_composition(row)
    img = cv2.imread(path)
    h, w = img.shape[:2]
    print(f"\n--- Asset {aid} ({row['filename']}) ---")
    print(f"Candidates before filtering: {len(candidates)}")
    valid_cands = []
    for i, c in enumerate(candidates):
        bw, bh = c["width"], c["height"]
        aspect = max(bw, bh) / max(1, min(bw, bh))
        # Filter fragments: min width >= 60, min height >= 60, aspect <= 8.0
        if bw < 60 or bh < 60 or aspect > 8.0:
            print(f"  Discard fragment [{i+1}]: {bw}x{bh}, aspect={aspect:.1f}")
            continue
        valid_cands.append(c)
    print(f"Candidates after fragment filtering: {len(valid_cands)}")
    
    # Check background status of first 3 valid cutouts
    for i, c in enumerate(valid_cands[:3]):
        crop = img[c['y']:c['y']+c['height'], c['x']:c['x']+c['width']]
        # Border sample of crop
        border = np.concatenate([crop[0, :, :], crop[-1, :, :], crop[:, 0, :], crop[:, -1, :]])
        b_mean = np.mean(border, axis=0)
        b_std = np.std(border)
        is_white_bg = np.all(b_mean > 200) and b_std < 25
        print(f"  Cutout {i+1}: border_bgr_mean={b_mean.astype(int)}, std={b_std:.1f}, is_white_bg={is_white_bg}")
