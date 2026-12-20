"""Re-run #29 and #89 after raising min_short_inside_ocr from 5 -> 8, update JSONs, audit all 9 parents via child_assets bboxes, and verify queues + SHA256."""
import hashlib
import json
import os
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.pipeline_engine import PipelineEngine, PipelineProfile
from PySide6.QtWidgets import QApplication
from ui.views.candidate_review_queue import CandidateReviewQueueWidget

# 1. Re-run #29 and #89 cleanly
pe = PipelineEngine(PipelineProfile.get_preset("Balanced"))
conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row

p12_map = {
    int(x["asset_id"]): x
    for x in (
        json.load(open(ROOT / "reports/validation/pass12_results_15.json", encoding="utf-8"))
        + json.load(open(ROOT / "reports/validation/pass12_results_40_dev.json", encoding="utf-8"))
    )
}
r15 = json.load(open(ROOT / "reports/validation/pass13_results_15.json", encoding="utf-8"))
r40 = json.load(open(ROOT / "reports/validation/pass13_results_40_dev.json", encoding="utf-8"))

for aid in (29, 89):
    row = dict(conn.execute("SELECT * FROM assets WHERE id = ?", (aid,)).fetchone())
    res = pe.run_asset(row, force=True)
    ch_rows = conn.execute("SELECT pipeline_status FROM assets WHERE parent_asset_id = ?", (aid,)).fetchall()
    res["children_counts"] = dict(Counter(r["pipeline_status"] or "UNKNOWN" for r in ch_rows))
    res["prev_verdict_pass12"] = p12_map[aid]["verdict"]
    cls_m = res["step_results"]["classification"]["metadata"]
    txt_m = res["step_results"]["text_cleanup"]["metadata"]
    print(f"Re-ran #{aid}: cat={cls_m.get('category')} ui={cls_m.get('ui_signals')} txt_inp={txt_m.get('text_regions_count', 0)} verdict={res['verdict']}")
    target_list = r15 if aid == 29 else r40
    for i, item in enumerate(target_list):
        if int(item["asset_id"]) == aid:
            target_list[i] = res
            break

with open(ROOT / "reports/validation/pass13_results_15.json", "w", encoding="utf-8") as f:
    json.dump(r15, f, indent=2, default=str)
with open(ROOT / "reports/validation/pass13_results_40_dev.json", "w", encoding="utf-8") as f:
    json.dump(r40, f, indent=2, default=str)

# Update pass13_summary.json verdicts & diffs cleanly (keeping cold_timing intact)
summary = json.load(open(ROOT / "reports/validation/pass13_summary.json", encoding="utf-8"))
all_res = r15 + r40
verdicts_15 = dict(Counter(r["verdict"] for r in r15))
verdicts_40 = dict(Counter(r["verdict"] for r in r40))
verdicts_55 = dict(Counter(r["verdict"] for r in all_res))
nr_55 = [r for r in all_res if r["verdict"] == "NEEDS_REVIEW"]
nr_reasons = Counter()
for r in nr_55:
    flags = r.get("active_risk_flags") or []
    nr_reasons["|".join(sorted(flags)) if flags else "unspecified"] += 1
diffs = []
for r in all_res:
    aid = int(r["asset_id"])
    ov, nv = p12_map[aid]["verdict"], r["verdict"]
    of, nf = p12_map[aid].get("active_risk_flags", []), r.get("active_risk_flags", [])
    if ov != nv or sorted(of) != sorted(nf):
        diffs.append({"asset_id": aid, "filename": r["filename"], "pass12_verdict": ov, "pass13_verdict": nv, "pass12_flags": of, "pass13_flags": nf})
