"""Quick diagnostics for:
1) #37 order dependence exact pixel bridge between (2545, 1300) and sparkle box
2) Child confidence (<85%), artifact detection, small_items, and possibly_missed_object across ALL DEV55 split parents
3) ClassificationProcessor per-asset timing profile on DEV55
"""
import json
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.transparency_engine import detect_checkerboard_background, remove_checkerboard_rgba, assess_checkerboard_edge_safety
from core.processors.classification_processor import ClassificationProcessor
from core.collection_splitter_engine import CollectionSplitterEngine
from core.text_engine import TextDetectionEngine

r15 = json.load(open(ROOT / "reports/validation/pass13_results_15.json", encoding="utf-8"))
r40 = json.load(open(ROOT / "reports/validation/pass13_results_40_dev.json", encoding="utf-8"))
P13 = {int(x["asset_id"]): x for x in (r15 + r40)}

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
db_rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM assets WHERE id <= 161 AND parent_asset_id IS NULL").fetchall()}

print("=== 1) #37 CHECKERBOARD BRIDGE DIAGNOSTIC ===")
raw37 = cv2.imread(db_rows[37]["original_path"])
wm37 = cv2.imread(P13[37]["step_results"]["watermark_cleanup"]["output_path"])
_, _, t_raw = detect_checkerboard_background(raw37)
rgba_raw, bg_raw = remove_checkerboard_rgba(raw37, t_raw)
rgba_wm, bg_wm = remove_checkerboard_rgba(wm37, t_raw)
diff_bg = (bg_raw != bg_wm)
ys, xs = np.where(diff_bg)
print(f"bg_raw != bg_wm pixels: {len(xs)}, x=[{xs.min()}..{xs.max()}], y=[{ys.min()}..{ys.max()}]")
# Check what happens if remove_checkerboard_rgba uses two-tone band (|gray - t_low| <= 16 or |gray - t_high| <= 16) vs tight +22!
gray_r = cv2.cvtColor(raw37, cv2.COLOR_BGR2GRAY).astype(np.float32)
sat_r = np.max(raw37, axis=2).astype(np.float32) - np.min(raw37, axis=2).astype(np.float32)
t_lo, t_hi = np.median([t[0] for t in t_raw]), np.median([t[1] for t in t_raw])
print(f"Raw37 bezel pixel grays near 2541..2610, 1295..1315: min={gray_r[1295:1315, 2540:2610].min():.1f} max={gray_r[1295:1315, 2540:2610].max():.1f} | t_lo={t_lo:.1f}, t_hi={t_hi:.1f}")
# Check on ALL 6 CB images what happens if hi_b uses min(t_hi + 14, 240) instead of t_hi + 22
for aid in [3, 20, 23, 37, 86, 141]:
    im_r = cv2.imread(db_rows[aid]["original_path"])
    _, _, ts = detect_checkerboard_background(im_r)
    tl = float(np.median([min(t) for t in ts]))
    th = float(np.median([max(t) for t in ts]))
    gr = cv2.cvtColor(im_r, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sr = np.max(im_r, axis=2).astype(np.float32) - np.min(im_r, axis=2).astype(np.float32)
    h, w = gr.shape
    cand = ((sr < 26.0) & (gr >= tl - 18.0) & (gr <= th + 14.0)).astype(np.uint8)
    _, lbl, _, _ = cv2.connectedComponentsWithStats(cand, connectivity=4)
    bl = set(np.unique(lbl[:6,:])) | set(np.unique(lbl[h-6:,:])) | set(np.unique(lbl[:,:6])) | set(np.unique(lbl[:,w-6:]))
    bl.discard(0)
    bm = np.isin(lbl, list(bl))
    out_r = np.dstack([im_r, (~bm).astype(np.uint8)*255])
    saf = assess_checkerboard_edge_safety(im_r, out_r, ts)
    print(f"  Tighter hi_b (+14) on raw #{aid:3d}: bg_pct={bm.mean()*100:.1f}% leak={saf['enclosed_light_leak_px']}px")

print("\n=== 2) CHILD CONFIDENCE, SMALL_ITEMS, AND DROPPED REGIONS ACROSS ALL DEV55 PARENTS ===")
total_ch_55 = 0
below85_55 = 0
parents_affected_85 = []
for aid in sorted(P13):
    sm = P13[aid]["step_results"].get("splitter", {}).get("metadata", {})
    ca = sm.get("child_assets", [])
    if not ca:
        continue
    total_ch_55 += len(ca)
    b85 = [c for c in ca if c["confidence"] < 85.0]
    below85_55 += len(b85)
    med_a = float(np.median([c["width"] * c["height"] for c in ca]))
    p75_a = float(np.percentile([c["width"] * c["height"] for c in ca], 75))
    max_a = max(c["width"] * c["height"] for c in ca)
    small_sib = [c for c in ca if (c["width"] * c["height"]) / max(1.0, p75_a) < 0.35 or (c["width"] * c["height"]) / (2816 * 1536) < 0.008]
    if b85 or small_sib:
        parents_affected_85.append((aid, len(ca), len(b85), len(small_sib), P13[aid]["verdict"]))
print(f"ALL DEV55 children: {total_ch_55}, <85%: {below85_55} across {len([x for x in parents_affected_85 if x[2]>0])} parents:")
for x in parents_affected_85:
    print(f"  Parent #{x[0]:3d}: total={x[1]:2d}, <85%={x[2]:2d}, small={x[3]:2d}, pass13_verdict={x[4]}")

# Check all regions dropped across ALL DEV55 split parents (using existing bg/text outputs)
sp_eng = CollectionSplitterEngine()
print("\nALL dropped regions across DEV55 split parents:")
for aid in sorted(P13):
    sm = P13[aid]["step_results"].get("splitter", {}).get("metadata", {})
    if not sm or sm.get("discarded_fragments", 0) == 0:
        continue
    sr = P13[aid]["step_results"]
    p_in = sr.get("text_cleanup", {}).get("output_path") or sr.get("background_removal", {}).get("output_path") or db_rows[aid]["original_path"]
    _, regs, _, _ = sp_eng.analyze_composition(p_in)
    cv_in = cv2.imread(p_in, cv2.IMREAD_UNCHANGED)
    ih, iw = cv_in.shape[:2]
    for r in regs:
        bx, by, bw, bh = int(r["x"]), int(r["y"]), int(r["width"]), int(r["height"])
        aspect = max(bw, bh) / float(max(1, min(bw, bh)))
        roi = cv_in[by:by+bh, bx:bx+bw]
        g = cv2.cvtColor(roi[:, :, :3], cv2.COLOR_BGR2GRAY)
        _, b = cv2.threshold(g, 240, 255, cv2.THRESH_BINARY_INV)
        cnts, _ = cv2.findContours(b, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        sol, fill = (0.0, 0.0)
        if cnts:
            mc = max(cnts, key=cv2.contourArea)
            ca_v = cv2.contourArea(mc)
            sol = ca_v / max(1.0, cv2.contourArea(cv2.convexHull(mc)))
            fill = ca_v / max(1.0, bw * bh)
        reason = None
        if aspect > 8.0 or (bw > 450 and bh < 60): reason = "aspect/banner"
        elif bw < 28 or bh < 28: reason = "min_size"
        elif ((bw/max(1,bh)) >= 3.5 or (bw > 450 and bh < 70)) and (by < 0.15*ih or by+bh > 0.85*ih): reason = "v_edge_banner"
        elif sol < 0.60 and fill < 0.25: reason = "rubble"
        elif fill < 0.08 or (fill < 0.12 and bw < 350 and bh < 200): reason = "low_fill"
        if reason:
            ar = (bw * bh) / float(iw * ih)
            print(f"  Parent #{aid:3d}: dropped ({bx},{by},{bw},{bh}) area={bw*bh} ({ar*100:.2f}%) aspect={aspect:.2f} sol={sol:.2f} fill={fill:.2f} reason={reason}")

print("\n=== 3) CLASSIFICATION TIMING PROFILE ON DEV55 ===")
cls_times = []
for aid in sorted(P13):
    t_cls = float(P13[aid]["timings"].get("classification", 0.0))
    cat = P13[aid]["step_results"]["classification"]["metadata"].get("category")
    comp = P13[aid]["step_results"]["classification"]["metadata"].get("composition_type")
    cls_times.append((t_cls, aid, cat, comp))
for tc, aid, cat, comp in sorted(cls_times, reverse=True)[:18]:
    print(f"  #{aid:3d} cls={tc:6.2f}s cat={cat:12s} comp={comp}")
print(f"Sum cls={sum(x[0] for x in cls_times):.2f}s across {len(cls_times)} assets (<=1s count={sum(1 for x in cls_times if x[0]<=1.5)})")
conn.close()
