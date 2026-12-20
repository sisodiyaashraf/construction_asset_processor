import json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine

snap = json.load(open("reports/validation/config_snapshot_pre_eval_v5.json"))
t15 = set(snap["dataset_splits"]["target_15_ids"])
d40 = set(snap["dataset_splits"]["pass_5_holdout_40_ids"])
dev55 = sorted(t15 | d40)

def detect_checkerboard_v3(img_bgr):
    h, w = img_bgr.shape[:2]
    bgr = img_bgr[:, :, :3]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sat = (np.max(bgr, axis=2).astype(np.float32) - np.min(bgr, axis=2).astype(np.float32))
    probes = [
        ("TL", 4, 4, 180, 180),
        ("TR", max(4, w - 184), 4, 180, 180),
        ("BL", 4, max(4, h - 184), 180, 180),
        ("TM", max(4, w // 2 - 140), 4, 280, 110),
        ("BM", max(4, w // 2 - 140), max(4, h - 114), 280, 110),
        ("ML", 4, max(4, h // 2 - 140), 110, 280),
        ("MR", max(4, w - 114), max(4, h // 2 - 140), 110, 280),
        ("B_right", max(4, w - 500), max(4, h - 114), 300, 110),
    ]
    hits = []
    tones = []
    for pname, px, py, pw, ph in probes:
        cg = gray[py:min(h, py+ph), px:min(w, px+pw)]
        cs = sat[py:min(h, py+ph), px:min(w, px+pw)]
        if cg.shape[0] < 60 or cg.shape[1] < 60:
            continue
        neutral_frac = float(np.mean(cs < 24.0))
        if neutral_frac < 0.65 or float(np.std(cg)) < 8.0:
            continue
        cg_z = cg - np.mean(cg)
        den = float(np.sum(cg_z ** 2))
        if den < 1e-2:
            continue
        max_dx = min(116, cg.shape[1] - 8)
        max_dy = min(116, cg.shape[0] - 8)
        best_sc, best_d = 0.0, 0
        for d in range(16, max(max_dx, max_dy), 2):
            half = d // 2
            ac_x_f = float(np.sum(cg_z[:, :-d] * cg_z[:, d:]) / den) if d < max_dx else -1.0
            ac_x_h = float(np.sum(cg_z[:, :-half] * cg_z[:, half:]) / den) if half < max_dx else 1.0
            ac_y_f = float(np.sum(cg_z[:-d, :] * cg_z[d:, :]) / den) if d < max_dy else -1.0
            ac_y_h = float(np.sum(cg_z[:-half, :] * cg_z[half:, :]) / den) if half < max_dy else 1.0
            # Require periodic square wave along at least one full axis + orthogonal half check
            sc_x = (ac_x_f - ac_x_h) if (d < max_dx and ac_x_f > 0.40 and ac_x_h < -0.20) else 0.0
            sc_y = (ac_y_f - ac_y_h) if (d < max_dy and ac_y_f > 0.40 and ac_y_h < -0.20) else 0.0
            if d < max_dx and d < max_dy:
                sc = min(sc_x, sc_y)
            else:
                sc = max(sc_x, sc_y)
            if sc > best_sc:
                best_sc, best_d = sc, d
        if best_sc >= 0.70:
            neu_vals = cg[cs < 24.0]
            tones.append((float(np.percentile(neu_vals, 25)), float(np.percentile(neu_vals, 75))))
            hits.append((pname, round(best_sc, 3), best_d, round(neutral_frac, 2)))
    return len(hits) >= 2, hits, tones


def remove_checkerboard_rgba(img_bgr, tones):
    h, w = img_bgr.shape[:2]
    bgr = img_bgr[:, :, :3]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sat = (np.max(bgr, axis=2).astype(np.float32) - np.min(bgr, axis=2).astype(np.float32))
    # Estimate dark and light square intensities from neutral border pixels
    border_g = np.concatenate([gray[:10, :].ravel(), gray[h-10:, :].ravel(), gray[:, :10].ravel(), gray[:, w-10:].ravel()])
    border_s = np.concatenate([sat[:10, :].ravel(), sat[h-10:, :].ravel(), sat[:, :10].ravel(), sat[:, w-10:].ravel()])
    neu_b = border_g[border_s < 24.0]
    if tones:
        t_low = float(np.median([t[0] for t in tones]))
        t_high = float(np.median([t[1] for t in tones]))
    elif neu_b.size > 0:
        t_low = float(np.percentile(neu_b, 20))
        t_high = float(np.percentile(neu_b, 80))
    else:
        t_low, t_high = 180.0, 235.0
    lo_b = min(t_low, t_high) - 22.0
    hi_b = max(t_low, t_high) + 22.0

    # Candidate checkerboard pixels: neutral color & inside [lo_b, hi_b]
    cand_bg = ((sat < 26.0) & (gray >= lo_b) & (gray <= hi_b)).astype(np.uint8)
    # Keep ONLY candidate components connected to the outer border frame (protects interior grays!)
    ncc, labels, _, _ = cv2.connectedComponentsWithStats(cand_bg, connectivity=4)
    border_labels = set(np.unique(labels[:6, :])) | set(np.unique(labels[h-6:, :])) | set(np.unique(labels[:, :6])) | set(np.unique(labels[:, w-6:]))
    border_labels.discard(0)
    bg_mask = np.isin(labels, list(border_labels))
    # Smooth 1px anti-aliasing along foreground edge
    fg_mask = (~bg_mask).astype(np.uint8) * 255
    alpha = fg_mask.copy()
    edge_ring = cv2.morphologyEx(fg_mask, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
    alpha[edge_ring & (alpha > 0)] = 200
    rgba = np.dstack([bgr, alpha])
    return rgba, bg_mask


print("=== 1. CHECKERBOARD V3 & REMOVAL TEST ACROSS 55 ===")
out_cb = Path("reports/validation/pass12_checkerboard")
out_cb.mkdir(parents=True, exist_ok=True)
eng = CollectionSplitterEngine()

for aid in dev55:
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    cb, hits, tones = detect_checkerboard_v3(img)
    if cb or aid in (3, 20, 23, 37, 54, 86, 141):
        print(f"ID {aid:3d}: cb={str(cb):5s} hits={len(hits)} {hits[:3]} tones={tones[:2]}")
        if cb:
            rgba, bg_m = remove_checkerboard_rgba(img, tones)
            fg_m = ~bg_m
            # Check outside-object / inside-object RGB diff vs original
            fg_rgb_diff = int(np.max(np.abs(rgba[:, :, :3][fg_m].astype(np.int16) - img[:, :, :3][fg_m].astype(np.int16)))) if np.any(fg_m) else 0
            bg_pct = float(np.mean(bg_m) * 100.0)
            regs, mdesc = eng._segment_transparent_image(rgba, rgba.shape[1], rgba.shape[0])
            print(f"   -> removed {bg_pct:.1f}% checkerboard, fg_rgb_diff={fg_rgb_diff}, transparent split regions={len(regs)}")
            # Save composite visual (original | checkerboard-removed over magenta matte)
            comp_bg = np.full_like(img, [255, 0, 255])
            a_f = rgba[:, :, 3:4].astype(np.float32) / 255.0
            vis_after = np.clip(rgba[:, :, :3].astype(np.float32) * a_f + comp_bg * (1.0 - a_f), 0, 255).astype(np.uint8)
            for r in regs:
                cv2.rectangle(vis_after, (r["x"], r["y"]), (r["x"]+r["width"], r["y"]+r["height"]), (0, 255, 0), 3)
            sc = min(1.0, 960.0 / img.shape[1])
            tw, th = int(img.shape[1]*sc), int(img.shape[0]*sc)
            comb = np.hstack([cv2.resize(img, (tw, th)), np.zeros((th, 4, 3), dtype=np.uint8), cv2.resize(vis_after, (tw, th))])
            cv2.imwrite(str(out_cb / f"id_{aid}_cb_removed.png"), comb)

print("\n=== 2. TEST #26, #27, #65 SEGMENTATION WITH TIGHTER MORPHOLOGY ===")
for aid in (26, 27, 65):
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    diff = cv2.absdiff(g, int(np.median(g[:10, :])))
    _, b = cv2.threshold(diff, 18, 255, cv2.THRESH_BINARY)
    cl = cv2.morphologyEx(b, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8), iterations=1)
    cnts, _ = cv2.findContours(cl, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in cnts:
        x, y, bw, bh = cv2.boundingRect(c)
        if bw * bh >= w * h * 0.001 and bw >= 25 and bh >= 25:
            if not (bw / max(1, bh) >= 3.5 and (y < 0.15 * h or (y + bh) > 0.85 * h)):
                boxes.append((x, y, bw, bh))
    print(f"ID {aid}: tight 7x7 close (iter=1) count={len(boxes)} widths={[z[2] for z in boxes]}")
