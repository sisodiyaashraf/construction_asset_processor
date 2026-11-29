import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.watermark_engine import WatermarkDetectionEngine
from core.database import db

engine = WatermarkDetectionEngine()
ids = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]

for aid in ids:
    a = db.get_asset(aid)
    cands, v, m = engine.detect_watermarks(a['original_path'])
    fn = a['filename'][:30]
    print(f"Asset {aid} ({fn}): {len(cands)} candidates")
    for c in cands:
        print("   ", c['candidate_type'], c['x'], c['y'], c['width'], c['height'])
