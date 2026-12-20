import json
import sys
from pathlib import Path
import cv2
import numpy as np

sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template, load_sparkle_alpha_map

snap = json.load(open("reports/validation/config_snapshot_pre_fresh_test_v4.json"))
t15 = set(snap["dataset_splits"]["target_15_ids"])
d40 = set(snap["dataset_splits"]["pass_5_holdout_40_ids"])
s11 = set(snap["dataset_splits"]["seed_11_CONTAMINATED_DO_NOT_USE"])
s23 = set(snap["dataset_splits"]["seed_23_fresh_untouched_ids_FROZEN_DO_NOT_RUN"])
dev55 = sorted(t15 | d40)

print("=== 1. DB CHECK OF 1856x2304 & ALL RESOLUTION COUNTS (METADATA ONLY) ===")
with db.get_connection() as conn:
    rows = conn.execute("SELECT id, filename, width, height FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()
from collections import Counter
print("All 161 resolutions:", Counter((r["width"], r["height"]) for r in rows))
for r in rows:
    if (r["width"], r["height"]) == (1856, 2304):
        grp = "SEED11" if r["id"] in s11 else ("SEED23" if r["id"] in s23 else ("DEV55" if r["id"] in dev55 else "OTHER_NONFRESH"))
        print(f"  1856x2304: ID {r['id']} ({grp}) | {r['filename']}")

print("\n=== 2. PASS 10 CLASSIFICATION OF GENUINE SCENES IN 55 ===")
p10_all = {r["asset_id"]: r for r in json.load(open("reports/validation/pass10_results_15.json")) + json.load(open("reports/validation/pass10_results_40_dev.json"))}
for aid in (31, 116, 120, 122, 133, 135, 136, 137):
    cm = p10_all[aid]["step_results"]["classification"]["metadata"]
    print(f"  ID {aid:3d}: verdict={p10_all[aid]['verdict']:14s} cat={cm['category']:12s} comp={cm['composition_type']:16s} scores={cm['scores']}")

print("\n=== 3. SAVE 6x BEFORE/AFTER CROPS FOR #51 & #21 (120x120 ROI) ===")
out_dir = Path("reports/validation/pass11_sparkle")
out_dir.mkdir(parents=True, exist_ok=True)
for aid in (51, 21, 18):
    a = db.get_asset(aid)
    orig = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    rec = p10_all[aid]
    wm = rec["step_results"]["watermark_cleanup"]["metadata"]
    cleaned = cv2.imread(wm["inpaint_path"], cv2.IMREAD_COLOR)
    c = wm["candidates"][0]
    bx, by, bw, bh = int(c["x"]), int(c["y"]), int(c["width"]), int(c["height"])
    cx, cy = bx + bw // 2, by + bh // 2
    x1, y1 = max(0, cx - 60), max(0, cy - 60)
    x2, y2 = min(orig.shape[1], x1 + 120), min(orig.shape[0], y1 + 120)
    cb = orig[y1:y2, x1:x2]
    ca = cleaned[y1:y2, x1:x2]
    diff_amp = np.clip(np.abs(cb.astype(np.int16) - ca.astype(np.int16)) * 4, 0, 255).astype(np.uint8)
    cb6 = cv2.resize(cb, (cb.shape[1]*6, cb.shape[0]*6), interpolation=cv2.INTER_NEAREST)
    ca6 = cv2.resize(ca, (ca.shape[1]*6, ca.shape[0]*6), interpolation=cv2.INTER_NEAREST)
    da6 = cv2.resize(diff_amp, (diff_amp.shape[1]*6, diff_amp.shape[0]*6), interpolation=cv2.INTER_NEAREST)
    sep = np.zeros((cb6.shape[0], 6, 3), dtype=np.uint8); sep[:, :] = [0, 165, 255]
    comb = np.hstack([cb6, sep, ca6, sep, da6])
    cv2.imwrite(str(out_dir / f"id_{aid}_pass10_6x_before_after_diff.png"), comb)
    print(f"Saved 6x crop for ID {aid}: {out_dir / f'id_{aid}_pass10_6x_before_after_diff.png'}")

print("\n=== 4. DEV/NON-FRESH SPARKLE POSITIONS & STAR PIXEL DIAMETERS ACROSS RESOLUTIONS ===")
# Include OTHER_NONFRESH for 5856x704 and 2816x1536 ONLY (strictly skip s11 & s23!)
eng = WatermarkDetectionEngine()
tpl = load_sparkle_template()
for r in rows:
    aid = r["id"]
    if aid in s11 or aid in s23:
        continue
    if aid not in dev55 and (r["width"], r["height"]) not in ((5856, 704), (2816, 1536), (1856, 2304)):
        continue
    a = db.get_asset(aid)
    p = Path(a["original_path"])
    img = cv2.imread(str(p), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    # Check canonical BR region score (W-166, H-166 +- 20px)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    cands, _, _, _ = eng.detect_watermarks(p, include_generic=False)
    for c in cands:
        if not c.get("is_sparkle"):
            continue
        bx, by, bw, bh = int(c["x"]), int(c["y"]), int(c["width"]), int(c["height"])
        patch = gray[by:by+bh, bx:bx+bw]
        bg_vals = patch[tpl < 0.03]
        b_mean, b_std = float(np.mean(bg_vals)), float(np.std(bg_vals))
        core_vals = patch[tpl > 0.65]
        c_mean = float(np.mean(core_vals))
        # Estimate physical star diameter above half-max elevation in the 108x108 patch
        diff_from_bg = patch - b_mean
        peak = float(np.percentile(diff_from_bg[tpl > 0.5], 90)) if np.any(tpl > 0.5) else 0.0
        half_mask = (diff_from_bg > 0.25 * max(10.0, peak)) & (tpl > 0.02)
        ys, xs = np.where(half_mask)
        sw = int(xs.max() - xs.min() + 1) if xs.size else 0
        sh = int(ys.max() - ys.min() + 1) if ys.size else 0
        from_r = w - bx - bw
        from_b = h - by - bh
        if b_std < 18.0 or (w, h) != (2752, 1536):
            grp = "DEV55" if aid in dev55 else "OTHER"
            print(f"  {grp:5s} ID {aid:3d} | {w}x{h} | ({bx},{by}) fr=({w-bx}->{from_r}, {h-by}->{from_b}) | "
                  f"ncc={c['ncc_score']:.4f} | bg={b_mean:5.1f}+-{b_std:4.1f} | core={c_mean:5.1f} | est_star_span={sw}x{sh}px")
