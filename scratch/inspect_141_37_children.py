import json
from pathlib import Path
import cv2
ROOT = Path(__file__).resolve().parent.parent
r = json.load(open(ROOT / "reports/validation/pass13_results_15.json")) + json.load(open(ROOT / "reports/validation/pass13_results_40_dev.json"))
for aid in (3, 20, 23, 37, 86, 141, 26, 27, 65):
    x = [z for z in r if z["asset_id"] == aid][0]
    sm = x["step_results"]["splitter"]["metadata"]
    ca = sm.get("child_assets", [])
    print(f"#{aid:3d}: comps={sm.get('components_count')} disc={sm.get('discarded_fragments')} child_assets={len(ca)} sample={ca[0] if ca else None}")
# Check #141 & #37 child sizes
for aid in (37, 141):
    x = [z for z in r if z["asset_id"] == aid][0]
    ca = x["step_results"]["splitter"]["metadata"].get("child_assets", [])
    print(f"\n#{aid} all {len(ca)} child sizes/paths:")
    for i, c in enumerate(ca, 1):
        img = cv2.imread(c["path"], cv2.IMREAD_UNCHANGED)
        h, w = img.shape[:2] if img is not None else (0, 0)
        print(f"  [{i:2d}] {w}x{h} area={w*h} ({100*w*h/(2816*1536):.2f}%) conf={c.get('confidence')} v={c.get('verdict')} {Path(c['path']).name}")
