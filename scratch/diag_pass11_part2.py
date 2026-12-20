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
dev55 = sorted(t15 | d40)

print("=== 1. BORDER / SCENE CANDIDATES IN 55 NON-FRESH IMAGES ===")
for aid in dev55:
    a = db.get_asset(aid)
    p = Path(a["original_path"])
    img = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY) if len(img.shape) >= 3 else img
    top, bot, left, right = gray[:10, :], gray[h-10:, :], gray[:, :10], gray[:, w-10:]
    bp = np.concatenate([top.ravel(), bot.ravel(), left.ravel(), right.ravel()])
    b_std, b_mean = float(np.std(bp)), float(np.mean(bp))
    # check white fraction of entire image & border
    white_img = float(np.mean(gray > 240))
    white_border = float(np.mean(bp > 240))
    if b_std > 5.0 or white_border < 0.85 or aid in (3, 26, 27, 29, 32, 33, 37, 46, 51, 86, 89, 120, 141):
        print(f"ID {aid:3d} | {w}x{h} | b_mean={b_mean:5.1f} b_std={b_std:5.2f} w_brd={white_border:.2f} w_img={white_img:.2f} | {a['filename']}")

print("\n=== 2. #51 SPRITE SIGNALS ===")
a51 = db.get_asset(51)
img51 = cv2.imread(a51["original_path"], cv2.IMREAD_UNCHANGED)
g51 = cv2.cvtColor(img51[:, :, :3], cv2.COLOR_BGR2GRAY)
h51, w51 = g51.shape
_, th51 = cv2.threshold(g51, 240, 255, cv2.THRESH_BINARY_INV)
n51, _, st51, _ = cv2.connectedComponentsWithStats(th51)
big51 = sum(1 for k in range(1, n51) if st51[k, cv2.CC_STAT_AREA] > w51*h51*0.015)
small51 = sum(1 for k in range(1, n51) if st51[k, cv2.CC_STAT_AREA] > w51*h51*0.003)
rsum51 = np.sum(th51 > 0, axis=1)
act51 = rsum51 > (w51 * 0.02)
rb51, inb = 0, False
for v in act51:
    if v and not inb: rb51 += 1; inb = True
    elif not v: inb = False
print(f"#51: big_comps(>1.5%)={big51}, small_frames(>0.3%)={small51}, row_bands={rb51}")

print("\n=== 3. ALL SPARKLE HITS IN 55 DEV/TARGETS BY RESOLUTION & BACKDROP STD ===")
eng = WatermarkDetectionEngine()
tpl = load_sparkle_template()
for aid in dev55:
    a = db.get_asset(aid)
    p = Path(a["original_path"])
    img = cv2.imread(str(p), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    cands, _, _, _ = eng.detect_watermarks(p, include_generic=False)
    for c in cands:
        if not c.get("is_sparkle"):
            continue
        bx, by, bw, bh = int(c["x"]), int(c["y"]), int(c["width"]), int(c["height"])
        # Measure background pixels outside star core inside 108x108
        patch = img[by:by+bh, bx:bx+bw].astype(np.float32)
        bg_mask = tpl < 0.03
        b_vals = cv2.cvtColor(patch.astype(np.uint8), cv2.COLOR_BGR2GRAY)[bg_mask]
        b_std = float(np.std(b_vals))
        b_mean = float(np.mean(b_vals))
        split_grp = "T15" if aid in t15 else "D40"
        print(f"{split_grp} ID {aid:3d} | {w}x{h} | ({bx},{by}) {bw}x{bh} {c['corner']} | ncc={c['ncc_score']:.4f} | bg_mean={b_mean:5.1f} bg_std={b_std:5.2f} | {c['position_prior']}")
