import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.text_engine import TextDetectionEngine
from core.database import db

engine = TextDetectionEngine()
ids = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]

for aid in ids:
    asset = db.get_asset(aid)
    path = asset.get('current_path') or asset.get('original_path')
    res = engine.detect_text(path)
    regions = res[0] if isinstance(res, tuple) else res
    fn = asset['filename']
    print(f"Asset {aid} ({fn}): {len(regions)} regions")
    for r in regions:
        print(f"   bbox: ({r['box_x']}, {r['box_y']}, {r['box_w']}, {r['box_h']}), conf: {r.get('confidence')}, cat: {r.get('category')}")
