"""Verify exact Pass 13 canonical sparkle gate & threshold 0.28 across all controls, missed 6, and 10/20/30/40% synthetic stamps."""
import json
import sqlite3
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import WatermarkDetectionEngine, compute_masked_ncc_map

CLEAN_BR_IDS = [1, 10, 11, 13, 15, 24, 46, 55, 88, 89, 95, 97, 108, 123, 124, 145]
MISSED_SPARKLE_IDS = [2, 3, 12, 37, 54, 141]

with open(ROOT / "reports" / "validation" / "pass12_results_15.json", "r", encoding="utf-8") as f:
    r15 = json.load(f)
with open(ROOT / "reports" / "validation" / "pass12_results_40_dev.json", "r", encoding="utf-8") as f:
    r40 = json.load(f)
DEV55_IDS = [int(x["asset_id"]) for x in (r15 + r40)]

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM assets").fetchall()}
conn.close()

eng = WatermarkDetectionEngine()
th0, tw0 = eng._sparkle_tpl.shape
alpha_tpl = eng._sparkle_alpha
alpha_norm = np.clip(alpha_tpl / float(np.max(alpha_tpl)), 0.0, 1.0)

def eval_canonical_v3(patch_bgr, corner_name="Bottom-Right"):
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

    # 1) Subtle/low-opacity sparkle on uniform tinted/dark canonical BR backdrop
    # (high unmasked shape correlation + positive contrast -> catches 10% opacity even on dark corners)
    if corner_name == "Bottom-Right" and u_ncc >= 0.58 and dL_all >= 1.6 and edge_energy >= 2.0:
        return True, round(u_ncc, 4), "subtle_uniform"

    # 2) Bright studio floor with peripheral dark object edge (#12: star is >=200 non-clipped floor)
    bg_ge200 = gray >= 200.0
    dark_edge_frac = float(np.mean(gray < 200.0))
    frac_254 = float(np.mean(gray >= 254.0))
    if (
        corner_name == "Bottom-Right"
        and 0.01 <= dark_edge_frac <= 0.15
        and frac_254 <= 0.35
        and edge_energy >= 3.0
        and u_ncc >= 0.15
        and float(np.mean(bg_ge200)) >= 0.65
        and float(np.std(gray[bg_ge200])) >= 0.3
    ):
        a = gray[bg_ge200] - float(np.mean(gray[bg_ge200]))
        b = tpl_r[bg_ge200] - float(np.mean(tpl_r[bg_ge200]))
        m_nodark = float(np.sum(a * b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-8))
        if m_nodark >= 0.55 and dL_all >= 10.0:
            return True, round(m_nodark, 4), "nodark_studio_floor"

    # 3) Standard structure gates
    if patch_std < 4.0 or edge_energy < 4.0:
        return False, 0.0, "flat_corner"
    if dL_all < 6.0 and dL_nw < 25.0:
        return False, 0.0, "no_positive_contrast"
    if dark_core > 0.12:
        return False, 0.0, "dark_ink_object"

    # Clipping exception for white-margin overlapping sparkles (#2: small dark/dirt tip in BR star)
    allow_clip = (
        (corner_name == "Bottom-Right" and nw_core_frac >= 0.40 and dL_nw >= 45.0 and dark_core <= 0.05 and u_ncc >= -0.10)
        or (corner_name == "Bottom-Right" and nw_core_frac >= 0.15 and dL_nw >= 45.0 and dark_core <= 0.05 and u_ncc >= 0.02)
    )
    if u_ncc < 0.05 and not allow_clip:
        return False, 0.0, "negative_unmasked_ncc"

    chroma = float(np.mean(np.max(patch_bgr[:, :, :3][star_core], axis=1).astype(np.float32) - np.min(patch_bgr[:, :, :3][star_core], axis=1).astype(np.float32)))
    if chroma > 65.0 and u_ncc < 0.25:
        return False, 0.0, "chromatic_object"

    m_ncc = float(compute_masked_ncc_map(gray, tpl_r, min_nonwhite_frac=0.08)[0, 0])
    if nw_core_frac < 0.14 and u_ncc < 0.30:
        return False, 0.0, "tiny_nonwhite_sliver"
    return True, round(m_ncc, 4), "pass"

