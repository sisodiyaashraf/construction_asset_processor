import sys
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template, compute_masked_ncc_map

TARGET_15 = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]
DEV_40 = [11, 12, 13, 15, 18, 20, 21, 23, 24, 31, 32, 33, 37, 46, 47, 64, 68, 69, 76, 86, 87, 88, 89, 95, 97, 108, 116, 120, 122, 123, 124, 126, 133, 135, 136, 137, 141, 144, 145, 152]

eng = WatermarkDetectionEngine()
tpl = load_sparkle_template()
with db.get_connection() as conn:
    by_id = {r["id"]: dict(r) for r in conn.execute("SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()}

# Check alpha map contributors across Target15+Dev40 with b_std < 18.0 and b_mean < 215.0
alpha_samples = []
contribs = []
for aid in TARGET_15 + DEV_40:
    img = cv2.imread(by_id[aid]["original_path"], cv2.IMREAD_COLOR)
    if img is None:
        continue
    ih, iw = img.shape[:2]
    bx, by = iw - 166, ih - 166
    patch = img[by:by+108, bx:bx+108].astype(np.float32)
    b_px = np.concatenate([patch[:5,:,:].reshape(-1,3), patch[-5:,:,:].reshape(-1,3), patch[:,:5,:].reshape(-1,3), patch[:,-5:,:].reshape(-1,3)], axis=0)
    b_mean = np.mean(b_px, axis=0)
    b_std = float(np.mean(np.std(b_px, axis=0)))
    sc = eng.score_sparkle_box(img, bx, by, 108, 108, "Bottom-Right")
    if b_std < 18.0 and float(np.mean(b_mean)) < 215.0 and sc >= 0.85:
        denom = np.maximum(20.0, 255.0 - b_mean)
        a_est = np.clip(np.mean((patch - b_mean[None, None, :]) / denom[None, None, :], axis=2), 0.0, 0.95)
        alpha_samples.append(a_est)
        contribs.append((aid, round(b_std, 2), round(float(np.mean(b_mean)), 1), sc, round(float(np.max(a_est)), 3)))

print(f"Contributors (b_std<18, b_mean<215, NCC>=0.85): N={len(contribs)} -> {contribs}")
stack = np.stack(alpha_samples, axis=0)
alpha_raw = np.median(stack, axis=0)
alpha_sym = 0.25 * (alpha_raw + np.fliplr(alpha_raw) + np.flipud(alpha_raw) + np.fliplr(np.flipud(alpha_raw)))
alpha_sym = 0.5 * (alpha_sym + alpha_sym.T)
alpha_clean = np.where(alpha_sym >= 0.015, alpha_sym, 0.0).astype(np.float32)
nz = alpha_clean > 0.02
print(f"Alpha stats N={len(contribs)}: max={alpha_clean.max():.4f} MAE_all={np.mean(np.abs(stack-alpha_clean[None])):.4f} MAE_star={np.mean(np.abs(stack[:,nz]-alpha_clean[nz][None])):.4f}")
np.save("core/assets/gemini_sparkle_alpha.npy", alpha_clean)

# Test 2c: sweep 161 originals using canonical prior threshold = 0.48 (BR +-6px of W-166,H-166 -> >=0.48; elsewhere -> >=0.58/0.55)
p9_hits = {r["asset_id"] for r in db.get_unverified_sparkle_queue()}
new_hits = []
all_p10_hits = []
for aid, r in sorted(by_id.items()):
    img = cv2.imread(r["original_path"], cv2.IMREAD_COLOR)
    if img is None:
        continue
    ih, iw = img.shape[:2]
    # Check canonical BR box +-6px first
    cx, cy = max(0, iw - 166), max(0, ih - 166)
    x1, y1 = max(0, cx - 6), max(0, cy - 6)
    x2, y2 = min(iw, cx + 108 + 6), min(ih, cy + 108 + 6)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    nmap = compute_masked_ncc_map(gray[y1:y2, x1:x2], tpl)
    _, mv, _, ml = cv2.minMaxLoc(nmap)
    gx, gy = x1 + int(ml[0]), y1 + int(ml[1])
    ok_c, sc_c, _ = eng.evaluate_patch_gates(img[gy:gy+108, gx:gx+108], "Bottom-Right")
    if ok_c and sc_c >= 0.48:
        all_p10_hits.append((aid, sc_c, "canonical"))
        if aid not in p9_hits:
            new_hits.append((aid, sc_c, r["filename"]))
    else:
        # Fallback full corner scan with Pass-9 thresholds
        cands, _ = eng.detect_gemini_sparkles(img)
        if cands:
            all_p10_hits.append((aid, cands[0]["ncc_score"], "fallback"))
            if aid not in p9_hits:
                new_hits.append((aid, cands[0]["ncc_score"], r["filename"]))

print(f"\n=== 2c. 161 SWEEP WITH CANONICAL PRIOR (thresh=0.48 vs general 0.58) ===")
print(f"Total Pass 10 hits: {len(all_p10_hits)} (was {len(p9_hits)} in Pass 9)")
print(f"New hits vs Pass 9 ({len(new_hits)}):")
for nh in new_hits:
    print(f"  NEW ID {nh[0]:3d}: NCC={nh[1]:.4f} | {nh[2]}")

# Test reverse alpha blending on TARGET_15 + DEV_40 hits (incl #18, #21, #51, #65, #69)
print("\n=== 3d/3e PREVIEW REVERSE ALPHA BLENDING ON TARGET_15 + DEV_40 HITS ===")
alpha_limit = 0.85
safe_a = np.minimum(alpha_clean, alpha_limit)
a3 = np.repeat(safe_a[:, :, None], 3, axis=2)
w_blend = np.clip((alpha_clean - 0.015) / 0.045, 0.0, 1.0)[:, :, None]

method_counts = {"reverse_alpha": 0, "telea_fallback": 0, "reverted": 0}
for aid, sc_v, src in all_p10_hits:
    if aid not in (TARGET_15 + DEV_40):
        continue
    img = cv2.imread(by_id[aid]["original_path"], cv2.IMREAD_COLOR)
    ih, iw = img.shape[:2]
    cx, cy = max(0, iw - 166), max(0, ih - 166)
    x1, y1 = max(0, cx - 6), max(0, cy - 6)
    x2, y2 = min(iw, cx + 108 + 6), min(ih, cy + 108 + 6)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    if src == "canonical":
        nmap = compute_masked_ncc_map(gray[y1:y2, x1:x2], tpl)
        _, _, _, ml = cv2.minMaxLoc(nmap)
        bx, by = x1 + int(ml[0]), y1 + int(ml[1])
    else:
        cands, _ = eng.detect_gemini_sparkles(img)
        bx, by = cands[0]["x"], cands[0]["y"]

    roi_i = img[by:by+108, bx:bx+108].astype(np.float32)
    rec = np.clip((roi_i - a3 * 255.0) / np.maximum(1e-3, 1.0 - a3), 0.0, 255.0)
    rev_img = img.copy()
    rev_img[by:by+108, bx:bx+108] = np.clip(w_blend * rec + (1.0 - w_blend) * roi_i, 0.0, 255.0).astype(np.uint8)
    s_rev = eng.score_sparkle_box(rev_img, bx, by, 108, 108, "Bottom-Right")
    drop_rev = (sc_v - max(0.0, s_rev)) / max(1e-5, sc_v) * 100.0
    if drop_rev >= 50.0:
        method = "reverse_alpha"
        s_fin, d_fin = s_rev, drop_rev
    else:
        mask = eng.get_sparkle_inpaint_mask(img.shape[:2], bx, by, 108, 108, dilate_px=3)
        tel_img = cv2.inpaint(img, mask, 5, cv2.INPAINT_TELEA)
        s_tel = eng.score_sparkle_box(tel_img, bx, by, 108, 108, "Bottom-Right")
        drop_tel = (sc_v - max(0.0, s_tel)) / max(1e-5, sc_v) * 100.0
        if drop_tel >= 50.0:
            method = "telea_fallback"
            s_fin, d_fin = s_tel, drop_tel
        else:
            method = "reverted"
            s_fin, d_fin = s_rev, drop_rev
    method_counts[method] += 1
    if aid in (18, 21, 26, 27, 29, 31, 51, 52, 53, 65, 69, 76, 135, 144, 159) or method != "reverse_alpha":
        print(f"  ID {aid:3d} ({src}): {sc_v:.4f} -> {s_fin:.4f} (drop {d_fin:5.1f}%) | method={method}")

print("Method counts across Target15+Dev40 hits:", method_counts)
