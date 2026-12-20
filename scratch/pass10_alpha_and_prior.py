import json
import shutil
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template, compute_masked_ncc_map

TARGET_15 = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]
DEV_40 = [11, 12, 13, 15, 18, 20, 21, 23, 24, 31, 32, 33, 37, 46, 47, 64, 68, 69, 76, 86, 87, 88, 89, 95, 97, 108, 116, 120, 122, 123, 124, 126, 133, 135, 136, 137, 141, 144, 145, 152]
SEED_11 = {5, 8, 9, 14, 17, 19, 28, 30, 40, 42, 45, 48, 49, 59, 71, 74, 84, 94, 96, 99, 100, 105, 106, 107, 109, 112, 117, 118, 121, 127, 128, 142, 147, 151, 153, 154, 155, 156, 157, 161}

def main():
    out_dir = Path("reports/validation/pass10_sparkle")
    out_dir.mkdir(parents=True, exist_ok=True)
    eng = WatermarkDetectionEngine()
    tpl = load_sparkle_template()  # 108x108 in [0,1]

    with db.get_connection() as conn:
        all_rows = conn.execute("SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()
    by_id = {r["id"]: dict(r) for r in all_rows}

    # --- 2b. Canonical BR position (W-166, H-166) negative distribution (at exact mirror corners TL/TR/BL +-4px) ---
    # Strictly exclude ALL Seed-11 + Seed-23 fresh IDs (use only dev/target assets for calibration)
    calib_ids = [aid for aid in TARGET_15 + DEV_40]
    canon_neg_all = []
    canon_neg_struct = []
    canon_flat = 0
    for aid in calib_ids:
        img = cv2.imread(by_id[aid]["original_path"], cv2.IMREAD_COLOR)
        if img is None:
            continue
        ih, iw = img.shape[:2]
        if ih < 220 or iw < 220:
            continue
        # Canonical offset 58px from edge -> 108x108 box starts at 58px or end-166px
        # Test small +-4px neighborhood around canonical TL, TR, BL offsets!
        offsets = [
            ("Bottom-Left", 58, ih - 166),
            ("Top-Right", iw - 166, 58),
            ("Top-Left", 58, 58),
        ]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        for cname, cx, cy in offsets:
            x1, y1 = max(0, cx - 4), max(0, cy - 4)
            x2, y2 = min(iw, cx + 108 + 4), min(ih, cy + 108 + 4)
            roi = gray[y1:y2, x1:x2]
            nmap = compute_masked_ncc_map(roi, tpl)
            _, mv, _, ml = cv2.minMaxLoc(nmap)
            gx, gy = x1 + int(ml[0]), y1 + int(ml[1])
            patch = img[gy : gy + 108, gx : gx + 108]
            ok, sc, diag = eng.evaluate_patch_gates(patch, "Bottom-Right")  # evaluate with exact same BR masked scorer!
            canon_neg_all.append(sc if ok else 0.0)
            if ok:
                canon_neg_struct.append((sc, aid, cname))
            elif diag.get("reason") == "flat_corner":
                canon_flat += 1

    cn_arr = np.array(canon_neg_all, dtype=np.float32)
    cs_arr = np.array([x[0] for x in canon_neg_struct], dtype=np.float32) if canon_neg_struct else np.array([0.0])
    print("=== 2b. CANONICAL POSITION (+-4px) NEGATIVE DISTRIBUTION (N=165 corners from Target15+Dev40) ===")
    print(f"All canonical negs ({len(cn_arr)})       : min={cn_arr.min():.4f} med={np.median(cn_arr):.4f} P95={np.percentile(cn_arr,95):.4f} P99={np.percentile(cn_arr,99):.4f} max={cn_arr.max():.4f}")
    print(f"Structured negs ({len(canon_neg_struct)}, flat={canon_flat}): min={cs_arr.min():.4f} med={np.median(cs_arr):.4f} P95={np.percentile(cs_arr,95):.4f} max={cs_arr.max():.4f}")
    print("Top 5 canonical structured negatives:", sorted(canon_neg_struct, reverse=True)[:5])

    # Check #18 specifically at canonical position (2586, 1370)
    im18 = cv2.imread(by_id[18]["original_path"], cv2.IMREAD_COLOR)
    h18, w18 = im18.shape[:2]
    g18 = cv2.cvtColor(im18, cv2.COLOR_BGR2GRAY).astype(np.float32)
    rx1, ry1 = w18 - 170, h18 - 170
    nmap18 = compute_masked_ncc_map(g18[ry1:ry1+116, rx1:rx1+116], tpl)
    _, mv18, _, ml18 = cv2.minMaxLoc(nmap18)
    gx18, gy18 = rx1 + int(ml18[0]), ry1 + int(ml18[1])
    ok18, sc18, d18 = eng.evaluate_patch_gates(im18[gy18:gy18+108, gx18:gx18+108], "Bottom-Right")
    print(f"Asset #18 at canonical BR ({gx18},{gy18}): ok={ok18} score={sc18:.4f} diag={d18}")

    # Test canonical threshold = 0.50 (above max structured negative? check cn_arr.max!) vs 0.45 across Target15+Dev40 & 161
    cand_thresh = max(0.48, round(float(cn_arr.max()) + 0.03, 2))
    print(f"Derived canonical prior threshold (max_neg + 0.03, floor 0.48): {cand_thresh:.2f}")

    # --- 3a. ESTIMATE SPARKLE ALPHA MAP FROM UNIFORM DEV/TARGET IMAGES (STRICTLY NO FRESH SET!) ---
    # Pick dev/target hits where 108x108 outer border ring (6px border) has low std < 12.0 and non-white bg (< 215)
    # and high NCC >= 0.80 so alpha estimation is pure & accurate!
    alpha_samples = []
    contributors = []
    for aid in TARGET_15 + DEV_40:
        img = cv2.imread(by_id[aid]["original_path"], cv2.IMREAD_COLOR)
        if img is None:
            continue
        ih, iw = img.shape[:2]
        bx, by = iw - 166, ih - 166
        if bx < 0 or by < 0:
            continue
        patch = img[by : by + 108, bx : bx + 108].astype(np.float32)
        # Check outer 6px frame around the 108x108 box (which is strictly outside the 96x96 padded star!)
        border_px = np.concatenate([
            patch[:5, :, :].reshape(-1, 3),
            patch[-5:, :, :].reshape(-1, 3),
            patch[:, :5, :].reshape(-1, 3),
            patch[:, -5:, :].reshape(-1, 3),
        ], axis=0)
        b_mean = np.mean(border_px, axis=0)  # BGR mean
        b_std = float(np.mean(np.std(border_px, axis=0)))
        if b_std < 8.0 and float(np.mean(b_mean)) < 215.0:
            # Verify star is present at high NCC >= 0.85
            sc_v = eng.score_sparkle_box(img, bx, by, 108, 108, "Bottom-Right")
            if sc_v >= 0.85:
                # I = alpha * 255 + (1 - alpha) * B => alpha = (I - B) / (255 - B)
                denom = np.maximum(20.0, 255.0 - b_mean)
                a_est = np.mean((patch - b_mean[None, None, :]) / denom[None, None, :], axis=2)
                a_est = np.clip(a_est, 0.0, 0.95)
                alpha_samples.append(a_est)
                contributors.append((aid, round(b_std, 2), round(float(np.mean(b_mean)), 1), round(sc_v, 4), round(float(np.max(a_est)), 3)))

    print(f"\n=== 3a. ESTIMATED ALPHA MAP FROM DEV/TARGET IMAGES (N={len(contributors)}) ===")
    for c in contributors:
        print(f"  Contributor ID {c[0]:3d}: border_std={c[1]} border_mean={c[2]} ncc={c[3]} peak_alpha={c[4]}")

    if alpha_samples:
        stack = np.stack(alpha_samples, axis=0)
        alpha_raw = np.median(stack, axis=0)
        # Apply clean 4-way D4 star symmetry to suppress any micro soil grain noise, keep outer 5px zeroed
        alpha_sym = 0.25 * (
            alpha_raw + np.fliplr(alpha_raw) + np.flipud(alpha_raw) + np.fliplr(np.flipud(alpha_raw))
        )
        # Transpose symmetry for 4-pointed star too (symmetric along x=y and x=-y!)
        alpha_sym = 0.5 * (alpha_sym + alpha_sym.T)
        # Zero very faint background noise (below 0.015) outside star footprint
        alpha_clean = np.where(alpha_sym >= 0.015, alpha_sym, 0.0).astype(np.float32)
        # Estimate cross-image RMSE of alpha_clean against individual contributors
        mae_err = float(np.mean(np.abs(stack - alpha_clean[None, :, :])))
        rmse_err = float(np.sqrt(np.mean((stack - alpha_clean[None, :, :]) ** 2)))
        nz = alpha_clean > 0.02
        mae_nz = float(np.mean(np.abs(stack[:, nz] - alpha_clean[nz][None, :])))
        print(f"Alpha map stats: shape={alpha_clean.shape} min={alpha_clean.min():.4f} max={alpha_clean.max():.4f} median_nz={np.median(alpha_clean[nz]):.4f}")
        print(f"Alpha map error vs {len(contributors)} contributors: full MAE={mae_err:.4f} RMSE={rmse_err:.4f} | inside-star MAE={mae_nz:.4f}")

        # Save visual alpha map PNG & normalized float NPY
        np.save("core/assets/gemini_sparkle_alpha.npy", alpha_clean)
        vis = np.clip(alpha_clean * 255.0 / max(0.01, float(alpha_clean.max())), 0, 255).astype(np.uint8)
        vis_color = cv2.applyColorMap(cv2.resize(vis, (432, 432), interpolation=cv2.INTER_NEAREST), cv2.COLORMAP_INFERNO)
        cv2.putText(vis_color, f"Alpha N={len(contributors)} max={alpha_clean.max():.3f} MAE_in={mae_nz:.3f}", (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
        cv2.imwrite(str(out_dir / "estimated_alpha_map.png"), vis_color)
        print(f"Saved alpha map PNG: {out_dir / 'estimated_alpha_map.png'} and core/assets/gemini_sparkle_alpha.npy")

        # --- 3c. VALIDATE ON 10 CONFIRMED SPARKLE-FREE DEV/TARGET IMAGES (temp IDs, temp folder, delete after) ---
        # Confirmed sparkle-free dev/target IDs (0 hits in Pass 8/9 + verified negative): 1, 3, 10, 11, 12, 13, 15, 46, 54, 95
        clean_10 = [1, 3, 10, 11, 12, 13, 15, 46, 54, 95]
        alpha_limit = 0.85
        print(f"\n=== 3c. REVERSE-ALPHA VALIDATION ON 10 CLEAN IMAGES (alpha_safe_limit={alpha_limit}) ===")
        with tempfile.TemporaryDirectory() as tmpd:
            psnrs = []
            max_diffs = []
            mean_diffs = []
            for aid in clean_10:
                orig = cv2.imread(by_id[aid]["original_path"], cv2.IMREAD_COLOR)
                ih, iw = orig.shape[:2]
                bx, by = iw - 166, ih - 166
                # Stamp estimated alpha: I = a*255 + (1-a)*B
                stamped = orig.copy().astype(np.float32)
                a3 = np.repeat(alpha_clean[:, :, None], 3, axis=2)
                roi_orig = orig[by:by+108, bx:bx+108].astype(np.float32)
                stamped_roi = np.clip(a3 * 255.0 + (1.0 - a3) * roi_orig, 0.0, 255.0)
                stamped[by:by+108, bx:bx+108] = stamped_roi
                # Quantize to uint8 as PNG would on disk
                stamped_u8 = stamped.astype(np.uint8)
                # Reverse blend: B = (I - a*255)/(1 - a) with safe alpha <= alpha_limit + smooth outer edge feathering
                roi_s = stamped_u8[by:by+108, bx:bx+108].astype(np.float32)
                safe_a = np.minimum(alpha_clean, alpha_limit)
                a3_safe = np.repeat(safe_a[:, :, None], 3, axis=2)
                rec_roi = np.clip((roi_s - a3_safe * 255.0) / np.maximum(1e-3, 1.0 - a3_safe), 0.0, 255.0)
                # Blend only where alpha > 0.015 (smooth feather on outer fringe 0.015..0.06)
                w_blend = np.clip((alpha_clean - 0.015) / 0.045, 0.0, 1.0)[:, :, None]
                blended_roi = np.clip(w_blend * rec_roi + (1.0 - w_blend) * roi_s, 0.0, 255.0).astype(np.uint8)

                diff = np.abs(blended_roi.astype(np.float32) - roi_orig)
                md = float(np.mean(diff))
                mx = float(np.max(diff))
                mse = float(np.mean(diff ** 2))
                psnr = 10.0 * np.log10((255.0 ** 2) / max(1e-6, mse)) if mse > 0 else 99.9
                mean_diffs.append(md)
                max_diffs.append(mx)
                psnrs.append(psnr)
                print(f"  Clean ID {aid:3d} ({by_id[aid]['filename'][:32]:32s}): max_diff={mx:4.1f} mean_diff={md:.3f} PSNR={psnr:5.2f} dB")
            print(f"10-Image Synthetic Recovery Mean: mean_diff={np.mean(mean_diffs):.3f}, max_diff_worst={max(max_diffs):.1f}, avg_PSNR={np.mean(psnrs):.2f} dB")


if __name__ == "__main__":
    main()
