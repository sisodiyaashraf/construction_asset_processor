import json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.processors.classification_processor import ClassificationProcessor
from core.pipeline_engine import PipelineEngine, PipelineProfile
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template, compute_masked_ncc_map

snap = json.load(open("reports/validation/config_snapshot_pre_eval_v5.json"))
t15 = set(snap["dataset_splits"]["target_15_ids"])
d40 = set(snap["dataset_splits"]["pass_5_holdout_40_ids"])
dev55 = sorted(t15 | d40)
p11 = {r["asset_id"]: r for r in json.load(open("reports/validation/pass11_results_15.json")) + json.load(open("reports/validation/pass11_results_40_dev.json"))}

print("=== 1. CLASSIFIER V3.2.0 DIFF ACROSS ALL 55 ASSETS ===")
cp = ClassificationProcessor()
class_diffs = []
for aid in dev55:
    a = db.get_asset(aid)
    res = cp.run(a)
    m = res.metadata
    old_m = p11[aid]["step_results"]["classification"]["metadata"]
    old_c = f"{old_m['category']}/{old_m['composition_type']}"
    new_c = f"{m['category']}/{m['composition_type']}"
    if old_c != new_c or m.get("is_checkerboard_background") or aid == 51:
        class_diffs.append((aid, a["filename"], old_c, new_c, m["uncertain_classification"], m.get("is_checkerboard_background")))
        print(f"  ID {aid:3d} ({a['filename'][:34]:34s}): {old_c:28s} -> {new_c:24s} | uncert={m['uncertain_classification']} cb={m.get('is_checkerboard_background')}")

print("\n=== 2. TARGETED FULL-PIPELINE TEST ON #26, #27, #65 (COLLECTION SHEETS), #3, #20, #23, #37, #86 (CHECKERBOARD), #51 (SPRITE) ===")
prof = PipelineProfile.get_preset("Balanced", scene_text_policy="needs_review")
eng = PipelineEngine(profile=prof)
out_p12 = Path("reports/validation/pass12_samples")
out_p12.mkdir(parents=True, exist_ok=True)

for aid in (26, 27, 65, 3, 20, 23, 37, 86, 51):
    a = db.get_asset(aid)
    r = eng.run_asset(a, force=True)
    sr = r["step_results"]
    sp_m = sr.get("splitter", {}).get("metadata", {})
    ch = sp_m.get("child_assets", [])
    ch_ver = {}
    for c in ch:
        ch_ver[c["verdict"]] = ch_ver.get(c["verdict"], 0) + 1
    bg_m = sr.get("background_removal", {}).get("metadata", {})
    print(f"  ID {aid:3d} -> verdict={r['verdict']:14s} conf={r['confidence']} | split={len(ch)} children={ch_ver} | "
          f"bg_meth={bg_m.get('background_method','-')} cb_pct={bg_m.get('checkerboard_removed_pct','-')} | flags={r['active_risk_flags']}")

    # Save visual before/after boxed for #26, #27, #65, #3
    if aid in (26, 27, 65, 3):
        orig = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
        aft_p = r.get("current_path") or a["original_path"]
        aft = cv2.imread(aft_p, cv2.IMREAD_UNCHANGED)
        if len(aft.shape) == 3 and aft.shape[2] == 4:
            al = aft[:, :, 3:4].astype(np.float32) / 255.0
            bg = np.full_like(aft[:, :, :3], [255, 0, 255], dtype=np.float32)
            aft = np.clip(aft[:, :, :3].astype(np.float32) * al + bg * (1.0 - al), 0, 255).astype(np.uint8)
        for c in ch:
            bb = c.get("bbox")
            if bb:
                x, y, w, h = bb
                col = (0, 200, 0) if c["verdict"] == "GAME_READY" else (0, 165, 255)
                cv2.rectangle(aft, (x, y), (x + w, y + h), col, 4)
        sc = min(1.0, 960.0 / orig.shape[1])
        tw, th = int(orig.shape[1] * sc), int(orig.shape[0] * sc)
        b_rs, a_rs = cv2.resize(orig, (tw, th)), cv2.resize(aft, (tw, th))
        cv2.putText(b_rs, f"ID {aid} BEFORE", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
        cv2.putText(a_rs, f"ID {aid} AFTER ({r['verdict']}, {len(ch)} ch)", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 160, 0), 2)
        cv2.imwrite(str(out_p12 / f"id_{aid}_pass12_before_after.png"), np.hstack([b_rs, np.zeros((th, 4, 3), dtype=np.uint8), a_rs]))

print("\n=== 3. RECOMPUTE CONTROL MARGIN ON VISUALLY VERIFIED CLEAN 16 BR CORNERS (+ NON-BR 165) ===")
clean_16 = [1, 10, 11, 13, 15, 24, 46, 55, 88, 89, 95, 97, 108, 123, 124, 145]
wm_eng = WatermarkDetectionEngine()
tpl = load_sparkle_template()
cols = 4
cw, ch_p = 220, 240
rows_n = (len(clean_16) + cols - 1) // cols
sheet = np.full((rows_n * ch_p, cols * cw, 3), 24, dtype=np.uint8)
raw_scores, gated_scores = [], []
for idx, aid in enumerate(clean_16):
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    patch = img[cy : cy + 108, cx : cx + 108]
    gp = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).astype(np.float32)
    raw_m = float(compute_masked_ncc_map(gp, tpl, min_nonwhite_frac=0.14)[0, 0])
    ok_g, sc_g, diag_g = wm_eng.evaluate_patch_gates(patch, "Bottom-Right", canonical_br=True)
    eff_g = sc_g if ok_g else 0.0
    raw_scores.append((aid, raw_m))
    gated_scores.append((aid, eff_g))
    crop = img[max(0, cy - 6) : min(h, cy + 114), max(0, cx - 6) : min(w, cx + 114)]
    r_i, c_i = idx // cols, idx % cols
    x0, y0 = c_i * cw, r_i * ch_p
    sheet[y0 + 6 : y0 + 196, x0 + 15 : x0 + 205] = cv2.resize(crop, (190, 190), interpolation=cv2.INTER_NEAREST)
    cv2.putText(sheet, f"#{aid} raw={raw_m:.3f} gate={eff_g:.3f}", (x0 + 8, y0 + 214), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (140, 230, 180), 1)
    cv2.putText(sheet, f"reason={diag_g.get('reason','pass')[:20]}", (x0 + 8, y0 + 232), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (190, 190, 190), 1)
cv2.imwrite("reports/validation/pass12_control_clean_16.png", sheet)
print("Clean BR 16 max_raw:", max(raw_scores, key=lambda z: z[1]), "| max_gated:", max(gated_scores, key=lambda z: z[1]))
print("Saved reports/validation/pass12_control_clean_16.png")
