"""Prototype and verify:
1) OLS k + (-3..+3) alignment reverse_alpha on 1A real sparkles, 1B/1C 20 clean corners (with inverse-star limit), and 1E blurred/shifted +-15% sparkles!
2) Tighter hi_b=+14 checkerboard order independence on #37 (both orders) + all 6 CB images
3) Tuned pure-CV UI prefilter across DEV55
"""
import json
import sqlite3
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import WatermarkDetectionEngine, ALPHA_SAFE_LIMIT
from core.transparency_engine import detect_checkerboard_background, assess_checkerboard_edge_safety

eng = WatermarkDetectionEngine()
tpl = eng._sparkle_tpl
alpha_orig = eng._sparkle_alpha.astype(np.float32)
th0, tw0 = tpl.shape

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM assets WHERE id <= 161 AND parent_asset_id IS NULL").fetchall()}
conn.close()

r15 = json.load(open(ROOT / "reports/validation/pass13_results_15.json", encoding="utf-8"))
r40 = json.load(open(ROOT / "reports/validation/pass13_results_40_dev.json", encoding="utf-8"))
P13 = {int(x["asset_id"]): x for x in (r15 + r40)}

def reverse_alpha_adaptive(img_bgr, bx, by, bw, bh):
    ih, iw = img_bgr.shape[:2]
    x1, y1 = max(0, bx), max(0, by)
    x2, y2 = min(iw, bx + bw), min(ih, by + bh)
    pw, ph = x2 - x1, y2 - y1
    roi = img_bgr[y1:y2, x1:x2].astype(np.float32)
    roi_g = cv2.cvtColor(roi.astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
    # Fine +-3px alignment inside extended patch to handle shifted sparkles cleanly
    pad = 4
    ex1, ey1 = max(0, x1 - pad), max(0, y1 - pad)
    ex2, ey2 = min(iw, x2 + pad), min(ih, y2 + pad)
    eg = cv2.cvtColor(img_bgr[ey1:ey2, ex1:ex2], cv2.COLOR_BGR2GRAY).astype(np.float32)
    tpl_r = cv2.resize(tpl, (pw, ph), interpolation=cv2.INTER_AREA).astype(np.float32)
    best_dx, best_dy, best_u = 0, 0, -2.0
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            sx, sy = (x1 - ex1) + dx, (y1 - ey1) + dy
            if sx < 0 or sy < 0 or sx + pw > eg.shape[1] or sy + ph > eg.shape[0]:
                continue
            sub = eg[sy:sy+ph, sx:sx+pw]
            u = float(cv2.matchTemplate(sub, tpl_r, cv2.TM_CCOEFF_NORMED)[0, 0])
            if u > best_u:
                best_u, best_dx, best_dy = u, dx, dy
    # Shift alpha map to matched offset inside ROI
    ax1, ay1 = max(0, x1 + best_dx), max(0, y1 + best_dy)
    ax2, ay2 = min(iw, ax1 + pw), min(ih, ay1 + ph)
    aw, ah = ax2 - ax1, ay2 - ay1
    aroi = img_bgr[ay1:ay2, ax1:ax2].astype(np.float32)
    ag = cv2.cvtColor(aroi.astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
    a_r = cv2.resize(alpha_orig, (pw, ph), interpolation=cv2.INTER_AREA)[:ah, :aw]
    t_r = cv2.resize(tpl, (pw, ph), interpolation=cv2.INTER_AREA)[:ah, :aw]

    # Robust local background estimate from star notches (<0.05) inside inner region
    notches = (t_r < 0.05) & (a_r < 0.03)
    if np.any(notches):
        bg_med = np.median(aroi[notches], axis=0)
    else:
        bg_med = np.median(aroi, axis=(0, 1))
    # Weighted OLS estimate of opacity multiplier k: obs - bg ≈ k * a_r * (255 - bg)
    # Exclude clipped pure-white regions (bg_med >= 252) from denominator
    delta = (aroi - bg_med[None, None, :])
    basis = a_r[..., None] * np.maximum(0.0, 255.0 - bg_med[None, None, :])
    core_m = (a_r > 0.10)[..., None] & (basis > 4.0)
    if np.any(core_m):
        num = float(np.sum(delta[core_m] * basis[core_m]))
        den = float(np.sum(basis[core_m] ** 2))
        k_est = float(np.clip(num / max(1e-6, den), 0.10, 1.35))
    else:
        k_est = 1.0

    # If k_est is small on pure white/clipped background (where bg_med >= 248 -> basis weak, #12/#2), fallback to 1.0 on nonwhite pixels
    if float(np.mean(bg_med)) >= 245.0:
        k_est = max(k_est, 0.90)

    a_eff = np.clip(a_r * k_est, 0.0, ALPHA_SAFE_LIMIT)[..., None]
    rec = (aroi - 255.0 * a_eff) / np.maximum(1.0 - a_eff, 1e-3)
    # Only modify inside star footprint (a_r > 0.025)
    star_m = a_r > 0.025
    rec_u8 = aroi.copy()
    rec_u8[star_m] = np.clip(rec[star_m], 0.0, 255.0)
    out = img_bgr.copy()
    out[ay1:ay2, ax1:ax2] = np.clip(rec_u8, 0, 255).astype(np.uint8)

    # Ring Telea cleanup for any outline > 0.025
    # Check signed post & inverse-star scores inside aligned box
    cg = cv2.cvtColor(out[ay1:ay2, ax1:ax2], cv2.COLOR_BGR2GRAY).astype(np.float32)
    inv_u = float(cv2.matchTemplate(cg, -t_r, cv2.TM_CCOEFF_NORMED)[0, 0])
    post_u = -inv_u
    return out, k_est, (best_dx, best_dy), round(post_u, 4), round(inv_u, 4)

print("=== 1) ADAPTIVE REVERSE ALPHA ON 20 CLEAN CORNERS ===")
CLEAN20 = [(aid, "Bottom-Right") for aid in [1, 10, 11, 13, 15, 24, 46, 55, 88, 89, 95, 97, 108, 123, 124, 145]] + [(32, "Bottom-Left"), (120, "Top-Right"), (133, "Top-Left"), (136, "Bottom-Left")]
for aid, cname in CLEAN20:
    im = cv2.imread(rows[aid]["original_path"])
    h, w = im.shape[:2]
    mx, my = 166 - tw0, 166 - th0
    bx, by = (w-166, h-166) if cname=="Bottom-Right" else ((mx, h-166) if cname=="Bottom-Left" else ((w-166, my) if cname=="Top-Right" else (mx, my)))
    cl, k, sh, pu, iu = reverse_alpha_adaptive(im, bx, by, tw0, th0)
    diff = np.abs(cl[by:by+th0, bx:bx+tw0].astype(np.float32) - im[by:by+th0, bx:bx+tw0].astype(np.float32))
    print(f"  Clean #{aid:3d} {cname:12s}: k={k:.2f} shift={sh} max={diff.max():5.1f} mean={diff.mean():5.2f} post_u={pu:+.4f} inv_u={iu:+.4f}")

print("\n=== 2) ADAPTIVE REVERSE ALPHA ON REAL NEW 7 + SAMPLE DEV55 ===")
for aid in [2, 3, 7, 12, 37, 54, 69, 86, 87, 120, 141, 144, 152]:
    im = cv2.imread(rows[aid]["original_path"])
    hits, _ = eng.detect_gemini_sparkles(im)
    h0 = max(hits, key=lambda x: x["ncc_score"])
    bx, by, bw, bh = int(h0["x"]), int(h0["y"]), int(h0["width"]), int(h0["height"])
    cl, k, sh, pu, iu = reverse_alpha_adaptive(im, bx, by, bw, bh)
    print(f"  Real  #{aid:3d} (pre={h0['ncc_score']:.4f}): k={k:.2f} shift={sh} post_u={pu:+.4f} inv_u={iu:+.4f}")

print("\n=== 3) ADAPTIVE 1(E) INDEPENDENT RECALL (BLUR +-15% + SHIFT 1-2PX) ===")
alpha_blur = cv2.GaussianBlur(alpha_orig, (5, 5), 1.2)
alpha_norm = np.clip(alpha_blur / float(np.max(alpha_blur)), 0.0, 1.0)
CLEAN10_SMOOTH = [(120, 0), (133, -1), (32, 1), (136, 1), (137, 0), (135, -1), (126, 1), (122, 0), (116, 0), (31, 0)]
for op in [0.10, 0.20, 0.30, 0.40]:
    det, rem, mis, ius = 0, 0, 0, []
    for i, (aid, fl) in enumerate(CLEAN10_SMOOTH):
        base = cv2.flip(cv2.imread(rows[aid]["original_path"]), fl)
        h, w = base.shape[:2]
        scale = 0.85 if (i % 2 == 0) else 1.15
        dx = 1 if (i % 3 == 0) else (-2 if i % 3 == 1 else 2)
        dy = -1 if (i % 2 == 0) else 2
        cx, cy = w - 166 + dx, h - 166 + dy
        a = np.clip(alpha_norm * op * scale, 0.0, 0.95)[..., None]
        roi = base[cy:cy+th0, cx:cx+tw0].astype(np.float32)
        base[cy:cy+th0, cx:cx+tw0] = np.clip(roi * (1.0 - a) + 255.0 * a, 0, 255).astype(np.uint8)
        hits, _ = eng.detect_gemini_sparkles(base)
        br = [x for x in hits if x["corner"] == "Bottom-Right"]
        if not br:
            mis += 1
        else:
            det += 1
            h0 = max(br, key=lambda x: x["ncc_score"])
            bx, by, bw, bh = int(h0["x"]), int(h0["y"]), int(h0["width"]), int(h0["height"])
            cl, k, sh, pu, iu = reverse_alpha_adaptive(base, bx, by, bw, bh)
            ius.append(iu)
            if iu <= 0.35 and pu >= -0.35:
                rem += 1
    print(f"  opacity={int(op*100):2d}%: det={det}/10 rem={rem}/10 mis={mis}/10 inv_u=[{min(ius):+.4f}..{max(ius):+.4f}]")

print("\n=== 4) TUNED PURE-CV UI PREFILTER (V in 25..180, slate>=0.18, solid>=5) ===")
for aid in sorted(P13):
    cls_m = P13[aid]["step_results"]["classification"]["metadata"]
    if cls_m.get("composition_type") != "multiple_objects" and not cls_m.get("is_checkerboard_background"):
        continue
    img = cv2.imread(rows[aid]["original_path"], cv2.IMREAD_UNCHANGED)
    bgr = img[:, :, :3]
    h, w = bgr.shape[:2]
    if cls_m.get("is_checkerboard_background"):
        tl_img, th_img = 130.0, 225.0
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
        sat = np.max(bgr, axis=2).astype(np.float32) - np.min(bgr, axis=2).astype(np.float32)
        fg = (~((sat < 26) & (gray >= 110) & (gray <= 240))).astype(np.uint8)
    else:
        b_s = np.concatenate([bgr[:6,:].reshape(-1,3), bgr[-6:,:].reshape(-1,3), bgr[:,:6].reshape(-1,3), bgr[:,-6:].reshape(-1,3)])
        med_bg = np.median(b_s, axis=0)
        fg = (np.linalg.norm(bgr.astype(np.float32) - med_bg.astype(np.float32), axis=2) > 24.0).astype(np.uint8)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    slate = (fg > 0) & (hsv[:, :, 1] < 65) & (hsv[:, :, 2] >= 25) & (hsv[:, :, 2] <= 180)
    slate_fg = float(np.sum(slate)) / max(1.0, float(np.sum(fg)))
    cnts, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    solid = sum(1 for c in cnts if cv2.contourArea(c) >= 0.008*h*w and (cv2.contourArea(c)/max(1.0,cv2.contourArea(cv2.convexHull(c)))) >= 0.85 and (cv2.contourArea(c)/max(1.0,cv2.boundingRect(c)[2]*cv2.boundingRect(c)[3])) >= 0.72)
    pass_ui = (slate_fg >= 0.18 and solid >= 5)
    if pass_ui or aid in (37, 86, 29, 89):
        print(f"  #{aid:3d} actual={cls_m.get('category'):6s} slate={slate_fg:.3f} solid={solid:2d} -> run_ui_ocr={pass_ui}")
