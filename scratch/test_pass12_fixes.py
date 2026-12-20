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

def detect_checkerboard_v2(img_bgr):
    h, w = img_bgr.shape[:2]
    bgr = img_bgr[:, :, :3]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sat = (np.max(bgr, axis=2).astype(np.float32) - np.min(bgr, axis=2).astype(np.float32))
    # Use small/medium strips along outer perimeter + gaps so objects inside (#37, #86) don't pollute period
    # Include periods d = 16..120 (square side 8..60 px, covers 2752x1536 ~45px squares on #37/#86 too!)
    probes = [
        ("TL", 4, 4, 160, 160),
        ("TM", max(4, w // 2 - 80), 4, 160, 160),
        ("TR", max(4, w - 164), 4, 160, 160),
        ("BL", 4, max(4, h - 164), 160, 160),
        ("ML", 4, max(4, h // 2 - 80), 160, 160),
        ("MR", max(4, w - 164), max(4, h // 2 - 80), 160, 160),
        ("T_band", 100, 4, min(600, w - 200), 100),
    ]
    hits = []
    for pname, px, py, pw, ph in probes:
        cg = gray[py:min(h, py+ph), px:min(w, px+pw)]
        cs = sat[py:min(h, py+ph), px:min(w, px+pw)]
        if cg.shape[0] < 60 or cg.shape[1] < 100:
            continue
        neutral_frac = float(np.mean(cs < 22.0))
        if neutral_frac < 0.65 or float(np.std(cg)) < 8.0:
            continue
        cg_z = cg - np.mean(cg)
        den = float(np.sum(cg_z ** 2))
        if den < 1e-2:
            continue
        best_sc, best_d = 0.0, 0
        # 1D row and col autocorrelation catches checkerboards even inside narrow border bands!
        max_dx = min(116, cg.shape[1] - 8)
        max_dy = min(116, cg.shape[0] - 8)
        for d in range(16, max(max_dx, max_dy), 2):
            half = d // 2
            ac_x_f = float(np.sum(cg_z[:, :-d] * cg_z[:, d:]) / den) if d < max_dx else -1.0
            ac_x_h = float(np.sum(cg_z[:, :-half] * cg_z[:, half:]) / den) if half < max_dx else 1.0
            sc_x = ac_x_f - ac_x_h
            if d < max_dy:
                ac_y_f = float(np.sum(cg_z[:-d, :] * cg_z[d:, :]) / den)
                ac_y_h = float(np.sum(cg_z[:-half, :] * cg_z[half:, :]) / den)
                sc = min(sc_x, ac_y_f - ac_y_h) if ac_x_f > 0.30 and ac_y_f > 0.30 else 0.0
            else:
                # For thin T_band, require horizontal square transition AND vertical toggle at some row lag <= ph-4
                sc = sc_x if (ac_x_f > 0.45 and ac_x_h < -0.25) else 0.0
            if sc > best_sc and ac_x_f > 0.30 and ac_x_h < -0.15:
                best_sc, best_d = sc, d
        if best_sc >= 0.70:
            hits.append((pname, round(best_sc, 3), best_d, round(neutral_frac, 2)))
    return len(hits) >= 2, hits

print("=== CHECKERBOARD V2 ACROSS ALL 55 DEV/TARGET IMAGES ===")
for aid in dev55:
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    cb, hits = detect_checkerboard_v2(img)
    if cb or aid in (3, 20, 23, 37, 54, 86, 141):
        print(f"  ID {aid:3d} ({img.shape[1]}x{img.shape[0]}): cb={str(cb):5s} hits={len(hits)} {hits[:3]} | {a['filename']}")

print("\n=== CHECK PASS 11 SPLITTER INPUT PATHS ON #26, #27, #65 ===")
p11_15 = {r["asset_id"]: r for r in json.load(open("reports/validation/pass11_results_15.json"))}
eng = CollectionSplitterEngine()
for aid in (26, 27, 65):
    rec = p11_15[aid]
    wm_out = rec["step_results"]["watermark_cleanup"].get("output_path")
    tc_out = rec["step_results"]["text_cleanup"].get("output_path")
    inp = wm_out or tc_out or db.get_asset(aid)["original_path"]
    comp, regs, expl, _ = eng.analyze_composition(inp)
    ws = [r["width"] for r in regs]
    hs = [r["height"] for r in regs]
    print(f"  ID {aid}: input={Path(inp).name} -> comp='{comp}', count={len(regs)}, cv_w={np.std(ws)/max(1,np.mean(ws)):.3f}, cv_h={np.std(hs)/max(1,np.mean(hs)):.3f}, expl='{expl}'")
