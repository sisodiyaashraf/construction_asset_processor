import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import db
from core.text_engine import TextDetectionEngine
from core.watermark_engine import WatermarkDetectionEngine
import cv2

te = TextDetectionEngine()
we = WatermarkDetectionEngine()

diag_ids = [2, 10, 51, 54, 55]

for aid in diag_ids:
    row = db.get_asset(aid)
    orig_path = row["original_path"]
    filename = row["filename"]
    print(f"\n================ ASSET {aid}: {filename} ================")
    print(f"Original path: {orig_path}")
    print(f"Category: {row.get('main_category')}, Comp: {row.get('composition_type')}")
    
    # 1. Text detection
    t_res = te.detect_text(orig_path, row)
    t_cands = t_res[0] if isinstance(t_res, tuple) else t_res
    print(f"Text regions detected: {len(t_cands)}")
    for i, tc in enumerate(t_cands, 1):
        x, y, w, h = tc.get("box_x", tc.get("x", 0)), tc.get("box_y", tc.get("y", 0)), tc.get("box_w", tc.get("width", 0)), tc.get("box_h", tc.get("height", 0))
        score = tc.get("confidence", 0.0)
        print(f"  Text [{i}]: ({x}, {y}, {w}, {h}) | score: {score:.2f} | text: {tc.get('recognized_text')} | cat: {tc.get('category')}")
        
    # 2. Watermark detection
    w_res = we.detect_watermarks(orig_path)
    w_cands, _, _, meta = w_res
    print(f"Watermark candidates detected: {len(w_cands)} (cluster_rejected={meta.get('cluster_rejected')})")
    for i, wc in enumerate(w_cands, 1):
        x, y, w, h = wc.get("x", 0), wc.get("y", 0), wc.get("width", 0), wc.get("height", 0)
        score = wc.get("candidate_score", 0.0)
        print(f"  WM   [{i}]: ({x}, {y}, {w}, {h}) | score: {score:.2f} | type: {wc.get('candidate_type')} | reason: {wc.get('detection_reason')}")
