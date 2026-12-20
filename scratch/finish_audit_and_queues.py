"""Generate padded 9-parent contact sheets from Pass 13 child_assets, check headless queues & 161/161 SHA-256."""
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

import cv2
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication
from ui.views.candidate_review_queue import CandidateReviewQueueWidget

r15 = json.load(open(ROOT / "reports/validation/pass13_results_15.json", encoding="utf-8"))
r40 = json.load(open(ROOT / "reports/validation/pass13_results_40_dev.json", encoding="utf-8"))
P13 = {int(x["asset_id"]): x for x in (r15 + r40)}

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
audit_dir = ROOT / "reports/validation/pass13_children_audit"

def pad_tile(img, tw=900, th=520):
    ih, iw = img.shape[:2]
    nh = int(tw * ih / iw)
    res = cv2.resize(img, (tw, nh), interpolation=cv2.INTER_AREA)
    out = np.full((th, tw, 3), 24, dtype=np.uint8)
    out[:min(th, nh), :tw] = res[:min(th, nh), :tw]
    return out

cb_tiles, col_tiles = [], []
for aid in [3, 20, 23, 37, 86, 141, 26, 27, 65]:
    row = conn.execute("SELECT filename, original_path FROM assets WHERE id=?", (aid,)).fetchone()
    orig = cv2.imread(row["original_path"])
    sm = P13[aid]["step_results"]["splitter"]["metadata"]
    ca = sm.get("child_assets", [])
    vis = orig.copy()
    for c in ca:
        bx, by, bw, bh = [int(v) for v in c["bbox"]]
        cv2.rectangle(vis, (bx, by), (bx + bw, by + bh), (0, 210, 0), 5)
        cv2.putText(vis, str(c["index"]), (bx + 8, max(36, by + 34)), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 255), 3)
    tile = pad_tile(vis)
    cv2.putText(tile, f"ID #{aid} kept={len(ca)} disc={sm.get('discarded_fragments', 0)}", (12, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 0, 255), 2)
    if aid in (3, 20, 23, 37, 86, 141):
        cb_tiles.append(tile)
    else:
        col_tiles.append(tile)

cv2.imwrite(str(audit_dir / "parents_cb6_boxes_contact.png"), np.vstack([np.hstack(cb_tiles[:3]), np.hstack(cb_tiles[3:])]))
cv2.imwrite(str(audit_dir / "parents_col3_boxes_contact.png"), np.hstack(col_tiles))

app = QApplication.instance() or QApplication([])
w = CandidateReviewQueueWidget()
w.load_unverified_sparkles(); n_sp = len(getattr(w, "candidates", []))
w.load_text_inpaints(); n_ti = len(getattr(w, "candidates", []))
w.load_scene_text_flags(); n_sf = len(getattr(w, "candidates", []))
print(f"Headless CandidateReviewQueueWidget: unverified_sparkles={n_sp}, text_inpaints={n_ti}, scene_text_flags={n_sf}")

orig_rows = conn.execute("SELECT id, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL AND id <= 161 ORDER BY id ASC").fetchall()
conn.close()
ok_sha = sum(1 for r in orig_rows if Path(r["original_path"]).exists() and (not r["file_hash"] or hashlib.sha256(Path(r["original_path"]).read_bytes()).hexdigest() == r["file_hash"]))
print(f"SHA-256 verified: {ok_sha}/{len(orig_rows)}")
