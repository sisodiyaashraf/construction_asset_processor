import json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template, compute_masked_ncc_map

snap = json.load(open("reports/validation/config_snapshot_pre_eval_v5.json"))
t15 = set(snap["dataset_splits"]["target_15_ids"])
d40 = set(snap["dataset_splits"]["pass_5_holdout_40_ids"])
dev55 = sorted(t15 | d40)

p11 = {r["asset_id"]: r for r in json.load(open("reports/validation/pass11_results_15.json")) + json.load(open("reports/validation/pass11_results_40_dev.json"))}

print("=== 1. PASS 11 STATES OF CHECKERBOARD IMAGES (#3, #20, #23, #37, #86, #141) ===")
for aid in (3, 20, 23, 37, 86, 141):
    r = p11[aid]
    cm = r["step_results"]["classification"]["metadata"]
    tc = r["step_results"]["text_cleanup"]
    print(f"ID {aid:3d}: verdict={r['verdict']:14s} cls={cm['category']}/{cm['composition_type']} | "
          f"tc_ver={tc['recommended_verdict']} tc_out={bool(tc.get('output_path'))} tc_msg={tc['what_changed'][:70]}")

print("\n=== 2. CHECK ALL 161 CHECKERBOARDS? -> NON-FRESH ONLY (#36, #41, #62, #125, #138 + DEV55) ===")
# Also test top_border_120 strip on #37 and #141
for aid in (37, 141):
    img = cv2.imread(db.get_asset(aid)["original_path"])
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sat = (np.max(img, axis=2).astype(np.float32) - np.min(img, axis=2).astype(np.float32))
    # Scan grid of 96x96 tiles across top 24px margin or whole border strip
    strips = [("TopRow", 0, 0, w, 40), ("BotRow", 0, h-40, w, 40), ("LeftCol", 0, 0, 40, h), ("RightCol", w-40, 0, 40, h)]
    # Check 1D autocorr along top edge horizontal line strip & left vertical line strip
    for sname, sx, sy, sw, sh in strips:
        cg = gray[sy:sy+sh, sx:sx+sw]
        cs = sat[sy:sy+sh, sx:sx+sw]
        if np.mean(cs < 24) < 0.6 or np.std(cg) < 8:
            print(f"  ID {aid} {sname}: neutral={np.mean(cs<24):.2f} std={np.std(cg):.1f}")
            continue
        cz = cg - np.mean(cg)
        den = float(np.sum(cz**2))
        best = (0.0, 0)
        axis_len = sw if sw > sh else sh
        for d in range(16, 120, 2):
            half = d // 2
            if sw > sh:
                af = float(np.sum(cz[:, :-d]*cz[:, d:])/den)
                ah = float(np.sum(cz[:, :-half]*cz[:, half:])/den)
            else:
                af = float(np.sum(cz[:-d, :]*cz[d:, :])/den)
                ah = float(np.sum(cz[:-half, :]*cz[half:, :])/den)
            sc = (af - ah) if (af > 0.35 and ah < -0.15) else 0.0
            if sc > best[0]: best = (round(sc, 3), d)
        print(f"  ID {aid} {sname}: neutral={np.mean(cs<24):.2f} std={np.std(cg):.1f} best={best}")

print("\n=== 3. BUILD PART 4 CONTROL SET VISUAL CONTACT SHEET (ALL 22 NO-SPARKLE BR IN DEV55) ===")
eng = WatermarkDetectionEngine()
tpl = load_sparkle_template()
no_sp_ids = [aid for aid in dev55 if not p11[aid]["step_results"]["watermark_cleanup"]["metadata"].get("wm_candidates_count")]
cols = 5
cell_w, cell_h = 220, 240
rows_n = (len(no_sp_ids) + cols - 1) // cols
sheet = np.full((rows_n * cell_h, cols * cell_w, 3), 24, dtype=np.uint8)
ctrl_rows = []
for idx, aid in enumerate(no_sp_ids):
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    # 120x120 centered on (W-166, H-166) (plus padding)
    cx, cy = w - 166, h - 166
    x1, y1 = max(0, cx - 6), max(0, cy - 6)
    crop = img[y1:min(h, y1+120), x1:min(w, x1+120)]
    g_p = cv2.cvtColor(img[cy:cy+108, cx:cx+108], cv2.COLOR_BGR2GRAY).astype(np.float32)
    ok_g, sc_g, diag_g = eng.evaluate_patch_gates(img[cy:cy+108, cx:cx+108], "Bottom-Right", canonical_br=True)
    raw_m = float(compute_masked_ncc_map(g_p, tpl, min_nonwhite_frac=0.14)[0, 0])
    p_std = float(np.std(g_p))
    ctrl_rows.append((aid, a["filename"], raw_m, sc_g if ok_g else 0.0, ok_g, p_std, diag_g.get("reason", "pass_gates")))

    r, c = idx // cols, idx % cols
    x0, y0 = c * cell_w, r * cell_h
    rs = cv2.resize(crop, (190, 190), interpolation=cv2.INTER_NEAREST)
    sheet[y0+6:y0+196, x0+15:x0+205] = rs
    # Draw green/yellow rectangle around canonical 108x108 footprint inside 120x120
    cv2.putText(sheet, f"#{aid} raw={raw_m:.3f} gate={sc_g if ok_g else 0.0:.3f}", (x0+8, y0+214), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (140, 230, 180), 1)
    cv2.putText(sheet, f"std={p_std:.1f} {a['filename'][:22]}", (x0+8, y0+232), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (190, 190, 190), 1)

out_ctrl = Path("reports/validation/pass12_control_br_22.png")
cv2.imwrite(str(out_ctrl), sheet)
print("Saved BR Control Contact Sheet:", out_ctrl, f"(N={len(no_sp_ids)})")
for row in ctrl_rows:
    print(" ", row)

print("\n=== 4. HUMAN LABELS & WAITING QUEUE COUNTS IN DB ===")
with db.get_connection() as conn:
    print("By labeled_by/user_label/candidate_type:")
    for r in conn.execute("SELECT labeled_by, candidate_type, user_label, COUNT(*) as cnt FROM ground_truth GROUP BY labeled_by, candidate_type, user_label ORDER BY labeled_by, cnt DESC").fetchall():
        print(" ", dict(r))
    print("By source:")
    for r in conn.execute("SELECT source, labeled_by, user_label, COUNT(*) as cnt FROM ground_truth GROUP BY source, labeled_by, user_label ORDER BY cnt DESC").fetchall():
        print(" ", dict(r))
