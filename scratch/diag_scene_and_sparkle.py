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

print("=== 1. RESOLUTION GROUPS AMONG NON-SEED11/NON-SEED23 IN DB ===")
with db.get_connection() as conn:
    rows = conn.execute("SELECT id, filename, width, height, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()
for r in rows:
    aid = r["id"]
    if aid in s11 or aid in s23:
        continue
    if (r["width"], r["height"]) in ((1856, 2304), (5856, 704)) or aid in dev55:
        if (r["width"], r["height"]) != (2752, 1536) or aid in (133, 135, 116, 120, 122, 126, 136, 137):
            tag = "DEV55" if aid in dev55 else "OTHER_NONFRESH"
            print(f"{tag:14s} ID {aid:3d} | {r['width']}x{r['height']} | {r['filename']}")

print("\n=== 2. #51 and #21 OUTSIDE-STAR PIXEL DIFFS IN 120x120 BOX ===")
tpl = load_sparkle_template()
star_mask_108 = (tpl > 0.08)
for aid, fname in [(51, "pass10"), (21, "pass10"), (18, "pass10")]:
    a = db.get_asset(aid)
    orig = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    p10 = json.load(open("reports/validation/pass10_results_15.json" if aid in t15 else "reports/validation/pass10_results_40_dev.json"))
    rec = [x for x in p10 if x["asset_id"] == aid][0]
    wm = rec["step_results"]["watermark_cleanup"]
    out_p = wm["metadata"]["inpaint_path"]
    cleaned = cv2.imread(out_p, cv2.IMREAD_COLOR)
    cand = wm["metadata"]["candidates"][0]
    bx, by, bw, bh = int(cand["x"]), int(cand["y"]), int(cand["width"]), int(cand["height"])
    # 120x120 box centered on (bx,by,bw,bh)
    cx, cy = bx + bw // 2, by + bh // 2
    x1, y1 = max(0, cx - 60), max(0, cy - 60)
    x2, y2 = min(orig.shape[1], x1 + 120), min(orig.shape[0], y1 + 120)
    box_diff = np.abs(orig[y1:y2, x1:x2].astype(np.int16) - cleaned[y1:y2, x1:x2].astype(np.int16))
    # Build tight star mask inside 120x120 box
    full_star = np.zeros(orig.shape[:2], dtype=bool)
    full_star[by:by+bh, bx:bx+bw] = star_mask_108
    outside_in_120 = ~full_star[y1:y2, x1:x2]
    diff_out_120 = box_diff[outside_in_120]
    nonzero_out_120 = int(np.count_nonzero(np.max(box_diff, axis=2)[outside_in_120]))
    print(f"ID {aid}: box=({bx},{by},{bw}x{bh}), 120x120=({x1},{y1})-({x2},{y2}) | "
          f"max_diff_outside_star_in_120={int(np.max(diff_out_120))}, mean={float(np.mean(diff_out_120)):.4f}, "
          f"changed_px_outside_star_in_120={nonzero_out_120}")

print("\n=== 3. SCENE FEATURE SIGNALS ACROSS ALL 55 DEV/TARGETS ===")
for aid in dev55:
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
    edges = cv2.Canny(gray.astype(np.uint8), 50, 150)

    # Border frame stats
    top_strip = img[:max(10, int(h*0.08)), :, :].astype(np.float32)
    bot_strip = img[h - max(10, int(h*0.08)):, :, :].astype(np.float32)
    brd_top = gray[:12, :]
    brd_bot = gray[h-12:, :]
    brd_l = gray[:, :12]
    brd_r = gray[:, w-12:]
    brd_all = np.concatenate([brd_top.ravel(), brd_bot.ravel(), brd_l.ravel(), brd_r.ravel()])
    flat_brd_frac = float(np.mean(brd_all > 240))
    brd_std = float(np.std(brd_all))

    # Quadrant content (non-white non-flat pixels) & edge uniformity
    # Check per-quadrant edge density and gradient energy
    my, mx = h // 2, w // 2
    qs = [edges[:my, mx:], edges[:my, :mx], edges[my:, :mx], edges[my:, mx:]]
    q_edges = [float(np.mean(q > 0)) for q in qs]
    q_unif = min(q_edges) / max(1e-5, max(q_edges))

    # Top-vs-Bottom color/brightness asymmetry (sky vs ground layout)
    top_rgb_mean = np.mean(top_strip, axis=(0, 1))
    bot_rgb_mean = np.mean(bot_strip, axis=(0, 1))
    tb_color_diff = float(np.linalg.norm(top_rgb_mean - bot_rgb_mean))
    # Horizontal continuity across ground band (y in 0.72..0.92): divide into 4 vertical slices, check non-white & std
    gband = gray[int(h*0.75):int(h*0.92), :]
    slices_nw = [float(np.mean(gband[:, i*(w//4):(i+1)*(w//4)] < 238)) for i in range(4)]
    ground_cont = min(slices_nw)

    # Checkerboard periodicity check along top+left+right border: autocorrelation at shifts 16..48
    # Actually simplest checkerboard test: fraction of pixels in top 8% whose local 24x24 neighborhood is bimodal gray+white/neutral (S < 15)
    top_sat_mean = float(np.mean(hsv[:int(h*0.25), :, 1]))
    top_edges = float(np.mean(edges[:int(h*0.18), :] > 0))
    # Check 2D periodicity peak in 128x128 top-left corner FFT or autocorr
    patch_tl = gray[16:144, 16:144]
    patch_tl_z = patch_tl - np.mean(patch_tl)
    denom_tl = float(np.sum(patch_tl_z**2))
    ac_vals = []
    if denom_tl > 1e-3:
        for d in (12, 16, 20, 24, 28, 32, 36, 40, 48, 56, 64):
            a1 = patch_tl_z[:-d, :] * patch_tl_z[d:, :]
            ac_vals.append(float(np.sum(a1) / denom_tl))
    max_ac = max(ac_vals) if ac_vals else 0.0

    # Pure white horizontal gutter fraction (rows with >92% pixels > 242)
    white_rows = int(np.sum(np.mean(gray > 242, axis=1) > 0.92))
    white_row_ratio = white_rows / float(h)

    if tb_color_diff > 35 or aid in (3, 7, 20, 21, 23, 26, 27, 29, 31, 32, 33, 37, 46, 51, 54, 86, 89, 116, 120, 122, 126, 133, 135, 136, 137, 141):
        print(f"ID {aid:3d} | brd_std={brd_std:5.1f} flatW={flat_brd_frac:.2f} w_rows={white_row_ratio:.2f} | "
              f"tb_diff={tb_color_diff:5.1f} grnd_cont={ground_cont:.2f} q_unif={q_unif:.2f} | "
              f"topS={top_sat_mean:4.1f} topE={top_edges:.3f} ac={max_ac:.2f} | {a['filename'][:38]}")
