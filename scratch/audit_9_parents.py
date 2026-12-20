"""Inspect exact Pass 13 child cutout details (counts, bboxes, border_touch, tiny, discarded_fragments) from pass13 JSONs & DB."""
import json
import sqlite3
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.collection_splitter_engine import CollectionSplitterEngine

ALL_9 = [3, 20, 23, 37, 86, 141, 26, 27, 65]
with open(ROOT / "reports" / "validation" / "pass13_results_15.json", "r", encoding="utf-8") as f:
    r15 = json.load(f)
with open(ROOT / "reports" / "validation" / "pass13_results_40_dev.json", "r", encoding="utf-8") as f:
    r40 = json.load(f)
P13 = {int(x["asset_id"]): x for x in (r15 + r40)}

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row

audit_dir = ROOT / "reports" / "validation" / "pass13_children_audit"
sp_eng = CollectionSplitterEngine()

for aid in ALL_9:
    res = P13[aid]
    sr = res["step_results"]
    sp_m = sr.get("splitter", {}).get("metadata", {})
    # Also check input used for splitting (after bg_removal / text_cleanup)
    bg_out = sr.get("background_removal", {}).get("output_path")
    txt_out = sr.get("text_cleanup", {}).get("output_path")
    sp_in = txt_out if (txt_out and Path(txt_out).exists()) else (bg_out if (bg_out and Path(bg_out).exists()) else conn.execute("SELECT original_path FROM assets WHERE id=?", (aid,)).fetchone()["original_path"])
    comp_type, regs, _, method = sp_eng.analyze_composition(sp_in)
    img_in = cv2.imread(sp_in, cv2.IMREAD_UNCHANGED)
    ih, iw = img_in.shape[:2]
    kept = []
    disc = []
    for r in regs:
        rx, ry, rw, rh = int(r["x"]), int(r["y"]), int(r["width"]), int(r["height"])
        ar = (rw * rh) / float(iw * ih)
        if rw < 28 or rh < 28 or ar < 0.008:
            disc.append((rx, ry, rw, rh, round(ar, 4)))
        else:
            kept.append((rx, ry, rw, rh, round(ar, 4)))
    ch_rows = conn.execute("SELECT id, width, height, pipeline_status, pipeline_confidence, current_path FROM assets WHERE parent_asset_id=? ORDER BY id ASC", (aid,)).fetchall()
    bt_list = [(i+1, x, y, w, h, ar) for i, (x, y, w, h, ar) in enumerate(kept) if x <= 2 or y <= 2 or (x + w) >= iw - 2 or (y + h) >= ih - 2]
    tiny_kept = [(i+1, x, y, w, h, ar) for i, (x, y, w, h, ar) in enumerate(kept) if ar < 0.010]

    # Render annotated sheet on original canvas
    orig_p = conn.execute("SELECT original_path FROM assets WHERE id=?", (aid,)).fetchone()["original_path"]
    vis = cv2.imread(orig_p)
    for i, (rx, ry, rw, rh, ar) in enumerate(kept, start=1):
        cv2.rectangle(vis, (rx, ry), (rx + rw, ry + rh), (0, 220, 0), 5)
        cv2.putText(vis, str(i), (rx + 8, ry + 36), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 255), 3)
    for rx, ry, rw, rh, ar in disc:
        cv2.rectangle(vis, (rx, ry), (rx + rw, ry + rh), (0, 140, 255), 4)
    vis_sm = cv2.resize(vis, (iw // 2, ih // 2), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(audit_dir / f"parent_{aid}_boxes.png"), vis_sm)

    print(f"Parent #{aid:3d} ({Path(orig_p).name}): sp_meta_comps={sp_m.get('components_count')} sp_disc={sp_m.get('discarded_fragments')} db_children={len(ch_rows)} kept={len(kept)} border_touch={bt_list} tiny(<1.0%)={tiny_kept} disc_boxes={disc[:5]}")

# Also check why text_inpaints in CandidateReviewQueueWidget changed from 30 -> 29!
for x in (r15 + r40):
    aid = int(x["asset_id"])
    tm = x["step_results"].get("text_cleanup", {}).get("metadata", {})
    if tm.get("text_regions_count", 0) > 0:
        pass
p12 = json.load(open(ROOT / "reports/validation/pass12_results_15.json")) + json.load(open(ROOT / "reports/validation/pass12_results_40_dev.json"))
p12_inp = {int(x["asset_id"]): x["step_results"].get("text_cleanup", {}).get("metadata", {}).get("text_regions_count", 0) for x in p12}
p13_inp = {int(x["asset_id"]): x["step_results"].get("text_cleanup", {}).get("metadata", {}).get("text_regions_count", 0) for x in (r15 + r40)}
print("\nText inpaint count diffs (Pass12 vs Pass13):")
for aid in sorted(p13_inp):
    if p12_inp.get(aid, 0) != p13_inp.get(aid, 0):
        print(f"  #{aid}: pass12={p12_inp.get(aid,0)} -> pass13={p13_inp.get(aid,0)}")
conn.close()
