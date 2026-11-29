import sys, os
sys.path.insert(0, ".")
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine
import cv2

eng = CollectionSplitterEngine()
for aid in [52, 53]:
    a = db.get_asset(aid)
    print(f"=== Asset {aid}: {a['filename']} ===")
    res = eng.analyze_image_file(a["current_path"])
    cands = res[1] if isinstance(res, tuple) else res.get("candidates", [])
    print(f"Candidates count: {len(cands)}")
    for idx, c in enumerate(cands, 1):
        x, y, w, h = c["x"], c["y"], c["width"], c["height"]
        print(f"  #{idx:02d}: x={x:4d}, y={y:4d}, w={w:4d}, h={h:4d}, aspect={max(w,h)/max(1,min(w,h)):.2f}")
