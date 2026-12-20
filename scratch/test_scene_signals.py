import json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, ".")
from core.database import db

snap = json.load(open("reports/validation/config_snapshot_pre_fresh_test_v4.json"))
dev55 = sorted(set(snap["dataset_splits"]["target_15_ids"]) | set(snap["dataset_splits"]["pass_5_holdout_40_ids"]))

def analyze_scene_signals(img_bgr: np.ndarray) -> dict:
    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    hsv = cv2.cvtColor(img_bgr[:, :, :3], cv2.COLOR_BGR2HSV).astype(np.float32)

    # 1. Border check (12px outer frame)
    bp = np.concatenate([gray[:12, :].ravel(), gray[h-12:, :].ravel(), gray[:, :12].ravel(), gray[:, w-12:].ravel()])
    brd_std = float(np.std(bp))
    brd_mean = float(np.mean(bp))
    flat_white_brd = float(np.mean(bp > 240.0))

    # White horizontal gutters (>92% white pixels per row)
    white_row_ratio = float(np.mean(np.mean(gray > 242.0, axis=1) > 0.92))

    # 2. Fake checkerboard detector: look at 80x80 strips along top-left, top-right, bottom-left corners
    # In fake transparent checkerboards, a high fraction of pixels are neutral gray/white (S < 18) AND
    # have periodic step autocorrelation at typical tile periods 16..48 px
    corners = [
        (gray[8:136, 8:136], hsv[8:136, 8:136, 1]),
        (gray[8:136, max(8, w-136):w-8], hsv[8:136, max(8, w-136):w-8, 1]),
        (gray[max(8, h-136):h-8, 8:136], hsv[max(8, h-136):h-8, 8:136, 1]),
    ]
    checker_hits = 0
    for cg, cs in corners:
        if cg.shape[0] < 80 or cg.shape[1] < 80:
            continue
        neutral_frac = float(np.mean(cs < 18.0))
        cg_z = cg - np.mean(cg)
        den = float(np.sum(cg_z**2))
        max_ac = 0.0
        if den > 1e-2:
            # Check vertical and horizontal periods typical of fake checkerboard squares
            for d in range(14, 52, 2):
                if d < cg.shape[0] - 4 and d < cg.shape[1] - 4:
                    ac_y = float(np.sum(cg_z[:-d, :] * cg_z[d:, :]) / den)
                    ac_x = float(np.sum(cg_z[:, :-d] * cg_z[:, d:]) / den)
                    max_ac = max(max_ac, min(ac_y, ac_x))
        if neutral_frac > 0.80 and max_ac > 0.55 and float(np.std(cg)) > 10.0:
            checker_hits += 1
    is_checkerboard = checker_hits >= 2

    # 3. Four quadrants non-white & non-flat fill
    my, mx = h // 2, w // 2
    q_boxes = [(0, my, mx, w), (0, my, 0, mx), (my, h, 0, mx), (my, h, mx, w)]
    q_white_fracs = []
    q_stds = []
    for y1, y2, x1, x2 in q_boxes:
        qg = gray[y1:y2, x1:x2]
        q_white_fracs.append(float(np.mean(qg > 242.0)))
        q_stds.append(float(np.std(qg)))
    max_q_white = max(q_white_fracs)
    min_q_std = min(q_stds)

    # 4. Continuous ground/sky layout: top 12% vs bottom 12% RGB shift, top chromatic sky, continuous bottom ground
    th_top = max(12, int(h * 0.12))
    th_bot = max(12, int(h * 0.12))
    top_bgr = np.mean(img_bgr[:th_top, :, :3].astype(np.float32), axis=(0, 1))
    bot_bgr = np.mean(img_bgr[h - th_bot:, :, :3].astype(np.float32), axis=(0, 1))
    tb_color_diff = float(np.linalg.norm(top_bgr - bot_bgr))
    top_sat = float(np.mean(hsv[:int(h * 0.20), :, 1]))
    gband = gray[int(h * 0.72):int(h * 0.92), :]
    ground_slices = [float(np.mean(gband[:, i*(w//4):(i+1)*(w//4)] < 238.0)) for i in range(4)]
    ground_cont = min(ground_slices)

    is_full_frame_scene = (
        not is_checkerboard
        and flat_white_brd < 0.15
        and brd_std >= 20.0
        and white_row_ratio < 0.03
        and max_q_white < 0.40
        and min_q_std >= 8.0
        and tb_color_diff >= 95.0
        and ground_cont >= 0.85
        and top_sat >= 50.0
    )
    return {
        "full_frame_scene": is_full_frame_scene,
        "is_checker": is_checkerboard,
        "chk_hits": checker_hits,
        "brd_std": round(brd_std, 1),
        "flatW": round(flat_white_brd, 2),
        "w_rows": round(white_row_ratio, 2),
        "max_qW": round(max_q_white, 2),
        "min_qStd": round(min_q_std, 1),
        "tb_diff": round(tb_color_diff, 1),
        "grnd": round(ground_cont, 2),
        "topS": round(top_sat, 1),
    }

scenes, nons = [], []
for aid in dev55:
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_UNCHANGED)
    s = analyze_scene_signals(img)
    if s["full_frame_scene"]:
        scenes.append((aid, a["filename"], s))
    elif aid in (2, 3, 11, 20, 23, 26, 27, 29, 32, 33, 37, 46, 51, 52, 53, 54, 55, 86, 126, 141):
        nons.append((aid, a["filename"], s))

print(f"=== DETECTED FULL-FRAME SCENES ({len(scenes)} / 55) ===")
for aid, fn, s in scenes:
    print(f"  ID {aid:3d} | {fn:44s} | {s}")

print(f"\n=== KEY NON-SCENE COLLECTIONS/SPRITES/CHECKERBOARDS ===")
for aid, fn, s in nons:
    print(f"  ID {aid:3d} | {fn:44s} | {s}")
