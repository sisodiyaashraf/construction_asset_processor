import json
import sys
from pathlib import Path
import cv2
import numpy as np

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
alpha_cur = load_sparkle_alpha_map()

print("=== A. CHECK #51, #126, #21, #18 AT EXACT (W-166, H-166) VS ARGMAX ===")
for aid in (51, 126, 21, 18, 133, 135):
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    # Evaluate exact canonical (W-166, H-166)
    patch_exact = img[cy:cy+108, cx:cx+108]
    ok_e, sc_e, _ = eng.evaluate_patch_gates(patch_exact, "Bottom-Right")
    rev_e, _ = eng.reverse_alpha_remove_sparkle(img, cx, cy, 108, 108)
    s_rev_e = eng.score_sparkle_box(rev_e, cx, cy, 108, 108, "Bottom-Right")
    # Measure edge gradient inside 2px ring around star edge after reverse alpha
    edge_zone = cv2.morphologyEx((tpl > 0.15).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
    g_before = cv2.cvtColor(patch_exact, cv2.COLOR_BGR2GRAY).astype(np.float32)
    g_after_e = cv2.cvtColor(rev_e[cy:cy+108, cx:cx+108], cv2.COLOR_BGR2GRAY).astype(np.float32)
    # Local 7x7 median excluding star core? Actually compare edge_zone pixels to 9x9 median outside star edge
    med_after = cv2.medianBlur(g_after_e.astype(np.uint8), 9).astype(np.float32)
    ring_err_e = float(np.percentile(np.abs(g_after_e - med_after)[edge_zone & (g_before < 248)], 95)) if np.any(edge_zone & (g_before < 248)) else 0.0

    # Compare to argmax box from detect_gemini_sparkles
    cands, _ = eng.detect_gemini_sparkles(img)
    bx, by = cands[0]["x"], cands[0]["y"]
    sc_a = cands[0]["ncc_score"]
    rev_a, _ = eng.reverse_alpha_remove_sparkle(img, bx, by, 108, 108)
    g_after_a = cv2.cvtColor(rev_a[by:by+108, bx:bx+108], cv2.COLOR_BGR2GRAY).astype(np.float32)
    med_a = cv2.medianBlur(g_after_a.astype(np.uint8), 9).astype(np.float32)
    g_bef_a = cv2.cvtColor(img[by:by+108, bx:bx+108], cv2.COLOR_BGR2GRAY).astype(np.float32)
    ring_err_a = float(np.percentile(np.abs(g_after_a - med_a)[edge_zone & (g_bef_a < 248)], 95)) if np.any(edge_zone & (g_bef_a < 248)) else 0.0
    print(f"ID {aid:3d} ({w}x{h}): exact=({cx},{cy}) ncc={sc_e:.4f}->rev={s_rev_e:.4f} ringP95={ring_err_e:.1f} | "
          f"argmax=({bx},{by}) ncc={sc_a:.4f} ringP95={ring_err_a:.1f}")

print("\n=== B. ESTIMATE ALPHA ACROSS EVERY UNIFORM-BACKDROP DEV IMAGE & NON-FRESH RESOLUTIONS ===")
# Check both strict planar/uniform (after bilinear plane fit so smooth sky gradients like #116/#120/#136/#137/#126 qualify too!)
alpha_estimates = []
bg_mask = tpl < 0.03
ys_all, xs_all = np.mgrid[0:108, 0:108]
ys_bg, xs_bg = ys_all[bg_mask], xs_all[bg_mask]
A_mat = np.column_stack([np.ones_like(xs_bg), xs_bg, ys_bg])
A_full = np.column_stack([np.ones(108*108), xs_all.ravel(), ys_all.ravel()])

with db.get_connection() as conn:
    all_rows = conn.execute("SELECT id, filename, width, height, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()

for r in all_rows:
    aid = r["id"]
    if aid in s11 or aid in s23:
        continue
    in_dev = aid in dev55
    if not in_dev and (r["width"], r["height"]) == (2752, 1536):
        continue
    img = cv2.imread(r["original_path"], cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    if cx < 0 or cy < 0 or cx + 108 > w or cy + 108 > h:
        continue
    patch = img[cy:cy+108, cx:cx+108].astype(np.float32)
    g = cv2.cvtColor(patch.astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
    # Detrend bilinear background using bg_mask
    coef, _, _, _ = np.linalg.lstsq(A_mat, g[bg_mask], rcond=None)
    B_plane = (A_full @ coef).reshape(108, 108)
    resid_bg_std = float(np.std(g[bg_mask] - B_plane[bg_mask]))
    raw_bg_std = float(np.std(g[bg_mask]))
    ok_e, sc_e, _ = eng.evaluate_patch_gates(patch.astype(np.uint8), "Bottom-Right")
    if ok_e and sc_e >= 0.48 and (raw_bg_std < 18.0 or resid_bg_std < 12.0) and float(np.mean(B_plane)) < 238.0:
        # Per-channel alpha weighted average where (255 - B_c) >= 15
        B_bgr = np.zeros((108, 108, 3), dtype=np.float32)
        for ch in range(3):
            c_ch, _, _, _ = np.linalg.lstsq(A_mat, patch[:, :, ch][bg_mask], rcond=None)
            B_bgr[:, :, ch] = np.clip((A_full @ c_ch).reshape(108, 108), 0.0, 250.0)
        denom = 255.0 - np.mean(B_bgr, axis=2)
        I_mean = np.mean(patch, axis=2)
        B_mean = np.mean(B_bgr, axis=2)
        a_est = np.clip((I_mean - B_mean) / np.maximum(12.0, 255.0 - B_mean), 0.0, 0.95)
        # compare to alpha_cur inside star_core (tpl > 0.5)
        mae_vs_cur = float(np.mean(np.abs(a_est[tpl > 0.5] - alpha_cur[tpl > 0.5])))
        med_peak = float(np.median(a_est[tpl > 0.7]))
        alpha_estimates.append((aid, f"{w}x{h}", in_dev, raw_bg_std, resid_bg_std, float(np.mean(B_mean)), sc_e, med_peak, mae_vs_cur, a_est))
        print(f"  {'DEV55' if in_dev else 'OTHER'} ID {aid:3d} ({w}x{h}) | raw_std={raw_bg_std:5.2f} plane_std={resid_bg_std:5.2f} | "
              f"B_mean={float(np.mean(B_mean)):5.1f} ncc={sc_e:.4f} | star_med_alpha={med_peak:.4f} | MAE_vs_cur={mae_vs_cur:.4f}")

if len(alpha_estimates) >= 2:
    dev_ests = [x for x in alpha_estimates if x[2] and x[4] < 10.0]
    all_arr = np.stack([x[-1] for x in alpha_estimates], axis=0)
    print(f"Total clean candidates: {len(alpha_estimates)} (strict planar dev plane_std<10: {len(dev_ests)})")
    if dev_ests:
        arr_d = np.stack([x[-1] for x in dev_ests], axis=0)
        print(f"  DEV strict planar inter-estimate std (star core tpl>0.5): {float(np.mean(np.std(arr_d, axis=0)[tpl>0.5])):.4f}, "
              f"overall mean std: {float(np.mean(np.std(arr_d, axis=0))):.4f}")
    print(f"  All {len(alpha_estimates)} inter-estimate std (star core tpl>0.5): {float(np.mean(np.std(all_arr, axis=0)[tpl>0.5])):.4f}")
