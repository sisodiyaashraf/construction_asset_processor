import json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template, load_sparkle_alpha_map, compute_masked_ncc_map

snap = json.load(open("reports/validation/config_snapshot_pre_fresh_test_v4.json"))
t15 = set(snap["dataset_splits"]["target_15_ids"])
d40 = set(snap["dataset_splits"]["pass_5_holdout_40_ids"])
s11 = set(snap["dataset_splits"]["seed_11_CONTAMINATED_DO_NOT_USE"])
s23 = set(snap["dataset_splits"]["seed_23_fresh_untouched_ids_FROZEN_DO_NOT_RUN"])
dev55 = sorted(t15 | d40)

eng = WatermarkDetectionEngine()
tpl = load_sparkle_template()
alpha_map = load_sparkle_alpha_map()

# Star mask & perimeter ring
star_mask = (alpha_map > 0.015).astype(np.uint8)
star_outline = cv2.morphologyEx((tpl > 0.12).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
ring_2px = cv2.dilate(star_outline.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0

print("=== 1. EXACT CANONICAL VS ARGMAX ON #51, #21, #18, #126 ===")
for aid in (51, 21, 18, 126):
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    # Use min_nonwhite_frac=0.14 at canonical BR
    cx, cy = w - 166, h - 166
    patch_exact = img[cy:cy+108, cx:cx+108]
    g_p = cv2.cvtColor(patch_exact, cv2.COLOR_BGR2GRAY).astype(np.float32)
    m_map14 = compute_masked_ncc_map(g_p, tpl, min_nonwhite_frac=0.14)
    rev_e, _ = eng.reverse_alpha_remove_sparkle(img, cx, cy, 108, 108)
    g_after = cv2.cvtColor(rev_e[cy:cy+108, cx:cx+108], cv2.COLOR_BGR2GRAY).astype(np.float32)
    g_bef = g_p
    # Ridge anomaly relative to 5x5 median in areas without pre-existing strong outline
    med5 = cv2.medianBlur(g_after.astype(np.uint8), 5).astype(np.float32)
    diff_med5 = np.abs(g_after - med5)
    valid_ring = ring_2px & (g_bef < 248)
    print(f"ID {aid:3d} at canonical ({cx},{cy}): m_ncc14={float(m_map14[0,0]):.4f}, "
          f"ring_med5_max={float(np.max(diff_med5[valid_ring])) if np.any(valid_ring) else 0:.1f}, "
          f"ring_med5_p95={float(np.percentile(diff_med5[valid_ring],95)) if np.any(valid_ring) else 0:.1f}, "
          f"ring_med5_mean={float(np.mean(diff_med5[valid_ring])) if np.any(valid_ring) else 0:.2f}")

print("\n=== 2. 10 REAL SPARKLE IMAGES NON-CIRCULAR CLEAN RECOVERY TEST ===")
# Select 10 real sparkle images from non-fresh assets (DEV55 + OTHER non-fresh) on smooth/low-texture backdrops
with db.get_connection() as conn:
    rows = conn.execute("SELECT id, filename, width, height, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()

bg_m = tpl < 0.03
ys_a, xs_a = np.mgrid[0:108, 0:108]
A_bg = np.column_stack([np.ones(np.sum(bg_m)), xs_a[bg_m], ys_a[bg_m]])
A_all = np.column_stack([np.ones(108*108), xs_a.ravel(), ys_a.ravel()])
inner_star = (tpl > 0.20)

smooth_sparkle_cases = []
for r in rows:
    aid = r["id"]
    if aid in s11 or aid in s23:
        continue
    img = cv2.imread(r["original_path"], cv2.IMREAD_COLOR)
    if img is None:
        continue
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    if cx < 0 or cy < 0 or cx + 108 > w or cy + 108 > h:
        continue
    patch = img[cy:cy+108, cx:cx+108].astype(np.float32)
    g = cv2.cvtColor(patch.astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
    ok, sc, _ = eng.evaluate_patch_gates(patch.astype(np.uint8), "Bottom-Right")
    if not (ok and sc >= 0.48):
        continue
    coef, _, _, _ = np.linalg.lstsq(A_bg, g[bg_m], rcond=None)
    B_plane = (A_all @ coef).reshape(108, 108)
    bg_fit_rmse = float(np.sqrt(np.mean((g[bg_m] - B_plane[bg_m])**2)))
    if bg_fit_rmse < 26.0:
        smooth_sparkle_cases.append((bg_fit_rmse, aid, w, h, img, cx, cy, B_plane))

smooth_sparkle_cases.sort(key=lambda x: x[0])
print(f"Found {len(smooth_sparkle_cases)} non-fresh sparkle hits with smooth surround fit RMSE < 26.0:")
for rmse, aid, w, h, img, cx, cy, _ in smooth_sparkle_cases[:12]:
    rev, _ = eng.reverse_alpha_remove_sparkle(img, cx, cy, 108, 108)
    # Build reference image cleanly from ONLY surrounding ring outside star_mask (alpha<=0.015) using channelwise plane/Telea
    patch_bef = img[cy:cy+108, cx:cx+108].astype(np.float32)
    patch_aft = rev[cy:cy+108, cx:cx+108].astype(np.float32)
    B_ref = np.zeros_like(patch_aft)
    for ch in range(3):
        c_ch, _, _, _ = np.linalg.lstsq(A_bg, patch_bef[:, :, ch][bg_m], rcond=None)
        B_ref[:, :, ch] = np.clip((A_all @ c_ch).reshape(108, 108), 0.0, 255.0)
    err_bef = np.abs(patch_bef[inner_star] - B_ref[inner_star])
    err_aft = np.abs(patch_aft[inner_star] - B_ref[inner_star])
    mse_aft = float(np.mean((patch_aft[inner_star] - B_ref[inner_star])**2))
    psnr = 10.0 * np.log10((255.0**2) / max(1e-4, mse_aft))
    grp = "DEV" if aid in dev55 else "NF"
    print(f"  {grp} ID {aid:3d} ({w}x{h}) bg_fit_rmse={rmse:4.1f} | bef_MAE={float(np.mean(err_bef)):5.2f} -> aft_MAE={float(np.mean(err_aft)):5.2f} | PSNR={psnr:5.2f} dB")

print("\n=== 3. NEGATIVE CONTROL SET (NO SPARKLE AT BR + NON-BR CANONICAL CORNERS) ===")
# A) Images in DEV55 with NO sparkle in BR corner (25 of 55) where we test canonical (W-166, H-166)
# B) Non-BR corners of DEV55 at canonical offset (166 from corner)
br_neg_raw, br_neg_gated = [], []
nonbr_neg_raw, nonbr_neg_gated = [], []
for aid in dev55:
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    cx, cy = w - 166, h - 166
    p_br = img[cy:cy+108, cx:cx+108]
    g_br = g[cy:cy+108, cx:cx+108]
    ok_br, sc_br, _ = eng.evaluate_patch_gates(p_br, "Bottom-Right")
    # If not a detected sparkle (i.e. < 0.48), treat as verified BR negative control if structured or flat
    cands_check, _ = eng.detect_gemini_sparkles(img)
    has_br_sp = any(c["corner"] == "Bottom-Right" for c in cands_check)
    if not has_br_sp:
        raw_m = float(compute_masked_ncc_map(g_br, tpl, min_nonwhite_frac=0.14)[0, 0])
        br_neg_raw.append((aid, raw_m, sc_br if ok_br else 0.0, float(np.std(g_br))))
        br_neg_gated.append((aid, sc_br if ok_br else 0.0))
    for cname, kx, ky in [("TL", 58, 58), ("TR", w-166, 58), ("BL", 58, h-166)]:
        pk = img[ky:ky+108, kx:kx+108]
        gk = g[ky:ky+108, kx:kx+108]
        ok_k, sc_k, _ = eng.evaluate_patch_gates(pk, cname)
        raw_u = float(cv2.matchTemplate(gk, tpl, cv2.TM_CCOEFF_NORMED)[0, 0]) if np.std(gk) >= 4.0 else 0.0
        nonbr_neg_raw.append((aid, cname, raw_u, sc_k if ok_k else 0.0))
        if ok_k:
            nonbr_neg_gated.append((aid, cname, sc_k))

print(f"BR no-sparkle images (N={len(br_neg_raw)}): structured(std>=4)={sum(1 for x in br_neg_raw if x[3]>=4)}, "
      f"max_raw_masked={max(x[1] for x in br_neg_raw):.4f}, max_gated={max(x[1] for x in br_neg_gated):.4f}")
for x in sorted(br_neg_raw, key=lambda z: -z[1])[:8]:
    print(f"  BR neg ID {x[0]:3d}: std={x[3]:5.1f} raw_masked={x[1]:.4f} gated={x[2]:.4f}")
print(f"Non-BR canonical corners (N={len(nonbr_neg_raw)}): gated_pass={len(nonbr_neg_gated)}, "
      f"max_raw={max(x[2] for x in nonbr_neg_raw):.4f}, max_gated={max((x[2] for x in nonbr_neg_gated), default=0):.4f}")
