"""Pass 13 diagnostics for Parts 1b, 1d, 2, 3, and 4 (strictly on DEV55 / temp data, never Seed 11/23)."""
import json
import sqlite3
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import (
    WatermarkDetectionEngine,
    compute_masked_ncc_map,
    _build_parametric_astroid_template,
)
from core.transparency_engine import detect_checkerboard_background, remove_checkerboard_rgba
from core.collection_splitter_engine import CollectionSplitterEngine
from core.text_engine import TextDetectionEngine

CLEAN_BR_IDS = [1, 10, 11, 13, 15, 24, 46, 55, 88, 89, 95, 97, 108, 123, 124, 145]
MISSED_SPARKLE_IDS = [2, 3, 12, 37, 54, 141]
CHECKERBOARD_IDS = [3, 20, 23, 37, 86, 141]
COLLECTION_IDS = [26, 27, 65]

with open(ROOT / "reports" / "validation" / "pass12_results_15.json", "r", encoding="utf-8") as f:
    r15 = json.load(f)
with open(ROOT / "reports" / "validation" / "pass12_results_40_dev.json", "r", encoding="utf-8") as f:
    r40 = json.load(f)

DEV55 = {int(x["asset_id"]): x for x in (r15 + r40)}
DEV55_IDS = list(DEV55.keys())

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM assets").fetchall()}
conn.close()

eng = WatermarkDetectionEngine()
th0, tw0 = eng._sparkle_tpl.shape  # 108, 108
print(f"Template shape: {tw0}x{th0}")

def summarize(vals, label):
    a = np.asarray(vals, dtype=np.float64)
    print(f"  {label} (N={len(a)}): min={a.min():.4f}, med={np.median(a):.4f}, P95={np.percentile(a, 95):.4f}, P99={np.percentile(a, 99):.4f}, max={a.max():.4f}")