summary["verdicts_15"] = verdicts_15
summary["verdicts_40"] = verdicts_40
summary["verdicts_55"] = verdicts_55
summary["review_rate_55_pct"] = round(100.0 * len(nr_55) / len(all_res), 2)
summary["review_reasons_55"] = dict(nr_reasons)
summary["diffs_vs_pass12"] = diffs
with open(ROOT / "reports/validation/pass13_summary.json", "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2, default=str)

snap = json.load(open(ROOT / "reports/validation/config_snapshot_pre_eval_v7.json", encoding="utf-8"))
snap["processor_thresholds"]["classification"]["ui_asset_detector"]["min_short_inside_ocr"] = 8
with open(ROOT / "reports/validation/config_snapshot_pre_eval_v7.json", "w", encoding="utf-8") as f:
    json.dump(snap, f, indent=2)

# 2. Audit ALL 9 split parents from actual child_assets bboxes
P13 = {int(x["asset_id"]): x for x in all_res}
audit_dir = ROOT / "reports/validation/pass13_children_audit"
CHECKERBOARD_IDS = [3, 20, 23, 37, 86, 141]
COLLECTION_IDS = [26, 27, 65]

print("\n=== EXACT PASS 13 CHILD CUTOUT QUALITY (FROM SPLITTER child_assets) ===")
parent_tiles_cb = []
parent_tiles_col = []
for aid in CHECKERBOARD_IDS + COLLECTION_IDS:
    row = conn.execute("SELECT filename, original_path FROM assets WHERE id = ?", (aid,)).fetchone()
    orig = cv2.imread(row["original_path"])
    ih, iw = orig.shape[:2]
    sm = P13[aid]["step_results"]["splitter"]["metadata"]
    ca = sm.get("child_assets", [])
    vis = orig.copy()
    bt_list = []
    tiny_list = []
    for c in ca:
        idx = c["index"]
        bx, by, bw, bh = [int(v) for v in c["bbox"]]
        ar = (bw * bh) / float(iw * ih)
        cv2.rectangle(vis, (bx, by), (bx + bw, by + bh), (0, 210, 0), 5)
        cv2.putText(vis, str(idx), (bx + 8, max(36, by + 34)), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 255), 3)
        if bx <= 2 or by <= 2 or (bx + bw) >= (iw - 2) or (by + bh) >= (ih - 2):
            bt_list.append((idx, bx, by, bw, bh))
        if ar < 0.008 or bw < 28 or bh < 28:
            tiny_list.append((idx, bw, bh, round(ar, 4)))
    tile = cv2.resize(vis, (900, int(900 * ih / iw)), interpolation=cv2.INTER_AREA)
    cv2.putText(tile, f"ID #{aid} kept={len(ca)} disc={sm.get('discarded_fragments',0)}", (12, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 0, 255), 2)
    if aid in CHECKERBOARD_IDS:
        parent_tiles_cb.append(tile)
    else:
        parent_tiles_col.append(tile)
    vcounts = dict(Counter(c.get("verdict") for c in ca))
    print(f"  #{aid:3d} ({row['filename']}): kept={len(ca):2d} disc={sm.get('discarded_fragments',0)} verdicts={vcounts} border_touch={bt_list} tiny(<0.8%)={tiny_list} min_area={min((c['width']*c['height'])/(iw*ih) for c in ca):.4f} min_conf={min(c['confidence'] for c in ca):.1f}")

# Save 2 contact sheets for visual inspection of expected vs actual counts
cb_grid = np.vstack([
    np.hstack([parent_tiles_cb[0], parent_tiles_cb[1], parent_tiles_cb[2]]),
    np.hstack([parent_tiles_cb[3], parent_tiles_cb[4], parent_tiles_cb[5]]),
])
col_grid = np.hstack(parent_tiles_col)
cv2.imwrite(str(audit_dir / "parents_cb6_boxes_contact.png"), cb_grid)
cv2.imwrite(str(audit_dir / "parents_col3_boxes_contact.png"), col_grid)

# 3. Verify headless queues + 161/161 SHA-256
app = QApplication.instance() or QApplication([])
w = CandidateReviewQueueWidget()
w.load_unverified_sparkles(); n_sp = len(getattr(w, "candidates", []))
w.load_text_inpaints(); n_ti = len(getattr(w, "candidates", []))
w.load_scene_text_flags(); n_sf = len(getattr(w, "candidates", []))
print(f"\nHeadless queues: unverified_sparkles={n_sp}, text_inpaints={n_ti}, scene_text_flags={n_sf}")

orig_rows = conn.execute("SELECT id, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL AND id <= 161 ORDER BY id ASC").fetchall()
conn.close()
ok_sha = sum(1 for r in orig_rows if Path(r["original_path"]).exists() and (not r["file_hash"] or hashlib.sha256(Path(r["original_path"]).read_bytes()).hexdigest() == r["file_hash"]))
print(f"SHA-256 verified: {ok_sha}/{len(orig_rows)}")
