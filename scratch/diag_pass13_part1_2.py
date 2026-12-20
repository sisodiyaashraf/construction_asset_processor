import json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template, compute_masked_ncc_map
from core.transparency_engine import detect_checkerboard_background, remove_checkerboard_rgba

snap = json.load(open("reports/validation/config_snapshot_pre_eval_v6.json"))
t15 = set(snap["dataset_splits"]["target_15_ids"])
d40 = set(snap["dataset_splits"]["pass_5_holdout_40_ids"])
dev55 = sorted(t15 | d40)

eng = WatermarkDetectionEngine()
tpl = load_sparkle_template()
out_dir = Path("reports/validation/pass13_faint_sparkles")
out_dir.mkdir(parents=True, exist_ok=True)

def inspect_patch_raw(patch_bgr, label=""):
    gray = cv2.cvtColor(patch_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    ph, pw = gray.shape
    tpl_r = cv2.resize(tpl, (pw, ph), interpolation=cv2.INTER_AREA)
    yy, xx = np.mgrid[0:ph, 0:pw]
    star_core = tpl_r > 0.55
    star_full = tpl_r > 0.25
    notches = (~star_full) & (tpl_r < 0.05) & (np.abs(xx - pw/2.0) < pw*0.39) & (np.abs(yy - ph/2.0) < ph*0.39)
    p_std = float(np.std(gray))
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    edge_e = float(np.mean(np.hypot(gx, gy)[star_full]))
    cv_vals, nv_vals = gray[star_core], gray[notches]
    dL_all = float(np.mean(cv_vals) - np.mean(nv_vals))
    nw_c = cv_vals < 248.0
    nw_n = nv_vals < 248.0
    dL_nw = float(np.mean(cv_vals[nw_c]) - np.mean(nv_vals[nw_n])) if (np.any(nw_c) and np.any(nw_n)) else dL_all
    nw_core_frac = float(np.mean(nw_c))
    nw_box_frac = float(np.mean(gray < 248.0))
    u_ncc = float(cv2.matchTemplate(gray, tpl_r, cv2.TM_CCOEFF_NORMED)[0, 0]) if p_std > 0 else 0.0
    m_ncc14 = float(compute_masked_ncc_map(gray, tpl_r, min_nonwhite_frac=0.14)[0, 0])
    m_ncc03 = float(compute_masked_ncc_map(gray, tpl_r, min_nonwhite_frac=0.03)[0, 0])
    # Also compute masked_ncc using 252 threshold (for #12 light corner!)
    valid252 = (gray < 252.0).astype(np.float32)
    m_ncc252 = 0.0
    if np.sum(valid252) >= 200:
        g_v = gray[valid252 > 0]
        t_v = tpl_r[valid252 > 0]
        if np.std(g_v) > 2.0 and np.std(t_v) > 1e-3:
            m_ncc252 = float(np.corrcoef(g_v, t_v)[0, 1])
    ok_cur, sc_cur, diag_cur = eng.evaluate_patch_gates(patch_bgr, "Bottom-Right", canonical_br=True)
    return {
        "u_ncc": round(u_ncc, 4),
        "m_ncc14": round(m_ncc14, 4),
        "m_ncc03": round(m_ncc03, 4),
        "m_ncc252": round(m_ncc252, 4),
        "std": round(p_std, 2),
        "edge": round(edge_e, 2),
        "dL_all": round(dL_all, 1),
        "dL_nw": round(dL_nw, 1),
        "nw_box": round(nw_box_frac, 3),
        "nw_core": round(nw_core_frac, 3),
        "cur_ok": ok_cur,
        "cur_sc": round(sc_cur, 4),
        "cur_reason": diag_cur.get("reason", "pass"),
    }

print("=== 1. FAINT MISSED SPARKLES (#2, #3, #12, #37, #54, #141) METRICS + 6x CROPS ===")
faint_ids = [2, 3, 12, 37, 54, 141]
crops_6x = []
for aid in faint_ids:
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    # Check exact (W-166, H-166) AND best offset in +-6px window
    patch = img[cy:cy+108, cx:cx+108]
    st = inspect_patch_raw(patch)
    # Also scan +-6px with m_ncc03 to see if star shifted slightly (like #2 or #12)
    gray_roi = cv2.cvtColor(img[cy-6:cy+114, cx-6:cx+114], cv2.COLOR_BGR2GRAY).astype(np.float32)
    nm03 = compute_masked_ncc_map(gray_roi, tpl, min_nonwhite_frac=0.03)
    _, best03, _, best_loc = cv2.minMaxLoc(nm03)
    bx_best, by_best = (cx - 6) + best_loc[0], (cy - 6) + best_loc[1]
    print(f"ID {aid:3d} ({w}x{h}) exact=({cx},{cy}): {st} | best_in_6px=({bx_best},{by_best}) m03={best03:.4f}")

    # Save 6x individual crop
    c_raw = img[max(0, cy-6):min(h, cy+114), max(0, cx-6):min(w, cx+114)]
    c6 = cv2.resize(c_raw, (c_raw.shape[1]*6, c_raw.shape[0]*6), interpolation=cv2.INTER_NEAREST)
    cv2.imwrite(str(out_dir / f"id_{aid}_missed_6x.png"), c6)

print("\n=== 2. CHECK 16 CLEAN BR CONTROLS WITH NEW METRICS (m_ncc03, m_ncc252) ===")
clean_16 = [1, 10, 11, 13, 15, 24, 46, 55, 88, 89, 95, 97, 108, 123, 124, 145]
for aid in clean_16:
    img = cv2.imread(db.get_asset(aid)["original_path"], cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    st = inspect_patch_raw(img[h-166:h-58, w-166:w-58])
    if st["m_ncc03"] > 0 or st["m_ncc252"] > 0 or st["std"] > 5:
        print(f"  CLEAN #{aid:3d}: {st}")

print("\n=== 3. CHECKERBOARD REMOVAL EDGE SAFETY & INTERIOR ALPHA HOLES ===")
for aid in (3, 20, 23, 37, 86, 141):
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    is_cb, hits, tones = detect_checkerboard_background(img)
    rgba, bg_mask = remove_checkerboard_rgba(img, tones)
    alpha = rgba[:, :, 3]
    fg_bin = (alpha > 0).astype(np.uint8)
    # Count interior holes completely surrounded by foreground (fill external flood from border of fg_bin)
    inv_fg = (fg_bin == 0).astype(np.uint8)
    _, h_lbl, h_stats, _ = cv2.connectedComponentsWithStats(inv_fg, connectivity=4)
    h, w = img.shape[:2]
    ext_lbls = set(np.unique(h_lbl[0, :])) | set(np.unique(h_lbl[-1, :])) | set(np.unique(h_lbl[:, 0])) | set(np.unique(h_lbl[:, -1]))
    ext_lbls.discard(0)
    hole_px = sum(int(h_stats[k, cv2.CC_STAT_AREA]) for k in range(1, h_stats.shape[0]) if k not in ext_lbls)
    hole_cnt = sum(1 for k in range(1, h_stats.shape[0]) if k not in ext_lbls and int(h_stats[k, cv2.CC_STAT_AREA]) >= 16)
    # Check light/metallic border pixels inside bg_mask adjacent to fg
    # Near border of mask: 3px ring of bg_mask touching fg where original was very light/neutral or gradient was smooth (< 15)
    ring_out = (cv2.dilate(fg_bin, np.ones((7, 7), np.uint8)) > 0) & bg_mask
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad = np.hypot(gx, gy)
    light_smooth_out = int(np.count_nonzero(ring_out & (gray > 210) & (grad < 12)))
    print(f"ID {aid:3d}: bg_pct={float(np.mean(bg_mask)*100):.1f}% | holes>=16px={hole_cnt} ({hole_px}px total) | light_smooth_border_out={light_smooth_out}px")

print("\n=== 4. UI CATEGORY SIGNALS ON #37, #86 vs OTHER 55 ASSETS ===")
for aid in (3, 20, 23, 26, 27, 29, 32, 33, 37, 46, 54, 65, 86, 120, 141):
    img = cv2.imread(db.get_asset(aid)["original_path"], cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # Signal 1: Dark slate UI panel pixels (low saturation S<45, dark V in 25..95) inside contours with rectangular fill >= 0.72
    dark_panels = ((hsv[:, :, 1] < 50) & (hsv[:, :, 2] >= 25) & (hsv[:, :, 2] <= 95)).astype(np.uint8) * 255
    cnts, _ = cv2.findContours(dark_panels, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    rect_panels = 0
    rect_panel_area = 0
    for c in cnts:
        x, y, cw, ch = cv2.boundingRect(c)
        ca = cv2.contourArea(c)
        if cw >= 100 and ch >= 40 and ca >= (w * h * 0.008):
            rect_fill = ca / float(max(1, cw * ch))
            if rect_fill >= 0.68:
                rect_panels += 1
                rect_panel_area += ca
    # Also check how many UI OCR/text candidates sit INSIDE those dark rectangular panels
    print(f"ID {aid:3d}: dark_rect_panels={rect_panels}, panel_area_pct={rect_panel_area*100.0/(w*h):.1f}%")
