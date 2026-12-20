"""Pass 14 Step 1 Comprehensive Diagnostics (strictly read-only on DEV55 + corner scans)."""
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import WatermarkDetectionEngine, compute_masked_ncc_map
from core.transparency_engine import (
    detect_checkerboard_background,
    remove_checkerboard_rgba,
    assess_checkerboard_edge_safety,
)
from core.text_engine import TextDetectionEngine
from core.collection_splitter_engine import CollectionSplitterEngine

eng = WatermarkDetectionEngine()
tpl = eng._sparkle_tpl
th0, tw0 = tpl.shape

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
rows_161 = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM assets WHERE id <= 161 AND parent_asset_id IS NULL").fetchall()}

r15 = json.load(open(ROOT / "reports/validation/pass13_results_15.json", encoding="utf-8"))
r40 = json.load(open(ROOT / "reports/validation/pass13_results_40_dev.json", encoding="utf-8"))
P13 = {int(x["asset_id"]): x for x in (r15 + r40)}
DEV55_IDS = set(P13.keys())

def signed_ncc_metrics(pre_bgr, post_bgr, bx, by, bw, bh):
    pre_g = cv2.cvtColor(pre_bgr[by:by+bh, bx:bx+bw, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    post_g = cv2.cvtColor(post_bgr[by:by+bh, bx:bx+bw, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    t = cv2.resize(tpl, (bw, bh), interpolation=cv2.INTER_AREA).astype(np.float32)
    u_pre = float(cv2.matchTemplate(pre_g, t, cv2.TM_CCOEFF_NORMED)[0, 0])
    u_post = float(cv2.matchTemplate(post_g, t, cv2.TM_CCOEFF_NORMED)[0, 0])
    # Raw signed masked NCC over pre-existing nonwhite (<248) pixels inside box (no clamping!)
    valid = (pre_g < 248.0)
    def masked_raw(g):
        if float(np.mean(valid)) < 0.08 or float(np.std(g[valid])) < 1e-4:
            return u_pre if g is pre_g else u_post
        ga = g[valid] - float(np.mean(g[valid]))
        ta = t[valid] - float(np.mean(t[valid]))
        return float(np.sum(ga * ta) / (np.linalg.norm(ga) * np.linalg.norm(ta) + 1e-8))
    m_pre = masked_raw(pre_g)
    m_post = masked_raw(post_g)
    # Inverse star NCC against negated template (-t):
    inv_u_post = float(cv2.matchTemplate(post_g, -t, cv2.TM_CCOEFF_NORMED)[0, 0])
    inv_m_post = -m_post
    return {
        "u_pre": round(u_pre, 4), "u_post": round(u_post, 4),
        "m_pre": round(m_pre, 4), "m_post": round(m_post, 4),
        "inv_u_post": round(inv_u_post, 4), "inv_m_post": round(inv_m_post, 4),
    }

print("=== 1A: SIGNED SCORES ON ALL DEV55 SPARKLE REMOVALS ===")
for aid in sorted(DEV55_IDS):
    wm = P13[aid]["step_results"].get("watermark_cleanup", {})
    cands = wm.get("metadata", {}).get("candidates", [])
    if not cands:
        continue
    out_p = wm.get("output_path")
    pre_p = rows_161[aid]["original_path"]
    if not out_p or not Path(out_p).exists():
        continue
    pre_img = cv2.imread(pre_p)
    post_img = cv2.imread(out_p)
    for c in cands:
        bx, by, bw, bh = int(c["x"]), int(c["y"]), int(c["width"]), int(c["height"])
        sn = signed_ncc_metrics(pre_img, post_img, bx, by, bw, bh)
        tag = "*NEW7*" if aid in (2, 3, 12, 37, 54, 87, 141) else "      "
        print(f"  {tag} #{aid:3d} ({c.get('corner','BR'):12s}): gate_pre={c.get('score_before',0):+.4f} gate_post={c.get('score_after',0):+.4f} | u={sn['u_pre']:+.4f}->{sn['u_post']:+.4f} | m_raw={sn['m_pre']:+.4f}->{sn['m_post']:+.4f} | inv_u={sn['inv_u_post']:+.4f} inv_m={sn['inv_m_post']:+.4f}")

print("\n=== 1B/1C: FALSE-POSITIVE TEST ON 20 CLEAN-CORNER IMAGES ===")
CLEAN_BR_16 = [1, 10, 11, 13, 15, 24, 46, 55, 88, 89, 95, 97, 108, 123, 124, 145]
CLEAN_EXTRA_4 = [(32, "Bottom-Left"), (120, "Top-Right"), (133, "Top-Left"), (136, "Bottom-Left")]
fp_dir = ROOT / "reports/validation/pass14_sparkle_safety"
fp_dir.mkdir(parents=True, exist_ok=True)
fp_records = []

def get_canon_box(w, h, cname):
    mx, my = 166 - tw0, 166 - th0
    if cname == "Bottom-Right": return w - 166, h - 166
    if cname == "Bottom-Left": return mx, h - 166
    if cname == "Top-Right": return w - 166, my
    if cname == "Top-Left": return mx, my
    raise ValueError(cname)

clean20 = [(aid, "Bottom-Right") for aid in CLEAN_BR_16] + CLEAN_EXTRA_4
for aid, cname in clean20:
    img = cv2.imread(rows_161[aid]["original_path"])
    h, w = img.shape[:2]
    bx, by = get_canon_box(w, h, cname)
    cleaned, did_rev, tr = eng.reverse_alpha_with_ring_cleanup(img, bx, by, tw0, th0, run_ring_cleanup=True)
    roi_b = img[by:by+th0, bx:bx+tw0].astype(np.float32)
    roi_a = cleaned[by:by+th0, bx:bx+tw0].astype(np.float32)
    diff = np.abs(roi_a - roi_b)
    max_px = float(np.max(diff))
    mean_px = float(np.mean(diff))
    sn = signed_ncc_metrics(img, cleaned, bx, by, tw0, th0)
    fp_records.append({
        "aid": aid, "corner": cname, "max_px": max_px, "mean_px": mean_px,
        "u_pre": sn["u_pre"], "u_post": sn["u_post"],
        "m_pre": sn["m_pre"], "m_post": sn["m_post"],
        "inv_u_post": sn["inv_u_post"], "inv_m_post": sn["inv_m_post"],
        "pre_patch": img[by:by+th0, bx:bx+tw0], "post_patch": cleaned[by:by+th0, bx:bx+tw0],
    })
    print(f"  Clean #{aid:3d} ({cname:12s}): max_diff={max_px:5.1f} mean_diff={mean_px:5.2f} | u={sn['u_pre']:+.4f}->{sn['u_post']:+.4f} | m={sn['m_pre']:+.4f}->{sn['m_post']:+.4f} | inv_u={sn['inv_u_post']:+.4f} inv_m={sn['inv_m_post']:+.4f}")

# Save 6x crops of 5 worst clean-corner damages (sorted by max(inv_u_post, inv_m_post) + mean_px)
worst5 = sorted(fp_records, key=lambda r: (max(r["inv_u_post"], r["inv_m_post"]), r["mean_px"]), reverse=True)[:5]
rows_vis = []
for r in worst5:
    b6 = cv2.resize(r["pre_patch"], (tw0*6, th0*6), interpolation=cv2.INTER_NEAREST)
    a6 = cv2.resize(r["post_patch"], (tw0*6, th0*6), interpolation=cv2.INTER_NEAREST)
    d6 = cv2.resize(np.clip(np.abs(r["pre_patch"].astype(np.int16) - r["post_patch"].astype(np.int16))*6, 0, 255).astype(np.uint8), (tw0*6, th0*6), interpolation=cv2.INTER_NEAREST)
    strip = np.hstack([b6, a6, d6])
    cv2.putText(strip, f"Clean #{r['aid']} {r['corner']} max={r['max_px']:.0f} mean={r['mean_px']:.2f} inv_u={r['inv_u_post']:+.3f} inv_m={r['inv_m_post']:+.3f}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (0, 255, 255), 2)
    rows_vis.append(strip)
cv2.imwrite(str(fp_dir / "fp_20_worst5_6x.png"), np.vstack(rows_vis))
print("Saved 5 worst clean-corner damage crops -> pass14_sparkle_safety/fp_20_worst5_6x.png")

print("\n=== 1D: ALL 161 ORIGINALS ROUTE AUDIT & NON-DEV UNVERIFIED NEAR-THRESHOLD/NEW-ROUTE HITS ===")
# Save #12 full before/after + zoom
img12 = cv2.imread(rows_161[12]["original_path"])
out12_p = P13[12]["step_results"]["watermark_cleanup"]["output_path"]
img12_clean = cv2.imread(out12_p)
h12, w12 = img12.shape[:2]
f12 = np.hstack([
    cv2.resize(img12, (w12 // 3, h12 // 3), interpolation=cv2.INTER_AREA),
    cv2.resize(img12_clean, (w12 // 3, h12 // 3), interpolation=cv2.INTER_AREA),
])
cv2.putText(f12, "#12 Full Original | Pass13 Sparkle Removed (pre=0.9165 post_m=0.1753)", (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
cv2.imwrite(str(fp_dir / "id_12_full_before_after.png"), f12)

nondev_special = []
for aid in sorted(rows_161):
    img = cv2.imread(rows_161[aid]["original_path"])
    hits, _ = eng.detect_gemini_sparkles(img)
    if not hits:
        continue
    h0 = max(hits, key=lambda x: x["ncc_score"])
    route = h0.get("structure_diag", {}).get("gate_route", "standard")
    sc = float(h0["ncc_score"])
    in_dev = aid in DEV55_IDS
    if route != "standard" or (not in_dev and sc < 0.35):
        print(f"  #{aid:3d} [{'DEV55' if in_dev else 'NON-DEV/UNVERIFIED':18s}] score={sc:.4f} route={route:19s} diag={h0.get('structure_diag')}")
    if not in_dev and (route != "standard" or sc < 0.35 or aid in (8, 96, 105, 140)):
        bx, by, bw, bh = int(h0["x"]), int(h0["y"]), int(h0["width"]), int(h0["height"])
        nondev_special.append((aid, sc, route, img[by:by+bh, bx:bx+bw], bw, bh))

if nondev_special:
    tiles = []
    for aid, sc, route, patch, bw, bh in nondev_special:
        t6 = cv2.resize(patch, (324, 324), interpolation=cv2.INTER_NEAREST)
        cv2.putText(t6, f"#{aid} sc={sc:.3f}", (8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 255), 2)
        cv2.putText(t6, f"{route[:16]} [UNVER]", (8, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 0, 0), 2)
        tiles.append(t6)
    cols = 4
    r_cnt = (len(tiles) + cols - 1) // cols
    while len(tiles) < r_cnt * cols:
        tiles.append(np.full((324, 324, 3), 30, dtype=np.uint8))
    grid = np.vstack([np.hstack(tiles[i*cols:(i+1)*cols]) for i in range(r_cnt)])
    cv2.imwrite(str(fp_dir / "unverified_nondev_special_6x.png"), grid)
    print(f"Saved {len(nondev_special)} non-DEV unverified crops -> pass14_sparkle_safety/unverified_nondev_special_6x.png")

print("\n=== 2A/2B/2C/2D & 2B-ORDER: CHILD STANDARDS, #3 STROKES, #141 TINY24, #23/#37 DROPS, #37 ORDER ===")
# 2a child confidence distribution
all_ch = []
for aid in [3, 20, 23, 37, 86, 141, 26, 27, 65]:
    for c in P13[aid]["step_results"]["splitter"]["metadata"].get("child_assets", []):
        all_ch.append((aid, c))
below85 = [(aid, c) for aid, c in all_ch if c["confidence"] < 85.0]
print(f"Total Pass 13 children across 9 sheets: {len(all_ch)} | Below 85.0%: {len(below85)}")
for aid, c in sorted(below85, key=lambda x: x[1]["confidence"])[:12]:
    print(f"  child P#{aid} #{c['index']} ({c['width']}x{c['height']}): conf={c['confidence']} verdict={c['verdict']} signals={c.get('signals')}")

# 2b #3 children artifacts (#8, #11, #12, #15 from lowest20 were index-1, 5, 7, 6? let's print ALL 11 of #3!)
txt_eng = TextDetectionEngine()
print("\nP#3 all 11 children OCR & thin-stroke metrics:")
p3_crops = []
for c in P13[3]["step_results"]["splitter"]["metadata"]["child_assets"]:
    cp = c["final_path"]
    img_c = cv2.imread(cp, cv2.IMREAD_UNCHANGED)
    boxes, glyphs, _, _ = txt_eng.detect_text(cp)
    # Check detached dark/gray stroke components above main body using alpha mask
    alpha = img_c[:, :, 3] if img_c.shape[2] == 4 else np.full(img_c.shape[:2], 255, dtype=np.uint8)
    fg = (alpha > 20).astype(np.uint8)
    nb, lb, sb, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    main_area = max((int(sb[i, 4]) for i in range(1, nb)), default=1)
    small_islands = [(int(sb[i, 0]), int(sb[i, 1]), int(sb[i, 2]), int(sb[i, 3]), int(sb[i, 4])) for i in range(1, nb) if 15 <= sb[i, 4] < 0.08 * main_area]
    print(f"  P#3 item #{c['index']:2d} (C#{c['child_id']} {c['width']}x{c['height']} conf={c['confidence']}): ocr={[(b.get('recognized_text'), round(b.get('confidence',0),2)) for b in boxes]} glyphs={len(glyphs)} small_islands={len(small_islands)}")

# 2c #141 small items contact sheet (<0.8% area or relative to sibling median)
ch141 = P13[141]["step_results"]["splitter"]["metadata"]["child_assets"]
med_a141 = float(np.median([c["width"] * c["height"] for c in ch141]))
small_141 = [c for c in ch141 if (c["width"] * c["height"]) / (2816 * 1536) < 0.008]
print(f"\n#141 med_area={med_a141:.0f}, <0.8% count={len(small_141)}, ratio_vs_median=[{min(c['width']*c['height']/med_a141 for c in small_141):.2f}..{max(c['width']*c['height']/med_a141 for c in small_141):.2f}]")
s_tiles = []
for c in small_141[:24]:
    ic = cv2.imread(c["final_path"], cv2.IMREAD_UNCHANGED)
    af = ic[:, :, 3:4].astype(np.float32) / 255.0 if ic.shape[2] == 4 else np.ones((*ic.shape[:2], 1), dtype=np.float32)
    rgb = np.clip(ic[:, :, :3].astype(np.float32) * af + 40.0 * (1.0 - af), 0, 255).astype(np.uint8)
    ih, iw = rgb.shape[:2]
    sc_r = min(180 / max(1, iw), 140 / max(1, ih))
    cell = np.full((180, 200, 3), 40, dtype=np.uint8)
    nw, nh = max(1, int(iw * sc_r)), max(1, int(ih * sc_r))
    rr = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA)
    cell[(145 - nh)//2:(145 - nh)//2 + nh, (200 - nw)//2:(200 - nw)//2 + nw] = rr
    cv2.putText(cell, f"#{c['index']} {iw}x{ih} r={iw*ih/med_a141:.2f}", (6, 170), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 255, 255), 1)
    s_tiles.append(cell)
while len(s_tiles) < 24:
    s_tiles.append(np.full((180, 200, 3), 40, dtype=np.uint8))
cv2.imwrite(str(ROOT / "reports/validation/pass13_children_audit/id_141_small24_contact.png"), np.vstack([np.hstack(s_tiles[i*6:(i+1)*6]) for i in range(4)]))

# 2d inspect WHY #23 bottom track & #37 arrows/knobs were dropped
sp_eng = CollectionSplitterEngine()
for aid in (23, 37):
    sr = P13[aid]["step_results"]
    bg_out = sr["background_removal"]["output_path"]
    _, regs, _, meth = sp_eng.analyze_composition(bg_out)
    cv_in = cv2.imread(bg_out, cv2.IMREAD_UNCHANGED)
    ih, iw = cv_in.shape[:2]
    print(f"\n#{aid} analyze_composition({Path(bg_out).name}) -> {len(regs)} regions (method={meth}):")
    for idx_r, r in enumerate(regs, 1):
        bx, by, bw, bh = int(r["x"]), int(r["y"]), int(r["width"]), int(r["height"])
        aspect = max(bw, bh) / float(max(1, min(bw, bh)))
        roi = cv_in[by:by+bh, bx:bx+bw]
        g = cv2.cvtColor(roi[:, :, :3], cv2.COLOR_BGR2GRAY)
        _, b = cv2.threshold(g, 240, 255, cv2.THRESH_BINARY_INV)
        cnts, _ = cv2.findContours(b, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if cnts:
            mc = max(cnts, key=cv2.contourArea)
            ca = cv2.contourArea(mc)
            sol = ca / max(1.0, cv2.contourArea(cv2.convexHull(mc)))
            fill = ca / max(1.0, bw * bh)
        else:
            sol, fill = 0.0, 0.0
        # Also compute TRUE alpha fill (for transparent PNGs!)
        afill = float(np.mean(roi[:, :, 3] > 20)) if roi.shape[2] == 4 else fill
        dropped = []
        if aspect > 8.0 or (bw > 450 and bh < 60): dropped.append("aspect/banner")
        if bw < 28 or bh < 28: dropped.append("min_size")
        if ((bw / max(1, bh)) >= 3.5 or (bw > 450 and bh < 70)) and (by < 0.15 * ih or by + bh > 0.85 * ih): dropped.append("v_edge_banner")
        if sol < 0.60 and fill < 0.25: dropped.append("rubble_sol_fill")
        if fill < 0.08 or (fill < 0.12 and bw < 350 and bh < 200): dropped.append("low_fill")
        if dropped or (by > 1000 and aid == 23):
            print(f"  reg #{idx_r:2d} ({bx},{by},{bw},{bh}) area={bw*bh} ({100*bw*bh/(iw*ih):.2f}%) aspect={aspect:.2f} gray_sol={sol:.2f} gray_fill={fill:.2f} alpha_fill={afill:.2f} dropped_by={dropped}")

# 2b Order independence inspection on #37 (why raw #37 had 266px vs clean #37 had 0px!)
img37_raw = cv2.imread(rows_161[37]["original_path"])
img37_wm = cv2.imread(P13[37]["step_results"]["watermark_cleanup"]["output_path"])
is_cb, _, tones_raw = detect_checkerboard_background(img37_raw)
rgba_raw, _ = remove_checkerboard_rgba(img37_raw, tones_raw)
saf_raw = assess_checkerboard_edge_safety(img37_raw, rgba_raw, tones_raw)
_, _, tones_wm = detect_checkerboard_background(img37_wm)
rgba_wm, _ = remove_checkerboard_rgba(img37_wm, tones_wm)
saf_wm = assess_checkerboard_edge_safety(img37_wm, rgba_wm, tones_wm)
print(f"\n#37 Order check:")
print(f"  Raw #37: tones={tones_raw} safety={saf_raw}")
print(f"  WM  #37: tones={tones_wm} safety={saf_wm}")
diff_wm_cb = np.count_nonzero(np.any(img37_raw != img37_wm, axis=2))
print(f"  Changed pixels raw vs wm: {diff_wm_cb} (bounding box?); bg_mask diff count={int(np.count_nonzero((rgba_raw[:,:,3]>127) != (rgba_wm[:,:,3]>127)))}")
# Check pixel values at (2541..2610, 1295..1315) in rgba_raw vs rgba_wm!
for bx_t, by_t in [(2545, 1300), (2595, 1300)]:
    print(f"  Alpha at ({bx_t},{by_t}): raw_a={rgba_raw[by_t, bx_t, 3]} wm_a={rgba_wm[by_t, bx_t, 3]} raw_bgr={img37_raw[by_t, bx_t].tolist()} wm_bgr={img37_wm[by_t, bx_t].tolist()}")
