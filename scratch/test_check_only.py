import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.text_engine import TextDetectionEngine
from core.watermark_engine import WatermarkDetectionEngine

t_eng = TextDetectionEngine()
wm_eng = WatermarkDetectionEngine()

for aid in [26, 27, 29, 65]:
    a = db.get_asset(aid)
    path = a['original_path']
    t_res = t_eng.detect_text(path)
    t_cands = t_res[0] if isinstance(t_res, tuple) else t_res
    wm_res = wm_eng.detect_watermarks(path)
    wm_cands = wm_res[0] if isinstance(wm_res, tuple) else wm_res
    fn = a['filename'][:35]
    print(f"Asset #{aid} ({fn}):")
    print(f"  Text candidates: {len(t_cands)}")
    for t in t_cands:
        print(f"    Text: bbox=({t['box_x']}, {t['box_y']}, {t['box_w']}, {t['box_h']}), conf={t.get('confidence')}")
    print(f"  Watermark candidates: {len(wm_cands)}")
    for w in wm_cands:
        print(f"    WM: bbox=({w['x']}, {w['y']}, {w['width']}, {w['height']}), score={w.get('candidate_score')}")
