"""Verify:
1) Checkerboard enclosed metallic/light-object incursion metric (fg_perimeter_frac) on 6 CB images
2) Exact canonical gate + threshold on 16 Clean BR, 165 Non-BR, missed 6, existing TPs, and 10 clean corners at 10/20/30/40%
"""
import json
import sqlite3
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import WatermarkDetectionEngine, compute_masked_ncc_map, _build_parametric_astroid_template
from core.transparency_engine import detect_checkerboard_background, remove_checkerboard_rgba

CHECKERBOARD_IDS = [3, 20, 23, 37, 86, 141]
CLEAN_BR_IDS = [1, 10, 11, 13, 15, 24, 46, 55, 88, 89, 95, 97, 108, 123, 124, 145]
MISSED_SPARKLE_IDS = [2, 3, 12, 37, 54, 141]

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

print("=== 1) CHECKERBOARD LIGHT-OBJECT EROSION (FG PERIMETER ENCLOSURE) ===")
for aid in CHECKERBOARD_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    is_cb, hits, tones = detect_checkerboard_background(img)
    rgba, _ = remove_checkerboard_rgba(img, tones=tones)
    t0, t1 = min(tones[0]), max(tones[0])
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sat = np.max(img, axis=2).astype(np.float32) - np.min(img, axis=2).astype(np.float32)
    fg_fill = (rgba[:, :, 3] > 127).astype(np.uint8)
    non_br = np.ones((h, w), dtype=bool)
    non_br[h - 200:, w - 200:] = False

    # Measure neutral pixels in bg near fg that deviate from BOTH checkerboard tones OR bright rim > t1+10
    # Check pixels inside closed fg (25x25) or within 4px of fg that are NOT dark/mid-checkerboard:
    dil4 = cv2.dilate(fg_fill, np.ones((9, 9), np.uint8), iterations=1) > 0
    near_bg = (~(fg_fill > 0)) & dil4 & non_br
    bright_leak = (near_bg & (gray > max(t1 + 10.0, 215.0)) & (sat < 30.0)).astype(np.uint8)
    nb, lb, sb, _ = cv2.connectedComponentsWithStats(bright_leak, connectivity=8)
    enclosed_blobs = []
    enclosed_px = 0
    for i in range(1, nb):
        area = int(sb[i, 4])
        if area < 35:
            continue
        bx, by, bw, bh = int(sb[i, 0]), int(sb[i, 1]), int(sb[i, 2]), int(sb[i, 3])
        x1, y1 = max(0, bx - 2), max(0, by - 2)
        x2, y2 = min(w, bx + bw + 2), min(h, by + bh + 2)
        sub_c = (lb[y1:y2, x1:x2] == i).astype(np.uint8)
        perim = (cv2.dilate(sub_c, np.ones((3, 3), np.uint8)) - sub_c) > 0
        fg_sub = fg_fill[y1:y2, x1:x2] > 0
        # Also exclude near-dark pure black only? No, any foreground pixel touching perimeter
        fg_perim_frac = float(np.sum(perim & fg_sub)) / max(1.0, float(np.sum(perim)))
        if fg_perim_frac >= 0.45:
            enclosed_px += area
            enclosed_blobs.append((area, round(fg_perim_frac, 2), bx, by))
    # Also quantify total changed near-border light-tone pixels within 3px of mask edge:
    border3 = (~(fg_fill > 0)) & (cv2.dilate(fg_fill, np.ones((7, 7), np.uint8)) > 0) & non_br & (gray > t1 + 10.0) & (sat < 30.0)
    print(f"  #{aid:3d}: near3_bright={int(border3.sum()):5d} enclosed_fg>=0.45 bright_px={enclosed_px:4d} blobs={enclosed_blobs}")

print("\n=== 2) CANONICAL GATE CALIBRATION (INCLUDING SUBTLE 10% & #12) ===")
eng = WatermarkDetectionEngine()
th0, tw0 = eng._sparkle_tpl.shape
alpha_tpl = eng._sparkle_alpha
alpha_norm = np.clip(alpha_tpl / float(np.max(alpha_tpl)), 0.0, 1.0)