def patch_metrics(patch_bgr, canonical_br=True):
    gray = cv2.cvtColor(patch_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    ph, pw = gray.shape
    tpl_r = cv2.resize(eng._sparkle_tpl, (pw, ph), interpolation=cv2.INTER_AREA)
    yy, xx = np.mgrid[0:ph, 0:pw]
    star_core = tpl_r > 0.55
    star_full = tpl_r > 0.25
    notches = (~star_full) & (tpl_r < 0.05) & (np.abs(xx - pw / 2.0) < pw * 0.39) & (np.abs(yy - ph / 2.0) < ph * 0.39)
    patch_std = float(np.std(gray))
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    edge_energy = float(np.mean(np.hypot(gx, gy)[star_full]))
    core_vals = gray[star_core]
    notch_vals = gray[notches]
    dL_all = float(np.mean(core_vals) - np.mean(notch_vals))
    nw_c = core_vals < 248.0
    nw_n = notch_vals < 248.0
    dL_nw = float(np.mean(core_vals[nw_c]) - np.mean(notch_vals[nw_n])) if (np.any(nw_c) and np.any(nw_n)) else dL_all
    dark_core = float(np.mean(core_vals < 65.0))
    nw_core = float(np.mean(nw_c))
    u_ncc = float(cv2.matchTemplate(gray, tpl_r, cv2.TM_CCOEFF_NORMED)[0, 0])
    m14 = float(compute_masked_ncc_map(gray, tpl_r, min_nonwhite_frac=0.14)[0, 0])
    m08 = float(compute_masked_ncc_map(gray, tpl_r, min_nonwhite_frac=0.08)[0, 0])
    m03 = float(compute_masked_ncc_map(gray, tpl_r, min_nonwhite_frac=0.03)[0, 0])
    # 252.5 white-clip simulation: mask out >= 252.5
    nw252 = gray < 252.5
    if float(np.mean(nw252)) >= 0.08 and float(np.std(gray[nw252])) > 1e-4 and float(np.std(tpl_r[nw252])) > 1e-4:
        g0 = gray[nw252] - np.mean(gray[nw252])
        t0 = tpl_r[nw252] - np.mean(tpl_r[nw252])
        m252 = float(np.sum(g0 * t0) / (np.linalg.norm(g0) * np.linalg.norm(t0) + 1e-8))
    else:
        m252 = 0.0
    ok_cur, sc_cur, diag_cur = eng.evaluate_patch_gates(patch_bgr, "Bottom-Right", canonical_br=canonical_br)
    return {
        "std": patch_std, "edge": edge_energy, "dL_all": dL_all, "dL_nw": dL_nw,
        "dark_core": dark_core, "nw_core": nw_core, "u_ncc": u_ncc,
        "m14": m14, "m08": m08, "m03": m03, "m252": m252,
        "ok_cur": ok_cur, "sc_cur": sc_cur, "reason_cur": diag_cur.get("reason", "pass")
    }

print("\n=== 1B: 16 CLEAN BR CONTROLS (canonical BR box + +-6px search) ===")
clean_gated_cur = []
clean_raw_m14 = []
clean_raw_m08 = []
clean_raw_m252 = []
clean_u = []
clean_details = []
for aid in CLEAN_BR_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    # Check both exact and best in +-6px search
    rx1, ry1 = max(0, cx - 6), max(0, cy - 6)
    rx2, ry2 = min(w, cx + tw0 + 6), min(h, cy + th0 + 6)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    cmap = compute_masked_ncc_map(gray[ry1:ry2, rx1:rx2], eng._sparkle_tpl, min_nonwhite_frac=0.08)
    _, _, _, ml = cv2.minMaxLoc(cmap)
    bx, by = rx1 + int(ml[0]), ry1 + int(ml[1])
    me = patch_metrics(img[cy:cy+th0, cx:cx+tw0], canonical_br=True)
    mb = patch_metrics(img[by:by+th0, bx:bx+tw0], canonical_br=True)
    best = mb if mb["m08"] > me["m08"] else me
    clean_gated_cur.append(best["sc_cur"] if best["ok_cur"] else 0.0)
    clean_raw_m14.append(best["m14"])
    clean_raw_m08.append(best["m08"])
    clean_raw_m252.append(best["m252"])
    clean_u.append(best["u_ncc"])
    clean_details.append((aid, best))

summarize(clean_gated_cur, "Clean BR gated_cur")
summarize(clean_raw_m14, "Clean BR raw m14")
summarize(clean_raw_m08, "Clean BR raw m08")
summarize(clean_raw_m252, "Clean BR raw m252")
summarize(clean_u, "Clean BR raw u_ncc")
for aid, d in sorted(clean_details, key=lambda kv: max(kv[1]["m08"], kv[1]["u_ncc"]), reverse=True)[:5]:
    print(f"  top clean #{aid}: ok={d['ok_cur']} reason={d['reason_cur']} u={d['u_ncc']:.4f} m14={d['m14']:.4f} m08={d['m08']:.4f} m252={d['m252']:.4f} std={d['std']:.2f} edge={d['edge']:.2f} nw_core={d['nw_core']:.3f} dL_all={d['dL_all']:.1f} dL_nw={d['dL_nw']:.1f}")

print("\n=== 1B: 165 NON-BR CANONICAL CORNERS (DEV55) ===")
nonbr_gated_cur = []
nonbr_raw_m14 = []
nonbr_raw_m08 = []
nonbr_u = []
nonbr_hits = []
for aid in DEV55_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    # Canonical offset from corner: 166 from right/bottom edge for BR -> mirrored canonical coords
    mx, my = 166 - tw0, 166 - th0  # 58px margin from outer edge to box near edge
    coords = {
        "Top-Left": (mx, my),
        "Top-Right": (w - 166, my),
        "Bottom-Left": (mx, h - 166),
    }
    for cname, (px, py) in coords.items():
        patch = img[py:py+th0, px:px+tw0]
        d = patch_metrics(patch, canonical_br=True)
        # Check current BR gate (as canonical probe) AND actual non-BR gate
        gscore = d["sc_cur"] if d["ok_cur"] else 0.0
        nonbr_gated_cur.append(gscore)
        nonbr_raw_m14.append(d["m14"])
        nonbr_raw_m08.append(d["m08"])
        nonbr_u.append(d["u_ncc"])
        if gscore > 0.20 or d["m08"] > 0.25 or d["u_ncc"] > 0.25:
            nonbr_hits.append((gscore, d["m08"], d["u_ncc"], aid, cname, d))

summarize(nonbr_gated_cur, "Non-BR canonical (BR-gated_cur)")
summarize(nonbr_raw_m14, "Non-BR canonical raw m14")
summarize(nonbr_raw_m08, "Non-BR canonical raw m08")
summarize(nonbr_u, "Non-BR canonical raw u_ncc")
for gs, m08, un, aid, cname, d in sorted(nonbr_hits, reverse=True)[:10]:
    print(f"  non-BR #{aid} {cname}: gated={gs:.4f} u={un:.4f} m14={d['m14']:.4f} m08={m08:.4f} std={d['std']:.2f} edge={d['edge']:.2f} nw_core={d['nw_core']:.3f} dL_all={d['dL_all']:.1f} dL_nw={d['dL_nw']:.1f} reason={d['reason_cur']}")

print("\n=== 1A/1B: 6 MISSED FAINT SPARKLES ===")
for aid in MISSED_SPARKLE_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    rx1, ry1 = max(0, cx - 6), max(0, cy - 6)
    rx2, ry2 = min(w, cx + tw0 + 6), min(h, cy + th0 + 6)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    cmap = compute_masked_ncc_map(gray[ry1:ry2, rx1:rx2], eng._sparkle_tpl, min_nonwhite_frac=0.03)
    _, _, _, ml = cv2.minMaxLoc(cmap)
    bx, by = rx1 + int(ml[0]), ry1 + int(ml[1])
    de = patch_metrics(img[cy:cy+th0, cx:cx+tw0], canonical_br=True)
    db_ = patch_metrics(img[by:by+th0, bx:bx+tw0], canonical_br=True)
    print(f"  #{aid} exact@{cx},{cy}: ok={de['ok_cur']} reason={de['reason_cur']} u={de['u_ncc']:.4f} m14={de['m14']:.4f} m08={de['m08']:.4f} m03={de['m03']:.4f} m252={de['m252']:.4f} std={de['std']:.2f} edge={de['edge']:.2f} nw_core={de['nw_core']:.3f} dL_all={de['dL_all']:.1f} dL_nw={de['dL_nw']:.1f}")
    if (bx, by) != (cx, cy):
        print(f"       best@{bx},{by}: ok={db_['ok_cur']} reason={db_['reason_cur']} u={db_['u_ncc']:.4f} m14={db_['m14']:.4f} m08={db_['m08']:.4f} m03={db_['m03']:.4f} m252={db_['m252']:.4f} edge={db_['edge']:.2f} nw_core={db_['nw_core']:.3f}")

print("\n=== 1D PRE-DIAG: STAMPED SPARKLE SCORES AT 10%, 20%, 30%, 40% ON 10 CLEAN BR CONTROLS ===")
# How is a sparkle stamped? Alpha blend white star alpha*opacity over corner (or canonical alpha map scaled to target peak opacity)
alpha_tpl = eng._sparkle_alpha if eng._sparkle_alpha is not None else _build_parametric_astroid_template(108)
peak = float(np.max(alpha_tpl))
alpha_norm = np.clip(alpha_tpl / peak, 0.0, 1.0) if peak > 0 else alpha_tpl
print(f"Canonical alpha map: shape={alpha_tpl.shape}, max={peak:.4f}, mean={np.mean(alpha_tpl):.4f}")

STAMP10 = CLEAN_BR_IDS[:10]
for op in [0.10, 0.20, 0.30, 0.40]:
    vals = []
    fails = []
    for aid in STAMP10:
        img = cv2.imread(rows[aid]["original_path"]).copy()
        h, w = img.shape[:2]
        cx, cy = w - 166, h - 166
        a = (alpha_norm * op)[..., None]
        roi = img[cy:cy+th0, cx:cx+tw0].astype(np.float32)
        stamped = np.clip(roi * (1.0 - a) + 255.0 * a, 0, 255).astype(np.uint8)
        d = patch_metrics(stamped, canonical_br=True)
        vals.append((d["u_ncc"], d["m08"], d["m252"], d["std"], d["edge"], d["dL_all"], d["ok_cur"], d["reason_cur"], aid))
    u_min = min(v[0] for v in vals)
    m08_min = min(v[1] for v in vals)
    edge_min = min(v[4] for v in vals)
    std_min = min(v[3] for v in vals)
    dL_min = min(v[5] for v in vals)
    ok_cnt = sum(1 for v in vals if v[6])
    print(f"  opacity={int(op*100)}%: ok_cur={ok_cnt}/10 u_min={u_min:.4f} m08_min={m08_min:.4f} std_min={std_min:.2f} edge_min={edge_min:.2f} dL_min={dL_min:.1f}")
    for v in vals:
        if not v[6] or v[1] < 0.30:
            print(f"    low/fail #{v[8]}: ok={v[6]} reason={v[7]} u={v[0]:.4f} m08={v[1]:.4f} m252={v[2]:.4f} std={v[3]:.2f} edge={v[4]:.2f} dL={v[5]:.1f}")

print("\n=== TEST PROPOSED CANONICAL GATE ON CONTROLS & MISSED 6 ===")
def test_proposed_gate(patch_bgr, min_edge=3.0, min_nw_canon=0.08):
    gray = cv2.cvtColor(patch_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    ph, pw = gray.shape
    tpl_r = cv2.resize(eng._sparkle_tpl, (pw, ph), interpolation=cv2.INTER_AREA)
    yy, xx = np.mgrid[0:ph, 0:pw]
    star_core = tpl_r > 0.55
    star_full = tpl_r > 0.25
    notches = (~star_full) & (tpl_r < 0.05) & (np.abs(xx - pw / 2.0) < pw * 0.39) & (np.abs(yy - ph / 2.0) < ph * 0.39)
    patch_std = float(np.std(gray))
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    edge_energy = float(np.mean(np.hypot(gx, gy)[star_full]))
    core_vals = gray[star_core]
    notch_vals = gray[notches]
    dL_all = float(np.mean(core_vals) - np.mean(notch_vals))
    nw_c = core_vals < 248.0
    nw_n = notch_vals < 248.0
    dL_nw = float(np.mean(core_vals[nw_c]) - np.mean(notch_vals[nw_n])) if (np.any(nw_c) and np.any(nw_n)) else dL_all
    dark_core = float(np.mean(core_vals < 65.0))
    nw_core_frac = float(np.mean(nw_c))
    u_ncc = float(cv2.matchTemplate(gray, tpl_r, cv2.TM_CCOEFF_NORMED)[0, 0])
    if patch_std < 4.0:
        return False, 0.0, "low_std"
    if edge_energy < 4.0 and not (patch_std >= 12.0 and dL_all >= 12.0 and edge_energy >= min_edge):
        return False, 0.0, "flat_corner"
    if dL_all < 6.0 and dL_nw < 25.0:
        return False, 0.0, "no_pos_contrast"
    if dark_core > 0.12:
        return False, 0.0, "dark_ink"
    allow_clip = (u_ncc >= 0.02 and nw_core_frac >= 0.15 and dL_nw >= 45.0 and dark_core <= 0.05) or (nw_core_frac >= 0.40 and dL_nw >= 45.0 and dark_core <= 0.05 and u_ncc >= -0.10)
    if u_ncc < 0.05 and not allow_clip:
        return False, 0.0, "neg_u_ncc"
    m_ncc = float(compute_masked_ncc_map(gray, tpl_r, min_nonwhite_frac=min_nw_canon)[0, 0])
    if nw_core_frac < 0.14 and u_ncc < 0.22:
        return False, 0.0, "tiny_sliver"
    score = max(m_ncc, u_ncc) if (nw_core_frac < 0.25 and u_ncc >= 0.22 and dL_all >= 12.0) else m_ncc
    return True, round(score, 4), "pass"

clean_prop = []
for aid in CLEAN_BR_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    rx1, ry1 = max(0, cx - 6), max(0, cy - 6)
    rx2, ry2 = min(w, cx + tw0 + 6), min(h, cy + th0 + 6)
    best_s = 0.0
    for yy in range(ry1, ry2 - th0 + 1, 2):
        for xx in range(rx1, rx2 - tw0 + 1, 2):
            ok, sc, _ = test_proposed_gate(img[yy:yy+th0, xx:xx+tw0])
            if ok and sc > best_s:
                best_s = sc
    ok, sc, _ = test_proposed_gate(img[cy:cy+th0, cx:cx+tw0])
    if ok and sc > best_s:
        best_s = sc
    clean_prop.append(best_s)
summarize(clean_prop, "Proposed gate on 16 Clean BR")

nonbr_prop = []
for aid in DEV55_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    mx, my = 166 - tw0, 166 - th0
    for (px, py) in [(mx, my), (w - 166, my), (mx, h - 166)]:
        ok, sc, _ = test_proposed_gate(img[py:py+th0, px:px+tw0])
        nonbr_prop.append(sc if ok else 0.0)
summarize(nonbr_prop, "Proposed gate on 165 Non-BR")

for aid in MISSED_SPARKLE_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    rx1, ry1 = max(0, cx - 6), max(0, cy - 6)
    rx2, ry2 = min(w, cx + tw0 + 6), min(h, cy + th0 + 6)
    best = (False, 0.0, "none", cx, cy)
    ok, sc, r = test_proposed_gate(img[cy:cy+th0, cx:cx+tw0])
    if ok:
        best = (ok, sc, r, cx, cy)
    else:
        for yy in range(ry1, ry2 - th0 + 1, 2):
            for xx in range(rx1, rx2 - tw0 + 1, 2):
                ok2, sc2, r2 = test_proposed_gate(img[yy:yy+th0, xx:xx+tw0])
                if ok2 and sc2 > best[1]:
                    best = (ok2, sc2, r2, xx, yy)
    print(f"  Proposed #{aid}: ok={best[0]} score={best[1]:.4f} reason={best[2]} at {best[3]},{best[4]}")

print("\n=== CHECK CLEAN NON-WHITE CORNERS AVAILABLE IN DEV55 FOR 1D TEST ===")
nonwhite_clean = []
for aid in DEV55_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if aid in CLEAN_BR_IDS:
        roi = gray[h-166:h-166+th0, w-166:w-166+tw0]
        nonwhite_clean.append((float(roi.mean()), aid, "BR"))
    else:
        roi = gray[166-th0:166, 166-tw0:166]
        nonwhite_clean.append((float(roi.mean()), aid, "TL"))
for m, aid, c in sorted([x for x in nonwhite_clean if x[0] < 245])[:15]:
    print(f"  clean nonwhite corner candidate: #{aid} {c} mean={m:.1f}")

print("\n=== PART 2: CHECKERBOARD EDGE SAFETY DIAGNOSIS ===")
edge_dir = ROOT / "reports" / "validation" / "pass13_checkerboard_edges"
edge_dir.mkdir(parents=True, exist_ok=True)
for aid in CHECKERBOARD_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    is_cb, hits, tones = detect_checkerboard_background(img)
    rgba, bg_mask = remove_checkerboard_rgba(img, tones=tones)
    alpha = rgba[:, :, 3]
    fg = alpha > 127
    bg = ~fg
    fg_fill = fg.astype(np.uint8)
    inv = (1 - fg_fill)
    n_lbl, lbl, stats, _ = cv2.connectedComponentsWithStats(inv, connectivity=8)
    h, w = alpha.shape
    holes = 0
    hole_px = 0
    for i in range(1, n_lbl):
        x, y, bw, bh, area = stats[i]
        if x > 0 and y > 0 and (x + bw) < w and (y + bh) < h and area >= 16:
            holes += 1
            hole_px += int(area)
    t0, t1 = min(tones[0]), max(tones[0])
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    sat = hsv[:, :, 1]
    k3 = np.ones((7, 7), np.uint8)
    fg_dil = cv2.dilate(fg_fill, k3, iterations=1) > 0
    border_removed = bg & fg_dil
    tone_dist = np.minimum(np.abs(gray - t0), np.abs(gray - t1))
    bright_leak_12 = border_removed & (gray > max(t1 + 12, 235)) & (sat < 35)
    leak_diff_12 = border_removed & (tone_dist > 15.0) & (gray > 200) & (sat < 35)
    leak_diff_all = border_removed & (tone_dist > 15.0)
    fg_edge = (fg_fill > 0) & (cv2.erode(fg_fill, np.ones((9, 9), np.uint8)) == 0) & (gray > 180)
    if np.any(fg_edge):
        integral = cv2.integral(fg_edge.astype(np.uint8))
        best_cnt, best_xy = -1, (0, 0)
        ws = 120
        for yy in range(0, h - ws, 20):
            for xx in range(0, w - ws, 20):
                cnt = int(integral[yy+ws, xx+ws] - integral[yy, xx+ws] - integral[yy+ws, xx] + integral[yy, xx])
                if cnt > best_cnt:
                    best_cnt = cnt
                    best_xy = (xx, yy)
        cx, cy = best_xy
    else:
        ys_a, xs_a = np.where(fg)
        ws = 120
        cx = max(0, min(w - ws, int(np.min(xs_a)) - 10))
        cy = max(0, min(h - ws, int(np.min(ys_a)) - 10))
    before_crop = img[cy:cy+ws, cx:cx+ws]
    after_rgba = rgba[cy:cy+ws, cx:cx+ws].copy()
    a_f = after_rgba[:, :, 3:4].astype(np.float32) / 255.0
    bg_vis = np.zeros_like(before_crop, dtype=np.float32)
    bg_vis[:, :] = (30, 30, 35)
    comp_after = np.clip(after_rgba[:, :, :3].astype(np.float32) * a_f + bg_vis * (1.0 - a_f), 0, 255).astype(np.uint8)
    b3 = cv2.resize(before_crop, (ws*3, ws*3), interpolation=cv2.INTER_NEAREST)
    a3 = cv2.resize(comp_after, (ws*3, ws*3), interpolation=cv2.INTER_NEAREST)
    mask_ov = before_crop.copy()
    edge_b = cv2.morphologyEx(fg_fill[cy:cy+ws, cx:cx+ws], cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
    mask_ov[edge_b] = (0, 255, 0)
    m3 = cv2.resize(mask_ov, (ws*3, ws*3), interpolation=cv2.INTER_NEAREST)
    panel = np.hstack([b3, a3, m3])
    cv2.putText(panel, f"ID #{aid} before | after | green=fg edge (tones={t0:.0f},{t1:.0f})", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
    cv2.imwrite(str(edge_dir / f"id_{aid}_edge_3x.png"), panel)
    print(f"  #{aid}: tones=({t0:.1f},{t1:.1f}) holes>=16px={holes} ({hole_px}px) border_removed={int(border_removed.sum())} bright>max(t1+12,235)_leak={int(bright_leak_12.sum())} tone_dist>15_light={int(leak_diff_12.sum())} tone_dist>15_any={int(leak_diff_all.sum())} bg_frac={bg_mask.mean():.3f}")

print("\n=== PART 3 & 4: SPLITTER & UI SIGNALS ON CHECKERBOARD+COLLECTION & SAMPLE ===")
txt_eng = TextDetectionEngine()
splitter = CollectionSplitterEngine()

for aid in CHECKERBOARD_IDS + COLLECTION_IDS + [1, 2, 4, 7, 10, 29, 30, 52, 53]:
    p = rows[aid]["original_path"]
    img = cv2.imread(p)
    is_cb, hits, tones = detect_checkerboard_background(img)
    if is_cb:
        work_img, bg_mask = remove_checkerboard_rgba(img, tones=tones)
        fg_bin = (work_img[:, :, 3] > 127).astype(np.uint8)
    else:
        work_img = img
        gray_w = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        fg_bin = (gray_w < 245).astype(np.uint8)
    h, w = img.shape[:2]
    res_ocr = txt_eng.detect_text(p)
    boxes = res_ocr[0] if isinstance(res_ocr, tuple) else []
    glyph_only = res_ocr[1] if isinstance(res_ocr, tuple) else []
    inside_ocr = 0
    outside_ocr = 0
    short_inside = 0
    for b in boxes:
        bx, by, bw, bh = int(b.get("x", 0)), int(b.get("y", 0)), int(b.get("width", 0)), int(b.get("height", 0))
        if bw <= 0 or bh <= 0:
            continue
        # Check dilated fg around box excluding box interior itself, or fill frac of surrounding ring
        pad = 12
        x1, y1 = max(0, bx - pad), max(0, by - pad)
        x2, y2 = min(w, bx + bw + pad), min(h, by + bh + pad)
        ring = fg_bin[y1:y2, x1:x2].copy()
        ring[by - y1:by + bh - y1, bx - x1:bx + bw - x1] = 0
        ring_area = max(1, ring.size - bw * bh)
        surround_fg = float(ring.sum()) / float(ring_area)
        txt = (b.get("text") or b.get("ocr_text") or "").strip()
        if surround_fg >= 0.65:
            inside_ocr += 1
            if len(txt) <= 24:
                short_inside += 1
        else:
            outside_ocr += 1
    comp = splitter.analyze_composition(work_img)
    regs = comp.get("regions", [])
    cat_db = rows[aid].get("category", "?")
    print(f"  #{aid:3d} cb={int(is_cb)} cat={cat_db:12s} regs={len(regs):2d} ocr={len(boxes):2d} glyph={len(glyph_only):2d} (in={inside_ocr}, short_in={short_inside}, out={outside_ocr})")
