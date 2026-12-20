"""Test cheap child text-likeness / thin-stroke prefilter on all 595 Pass 14 children + profile Splitter sub-steps."""
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.processors.splitter_processor import SplitterProcessor

r15 = json.load(open(ROOT / "reports/validation/pass14_results_15.json"))
r40 = json.load(open(ROOT / "reports/validation/pass14_results_40_dev.json"))
P14 = {int(x["asset_id"]): x for x in (r15 + r40)}


def cheap_child_text_or_stroke_prefilter(child_cv: np.ndarray, margin_dark_islands: int, dark_islands: int) -> bool:
    """Fast (~1-2ms) CV prefilter checking for aligned thin text-like strokes (>=4 char strokes) or detached margin islands."""
    if margin_dark_islands >= 3 or dark_islands >= 6:
        return True
    if child_cv is None or child_cv.size == 0:
        return False
    h, w = child_cv.shape[:2]
    has_a = len(child_cv.shape) == 3 and child_cv.shape[2] == 4
    alpha = child_cv[:, :, 3] if has_a else np.full((h, w), 255, dtype=np.uint8)
    gray = cv2.cvtColor(child_cv[:, :, :3], cv2.COLOR_BGR2GRAY) if len(child_cv.shape) >= 3 else child_cv

    # Top/bottom 25% margins where banner labels survive cutting: look for >=4 discrete glyph strokes aligned on a line
    bands = [
        (0, max(16, int(h * 0.25))),
        (min(h - 1, int(h * 0.75)), h),
    ]
    kx = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 3))
    for y1, y2 in bands:
        if y2 - y1 < 12:
            continue
        sub_g = gray[y1:y2, :]
        sub_a = alpha[y1:y2, :]
        gx = np.abs(cv2.Sobel(sub_g, cv2.CV_16S, 1, 0, ksize=3))
        edge_bin = ((gx > 85) & (sub_a > 20)).astype(np.uint8) * 255
        grouped = cv2.morphologyEx(edge_bin, cv2.MORPH_CLOSE, kx)
        nb, _, st, _ = cv2.connectedComponentsWithStats(grouped, connectivity=8)
        for k in range(1, nb):
            bx, by, bw, bh, _ = st[k]
            if 12 <= bh <= 65 and bw >= 35 and (bw / float(max(1, bh))) >= 1.8:
                roi_e = edge_bin[by:by+bh, bx:bx+bw]
                n_ch, _, st_ch, _ = cv2.connectedComponentsWithStats(roi_e, connectivity=8)
                char_strokes = sum(
                    1 for c_i in range(1, n_ch)
                    if 6 <= st_ch[c_i, 3] <= bh and 2 <= st_ch[c_i, 2] <= max(28, int(bh * 0.8)) and st_ch[c_i, 4] >= 10
                )
                if char_strokes >= 4:
                    return True
    return False


total_ch = 0
fired_ch = 0
must_catch = {(3, 1), (3, 5), (3, 6), (3, 7), (141, 3), (141, 33), (88, 10)}
caught = set()
t0 = time.perf_counter()

import sqlite3
conn = sqlite3.connect(str(ROOT / "data/assets.db"))
conn.row_factory = sqlite3.Row
meta_map = {}
for r in conn.execute("SELECT id, metadata_json FROM assets WHERE parent_asset_id IS NOT NULL"):
    meta_map[int(r["id"])] = json.loads(r["metadata_json"] or "{}")
conn.close()

for aid in sorted(P14):
    for c in P14[aid]["step_results"].get("splitter", {}).get("metadata", {}).get("child_assets", []):
        im = cv2.imread(c["final_path"], cv2.IMREAD_UNCHANGED)
        md = meta_map.get(c["child_id"], {})
        d_isl = int(md.get("dark_stroke_islands", 0))
        m_isl = int(md.get("margin_dark_islands", 0))
        total_ch += 1
        hit = cheap_child_text_or_stroke_prefilter(im, m_isl, d_isl)
        if hit:
            fired_ch += 1
            if (aid, c["index"]) in must_catch:
                caught.add((aid, c["index"]))

dt = time.perf_counter() - t0
print(f"595 children prefilter time: {dt:.2f}s ({dt*1000/max(1,total_ch):.2f} ms/child)")
print(f"Fired OCR on: {fired_ch}/{total_ch} ({100*fired_ch/max(1,total_ch):.1f}%)")
print(f"Must-catch recall: {len(caught)}/{len(must_catch)} caught={sorted(caught)} missed={sorted(must_catch - caught)}")