def candidate_gate_v2(patch_bgr):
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

    # Route A: Subtle/faint canonical sparkle on uniform tinted backdrop (catches 10% stamps with low std/edge!)
    if u_ncc >= 0.55 and dL_all >= 1.6 and edge_energy >= 2.0 and dark_core <= 0.12:
        return True, round(u_ncc, 4), "subtle_uniform"

    # Standard structure gates:
    if patch_std < 4.0:
        return False, 0.0, "low_std"
    # Route B structure exception for bright studio gray (#12: std>=12, dL>=12, edge>=3.0, u_ncc>=0.20)
    if edge_energy < 4.0 and not (patch_std >= 12.0 and dL_all >= 12.0 and edge_energy >= 3.0 and u_ncc >= 0.20):
        return False, 0.0, "flat_corner"
    if dL_all < 6.0 and dL_nw < 25.0:
        return False, 0.0, "no_positive_contrast"
    if dark_core > 0.12:
        return False, 0.0, "dark_ink_object"

    allow_clip = (
        (u_ncc >= 0.02 and nw_core_frac >= 0.15 and dL_nw >= 45.0 and dark_core <= 0.05)
        or (nw_core_frac >= 0.40 and dL_nw >= 45.0 and dark_core <= 0.05 and u_ncc >= -0.10)
    )
    if u_ncc < 0.05 and not allow_clip:
        return False, 0.0, "negative_unmasked_ncc"

    m_ncc = float(compute_masked_ncc_map(gray, tpl_r, min_nonwhite_frac=0.08)[0, 0])
    # White-clip at 252.5 for very bright studio floors (#12)
    nw252 = gray < 252.5
    if float(np.mean(nw252)) >= 0.08 and float(np.std(gray[nw252])) > 1e-4:
        g0 = gray[nw252] - np.mean(gray[nw252])
        t0_v = tpl_r[nw252] - np.mean(tpl_r[nw252])
        m252 = float(np.sum(g0 * t0_v) / (np.linalg.norm(g0) * np.linalg.norm(t0_v) + 1e-8))
    else:
        m252 = m_ncc

    if nw_core_frac < 0.14:
        if u_ncc < 0.22 or m252 <= 0.0:
            return False, 0.0, "tiny_nonwhite_sliver"
        score = min(u_ncc, m252)
    elif edge_energy < 4.0 and m_ncc < 0.10:
        score = m252
    else:
        score = m_ncc
    return True, round(score, 4), "pass"

def summarize(vals, label):
    a = np.asarray(vals, dtype=np.float64)
    print(f"  {label} (N={len(a)}): min={a.min():.4f}, med={np.median(a):.4f}, P95={np.percentile(a, 95):.4f}, P99={np.percentile(a, 99):.4f}, max={a.max():.4f}")

# Test 16 Clean BR
clean_v = []
for aid in CLEAN_BR_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    rx1, ry1 = max(0, cx - 6), max(0, cy - 6)
    rx2, ry2 = min(w, cx + tw0 + 6), min(h, cy + th0 + 6)
    best = 0.0
    for yy in range(ry1, ry2 - th0 + 1, 2):
        for xx in range(rx1, rx2 - tw0 + 1, 2):
            ok, sc, _ = candidate_gate_v2(img[yy:yy+th0, xx:xx+tw0])
            if ok and sc > best:
                best = sc
    ok, sc, _ = candidate_gate_v2(img[cy:cy+th0, cx:cx+tw0])
    if ok and sc > best:
        best = sc
    clean_v.append(best)
summarize(clean_v, "v2 on 16 Clean BR")

# Test 165 Non-BR
nonbr_v = []
nonbr_top = []
for aid in DEV55_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    mx, my = 166 - tw0, 166 - th0
    for cname, (px, py) in [("TL", (mx, my)), ("TR", (w - 166, my)), ("BL", (mx, h - 166))]:
        ok, sc, r = candidate_gate_v2(img[py:py+th0, px:px+tw0])
        nonbr_v.append(sc if ok else 0.0)
        if ok and sc > 0.18:
            nonbr_top.append((sc, aid, cname, r))
summarize(nonbr_v, "v2 on 165 Non-BR")
print("  Non-BR > 0.18:", sorted(nonbr_top, reverse=True))

print("Missed 6 under v2:")
for aid in MISSED_SPARKLE_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    rx1, ry1 = max(0, cx - 6), max(0, cy - 6)
    rx2, ry2 = min(w, cx + tw0 + 6), min(h, cy + th0 + 6)
    ok, sc, r = candidate_gate_v2(img[cy:cy+th0, cx:cx+tw0])
    best = (ok, sc, r, cx, cy)
    for yy in range(ry1, ry2 - th0 + 1, 2):
        for xx in range(rx1, rx2 - tw0 + 1, 2):
            ok2, sc2, r2 = candidate_gate_v2(img[yy:yy+th0, xx:xx+tw0])
            if ok2 and (not best[0] or sc2 > best[1]):
                best = (ok2, sc2, r2, xx, yy)
    print(f"  #{aid}: exact=({ok}, {sc:.4f}, {r}) best+-6=({best[0]}, {best[1]:.4f}, {best[2]} @{best[3]},{best[4]})")

# Test 10 smooth non-white clean corners at 10/20/30/40%
CLEAN10_SMOOTH = [
    (120, 0), (133, -1), (32, 1), (136, 1), (137, 0),
    (135, -1), (126, 1), (122, 0), (116, 0), (31, 0),
]
print("\n=== 10 SMOOTH CLEAN CORNERS AT 10/20/30/40% UNDER v2 ===")
for op in [0.10, 0.20, 0.30, 0.40]:
    scs = []
    fails = []
    for aid, fl in CLEAN10_SMOOTH:
        img = cv2.flip(cv2.imread(rows[aid]["original_path"]), fl)
        h, w = img.shape[:2]
        cx, cy = w - 166, h - 166
        a = (alpha_norm * op)[..., None]
        roi = img[cy:cy+th0, cx:cx+tw0].astype(np.float32)
        stamped = np.clip(roi * (1.0 - a) + 255.0 * a, 0, 255).astype(np.uint8)
        ok, sc, r = candidate_gate_v2(stamped)
        scs.append(sc if ok else 0.0)
        if not ok or sc < 0.24:
            fails.append((aid, ok, sc, r))
    print(f"  opacity={int(op*100)}%: pass={sum(1 for s in scs if s >= 0.24)}/10 min={min(scs):.4f} med={np.median(scs):.4f} fails={fails}")
