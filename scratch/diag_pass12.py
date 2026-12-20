import json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine

snap = json.load(open("reports/validation/config_snapshot_pre_eval_v5.json"))
t15 = set(snap["dataset_splits"]["target_15_ids"])
d40 = set(snap["dataset_splits"]["pass_5_holdout_40_ids"])
s11 = set(snap["dataset_splits"]["seed_11_CONTAMINATED_DO_NOT_USE"])
s23 = set(snap["dataset_splits"]["seed_23_fresh_untouched_ids_FROZEN_DO_NOT_RUN"])
dev55 = sorted(t15 | d40)

eng = CollectionSplitterEngine()

print("=== 1. SPLITTER SIGNALS FOR #26, #27, #65 vs REAL SPRITE SHEETS (#2, #7, #51) & COLLECTIONS (#11, #52, #53) ===")
for aid in (26, 27, 65, 2, 7, 51, 11, 52, 53):
    a = db.get_asset(aid)
    p = a["original_path"]
    comp, regs, expl, meth = eng.analyze_composition(p)
    img = cv2.imread(p)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    ws = [r["width"] for r in regs]
    hs = [r["height"] for r in regs]
    cv_w = float(np.std(ws) / max(1.0, np.mean(ws))) if ws else 0.0
    cv_h = float(np.std(hs) / max(1.0, np.mean(hs))) if hs else 0.0
    areas = [r["width"] * r["height"] for r in regs]
    cv_a = float(np.std(areas) / max(1.0, np.mean(areas))) if areas else 0.0
    # Compute pairwise normalized cross-correlation (resized to 32x32) between detected regions!
    patches = []
    for r in regs:
        cr = gray[r["y"]:r["y"]+r["height"], r["x"]:r["x"]+r["width"]]
        if cr.size > 0:
            v = cv2.resize(cr, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
            v -= np.mean(v)
            n = np.linalg.norm(v)
            if n > 1e-3:
                patches.append(v / n)
    sims = []
    for i in range(len(patches)):
        for j in range(i + 1, min(len(patches), i + 6)):
            sims.append(float(np.dot(patches[i], patches[j])))
    mean_sim = float(np.mean(sims)) if sims else 0.0
    max_sim = float(np.max(sims)) if sims else 0.0
    print(f"ID {aid:3d} ({a['filename'][:34]:34s}): eng_comp='{comp}' count={len(regs):2d} | "
          f"cv_w={cv_w:.3f} cv_h={cv_h:.3f} cv_area={cv_a:.3f} | adj_sim mean={mean_sim:.3f} max={max_sim:.3f} | {expl}")

print("\n=== 2. #51 SMALL FRAME GRID ANALYSIS (+ #2, #7, #11, #26, #27, #46, #52, #65) ===")
for aid in (51, 2, 7, 11, 26, 27, 29, 46, 52, 53, 55, 65):
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"])
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # Use adaptive / white-inv threshold on white bg
    _, th = cv2.threshold(gray, 240, 255, cv2.THRESH_BINARY_INV)
    ncc, _, st, cen = cv2.connectedComponentsWithStats(th)
    frames = []
    for k in range(1, ncc):
        x, y, cw, ch, ca = int(st[k, 0]), int(st[k, 1]), int(st[k, 2]), int(st[k, 3]), int(st[k, 4])
        # Ignore wide text banners or tiny specks; capture sprites in 0.002..0.05 area
        if (w * h * 0.0018) <= ca <= (w * h * 0.05) and cw >= 40 and ch >= 40 and (cw / max(1, ch)) < 3.0:
            frames.append((x, y, cw, ch, float(cen[k][0]), float(cen[k][1])))
    if frames:
        fws = [f[2] for f in frames]
        fhs = [f[3] for f in frames]
        # cluster y centers into rows (gap > median_h * 0.4)
        ys = sorted(f[5] for f in frames)
        rows_y = [[ys[0]]]
        med_h = float(np.median(fhs))
        for yv in ys[1:]:
            if yv - rows_y[-1][-1] > med_h * 0.45:
                rows_y.append([yv])
            else:
                rows_y[-1].append(yv)
        row_counts = [len(rc) for rc in rows_y]
        # Pairwise normalized patch similarity among frames
        ps = []
        for x, y, cw, ch, _, _ in frames:
            v = cv2.resize(gray[y:y+ch, x:x+cw], (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
            v -= np.mean(v); n = np.linalg.norm(v)
            if n > 1e-3: ps.append(v / n)
        adj_s = [float(np.dot(ps[i], ps[j])) for i in range(len(ps)) for j in range(i+1, min(len(ps), i+4))]
        print(f"ID {aid:3d}: small_frames={len(frames):2d} | cv_w={np.std(fws)/np.mean(fws):.3f} cv_h={np.std(fhs)/np.mean(fhs):.3f} "
              f"| rows={len(rows_y)} counts={row_counts} | sim_mean={np.mean(adj_s) if adj_s else 0:.3f}")

print("\n=== 3. FAKE CHECKERBOARD DETECTOR ACROSS ALL NON-FRESH CATALOG IMAGES (NO SEED 11 / 23) ===")
with db.get_connection() as conn:
    all_rows = conn.execute("SELECT id, filename, width, height, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()

def detect_checkerboard(img_bgr):
    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    hsv = cv2.cvtColor(img_bgr[:, :, :3], cv2.COLOR_BGR2HSV).astype(np.float32)
    # Sample multiple patches near borders & edges: TL, TR, BL, BR (away from sparkle 166px), top-mid, bottom-mid
    probes = [
        ("TL", 8, 8),
        ("TM", max(8, w // 2 - 64), 8),
        ("TR", max(8, w - 136), 8),
        ("BL", 8, max(8, h - 136)),
        ("BM", max(8, w // 2 - 64), max(8, h - 136)),
    ]
    hit_info = []
    for pname, px, py in probes:
        cg = gray[py:min(h, py+128), px:min(w, px+128)]
        cs = hsv[py:min(h, py+128), px:min(w, px+128), 1]
        if cg.shape[0] < 64 or cg.shape[1] < 64:
            continue
        neutral_frac = float(np.mean(cs < 22.0))
        std_val = float(np.std(cg))
        # Check for periodic alternating gray/white square peaks via autocorrelation at lag d AND anti-correlation at d//2!
        cg_z = cg - np.mean(cg)
        den = float(np.sum(cg_z ** 2))
        best_score, best_d = 0.0, 0
        if den > 1e-2 and std_val >= 8.0 and neutral_frac >= 0.65:
            for d in range(16, 68, 2):  # full 2-square period (square width = d/2 = 8..34 px)
                half = d // 2
                if d < cg.shape[0] - 4 and d < cg.shape[1] - 4:
                    ac_full = min(
                        float(np.sum(cg_z[:-d, :] * cg_z[d:, :]) / den),
                        float(np.sum(cg_z[:, :-d] * cg_z[:, d:]) / den),
                    )
                    ac_half = max(
                        float(np.sum(cg_z[:-half, :] * cg_z[half:, :]) / den),
                        float(np.sum(cg_z[:, :-half] * cg_z[:, half:]) / den),
                    )
                    # True square checkerboard has strong POSITIVE correlation at period d and NEGATIVE correlation at d/2!
                    cb_sc = ac_full - ac_half
                    if cb_sc > best_score and ac_full > 0.35 and ac_half < -0.15:
                        best_score, best_d = cb_sc, d
        if best_score >= 0.70:
            hit_info.append((pname, round(best_score, 3), best_d, round(neutral_frac, 2)))
    return len(hit_info) >= 2, hit_info

for r in all_rows:
    aid = r["id"]
    if aid in s11 or aid in s23:
        continue
    img = cv2.imread(r["original_path"], cv2.IMREAD_UNCHANGED)
    if img is None:
        continue
    is_cb, hits = detect_checkerboard(img)
    if is_cb or aid in (3, 20, 23, 37, 54, 86, 141):
        grp = "T15" if aid in t15 else ("D40" if aid in d40 else "NF")
        print(f"  {grp:3s} ID {aid:3d} ({r['width']}x{r['height']}) cb={str(is_cb):5s} hits={len(hits)} {hits[:3]} | {r['filename']}")