def summarize(vals, label):
    a = np.asarray(vals, dtype=np.float64)
    print(f"  {label} (N={len(a)}): min={a.min():.4f}, med={np.median(a):.4f}, P95={np.percentile(a, 95):.4f}, P99={np.percentile(a, 99):.4f}, max={a.max():.4f}")

# 16 Clean BR
clean_s = []
for aid in CLEAN_BR_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    rx1, ry1 = max(0, cx - 6), max(0, cy - 6)
    rx2, ry2 = min(w, cx + tw0 + 6), min(h, cy + th0 + 6)
    best = 0.0
    for yy in range(ry1, ry2 - th0 + 1, 2):
        for xx in range(rx1, rx2 - tw0 + 1, 2):
            ok, sc, _ = eval_canonical_v3(img[yy:yy+th0, xx:xx+tw0], "Bottom-Right")
            if ok and sc > best:
                best = sc
    ok, sc, _ = eval_canonical_v3(img[cy:cy+th0, cx:cx+tw0], "Bottom-Right")
    if ok and sc > best:
        best = sc
    clean_s.append(best)
summarize(clean_s, "v3 on 16 Clean BR (+-6px max)")

# 165 Non-BR
nonbr_s = []
nonbr_hits = []
for aid in DEV55_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    mx, my = 166 - tw0, 166 - th0
    for cname, (px, py) in [("TL", (mx, my)), ("TR", (w - 166, my)), ("BL", (mx, h - 166))]:
        ok, sc, r = eval_canonical_v3(img[py:py+th0, px:px+tw0], "Bottom-Right")
        nonbr_s.append(sc if ok else 0.0)
        if ok and sc >= 0.15:
            nonbr_hits.append((sc, aid, cname, r))
summarize(nonbr_s, "v3 on 165 Non-BR (canonical)")
print("  Non-BR >= 0.15:", sorted(nonbr_hits, reverse=True))

print("Missed 6 under v3:")
for aid in MISSED_SPARKLE_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    ok, sc, r = eval_canonical_v3(img[cy:cy+th0, cx:cx+tw0], "Bottom-Right")
    rx1, ry1 = max(0, cx - 6), max(0, cy - 6)
    rx2, ry2 = min(w, cx + tw0 + 6), min(h, cy + th0 + 6)
    best = (ok, sc, r, cx, cy)
    for yy in range(ry1, ry2 - th0 + 1, 2):
        for xx in range(rx1, rx2 - tw0 + 1, 2):
            ok2, sc2, r2 = eval_canonical_v3(img[yy:yy+th0, xx:xx+tw0], "Bottom-Right")
            if ok2 and (not best[0] or sc2 > best[1]):
                best = (ok2, sc2, r2, xx, yy)
    print(f"  #{aid:3d}: exact=({ok}, {sc:.4f}, {r}) best+-6=({best[0]}, {best[1]:.4f}, {best[2]} @{best[3]},{best[4]})")

print("10 smooth clean corners at 10/20/30/40% under v3 (thresh 0.28):")
CLEAN10_SMOOTH = [
    (120, 0), (133, -1), (32, 1), (136, 1), (137, 0),
    (135, -1), (126, 1), (122, 0), (116, 0), (31, 0),
]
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
        ok, sc, r = eval_canonical_v3(stamped, "Bottom-Right")
        scs.append(sc if ok else 0.0)
        if not ok or sc < 0.28:
            fails.append((aid, ok, sc, r))
    print(f"  opacity={int(op*100)}%: pass={sum(1 for s in scs if s >= 0.28)}/10 min={min(scs):.4f} med={np.median(scs):.4f} fails={fails}")
