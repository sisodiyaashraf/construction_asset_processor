import json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.processors.classification_processor import ClassificationProcessor

# 1. Test 1(b): 3 known scenes + 3 known collections classified TWICE
cp = ClassificationProcessor()
scenes = [120, 133, 135]
collections = [11, 29, 52]
print("=== PART 1(b): SCENE vs COLLECTION REPEATABILITY TEST (2 RUNS) ===")
for run_idx in (1, 2):
    print(f"-- Run {run_idx} --")
    for aid in scenes + collections:
        a = db.get_asset(aid)
        res = cp.run(a)
        m = res.metadata
        kind = "SCENE" if aid in scenes else "COLLECTION"
        print(f"  [{kind:10s}] ID {aid:3d} ({a['filename'][:36]:36s}) -> cat={m['category']:11s} comp={m['composition_type']:16s} full_frame_scene={m['full_frame_scene']} scores={m['scores']}")

# 2. Generate Pass 9 vs Pass 10 full images with changed regions boxed for #3, #26, #27, #29
p9 = {r["asset_id"]: r for r in json.load(open("reports/validation/pass9_results_15.json"))}
p10 = {r["asset_id"]: r for r in json.load(open("reports/validation/pass10_results_15.json"))}
out_dir = Path("reports/validation/pass11_scenes")
out_dir.mkdir(parents=True, exist_ok=True)

for aid in (3, 26, 27, 29):
    a = db.get_asset(aid)
    orig = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    h, w = orig.shape[:2]
    # Pass 9 final artifact (if watermark/text modified)
    r9, r10 = p9[aid], p10[aid]
    p9_path = r9.get("current_path") if r9.get("current_path") and Path(r9["current_path"]).exists() else a["original_path"]
    p10_path = r10.get("current_path") if r10.get("current_path") and Path(r10["current_path"]).exists() else a["original_path"]
    # For #29 in P10, current_path stays original (children are split); use text_cleanup/watermark output if present
    tc10_out = r10["step_results"].get("text_cleanup", {}).get("output_path")
    wm10_out = r10["step_results"].get("watermark_cleanup", {}).get("output_path")
    if aid == 29 and wm10_out and Path(wm10_out).exists():
        img_after = cv2.imread(wm10_out, cv2.IMREAD_COLOR)
    elif aid == 29 and tc10_out and Path(tc10_out).exists():
        img_after = cv2.imread(tc10_out, cv2.IMREAD_COLOR)
    else:
        img_after = cv2.imread(p10_path, cv2.IMREAD_COLOR)

    bef_box = orig.copy()
    aft_box = img_after.copy()
    # Box text inpainted regions (red), watermark regions (magenta), splitter child boxes (green)
    for reg in r10["step_results"].get("text_cleanup", {}).get("metadata", {}).get("regions", []):
        bx, by, bw, bh = int(reg["box_x"]), int(reg["box_y"]), int(reg["box_w"]), int(reg["box_h"])
        cv2.rectangle(bef_box, (bx, by), (bx + bw, by + bh), (0, 0, 255), 5)
        cv2.rectangle(aft_box, (bx, by), (bx + bw, by + bh), (0, 0, 255), 5)
    for c in r10["step_results"].get("watermark_cleanup", {}).get("metadata", {}).get("candidates_inpainted", []):
        bx, by, bw, bh = int(c["x"]), int(c["y"]), int(c["width"]), int(c["height"])
        cv2.rectangle(bef_box, (bx, by), (bx + bw, by + bh), (255, 0, 255), 5)
        cv2.rectangle(aft_box, (bx, by), (bx + bw, by + bh), (255, 0, 255), 5)
    for ch in r10["step_results"].get("splitter", {}).get("metadata", {}).get("child_assets", []):
        bb = ch.get("bbox") or ch.get("box")
        if bb and len(bb) == 4:
            bx, by, bw, bh = int(bb[0]), int(bb[1]), int(bb[2]), int(bb[3])
            cv2.rectangle(aft_box, (bx, by), (bx + bw, by + bh), (0, 200, 0), 5)

    # Resize side by side (1280px width each max)
    scale = min(1.0, 1280.0 / w)
    tw, th = int(w * scale), int(h * scale)
    b_rs = cv2.resize(bef_box, (tw, th))
    a_rs = cv2.resize(aft_box, (tw, th))
    cv2.putText(b_rs, f"ID {aid} ORIGINAL (P9: {r9['verdict']})", (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2)
    cv2.putText(a_rs, f"ID {aid} PASS 10 ({r10['verdict']})", (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 128, 0), 2)
    sep = np.zeros((th, 6, 3), dtype=np.uint8); sep[:, :] = [0, 165, 255]
    out_p = out_dir / f"id_{aid}_before_after_boxed.png"
    cv2.imwrite(str(out_p), np.hstack([b_rs, sep, a_rs]))
    print("Saved boxed compare:", out_p)
