import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import json
import cv2
import numpy as np
from PIL import Image

from core.database import db
from core.processors.text_processor import TextProcessor
from core.processors.watermark_processor import WatermarkProcessor

out_dir = Path("reports/validation/synthetic_test")
out_dir.mkdir(parents=True, exist_ok=True)
scratch_dir = Path("scratch/synthetic_test")
scratch_dir.mkdir(parents=True, exist_ok=True)

test_asset_ids = [1, 2, 51]
text_proc = TextProcessor()
wm_proc = WatermarkProcessor()

results = []

for aid in test_asset_ids:
    row = db.get_asset(aid)
    if not row:
        continue
    orig_path = row.get("original_path")
    filename = row.get("filename")
    stem = Path(filename).stem

    img_bgr = cv2.imread(orig_path)
    h, w = img_bgr.shape[:2]

    # Create synthetic test image with clean isolated defects
    # 1. Text 'SAMPLE ASSET' in upper blank area
    tx, ty = int(w * 0.35), int(h * 0.22)
    syn_bgr = img_bgr.copy()
    cv2.putText(syn_bgr, "SAMPLE ASSET", (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (40, 40, 40), 3)

    # 2. Watermark mark in Top-Right or Bottom-Right corner
    if aid == 2:
        # In asset 2, top-right corner is clean sky
        cx, cy = int(w * 0.92), int(h * 0.08)
    else:
        cx, cy = int(w * 0.92), int(h * 0.92)

    cv2.circle(syn_bgr, (cx, cy), 18, (60, 60, 60), -1)
    cv2.line(syn_bgr, (cx - 24, cy), (cx + 24, cy), (40, 40, 40), 3)
    cv2.line(syn_bgr, (cx, cy - 24), (cx, cy + 24), (40, 40, 40), 3)

    syn_input_path = scratch_dir / f"syn_input_{aid}.png"
    cv2.imwrite(str(syn_input_path), syn_bgr)

    test_asset = {
        "id": aid,
        "filename": f"syn_test_{aid}.png",
        "current_path": str(syn_input_path),
        "original_path": str(syn_input_path),
        "main_category": "vehicle" if aid in (1, 2) else "other",
        "composition_type": "single_object",
    }

    # 1. Run Text Processor
    t_res = text_proc.run(test_asset)
    post_text_path = t_res.output_path or str(syn_input_path)
    test_asset["current_path"] = post_text_path

    # 2. Run Watermark Processor
    w_res = wm_proc.run(test_asset)
    post_wm_path = w_res.output_path or post_text_path

    # Read inputs and outputs
    input_arr = cv2.imread(str(syn_input_path))
    output_arr = cv2.imread(str(post_wm_path))

    # Mask of all inpainted regions
    mask_combined = np.zeros((h, w), dtype=np.uint8)
    inpainted_text_regions = t_res.metadata.get("regions", [])
    inpainted_wm_candidates = w_res.metadata.get("candidates", [])

    for reg in inpainted_text_regions:
        rx = reg.get("x", reg.get("box_x", 0))
        ry = reg.get("y", reg.get("box_y", 0))
        rw = reg.get("width", reg.get("box_w", 0))
        rh = reg.get("height", reg.get("box_h", 0))
        cv2.rectangle(mask_combined, (max(0, rx-6), max(0, ry-6)), (min(w, rx+rw+6), min(h, ry+rh+6)), 255, -1)

    for cand in inpainted_wm_candidates:
        rx = cand.get("x", cand.get("box_x", 0))
        ry = cand.get("y", cand.get("box_y", 0))
        rw = cand.get("width", cand.get("box_w", 0))
        rh = cand.get("height", cand.get("box_h", 0))
        cv2.rectangle(mask_combined, (max(0, rx-6), max(0, ry-6)), (min(w, rx+rw+6), min(h, ry+rh+6)), 255, -1)

    # Outside mask difference
    outside_mask = (mask_combined == 0)
    diff_outside = np.abs(input_arr[outside_mask].astype(float) - output_arr[outside_mask].astype(float))
    max_diff_outside = float(np.max(diff_outside)) if np.count_nonzero(outside_mask) > 0 else 0.0
    mean_diff_outside = float(np.mean(diff_outside)) if np.count_nonzero(outside_mask) > 0 else 0.0

    # Calculate stroke energy reduction across detected and inpainted regions
    text_energy_reductions = []
    for reg in inpainted_text_regions:
        rx = reg.get("x", reg.get("box_x", 0))
        ry = reg.get("y", reg.get("box_y", 0))
        rw = reg.get("width", reg.get("box_w", 0))
        rh = reg.get("height", reg.get("box_h", 0))
        rin = input_arr[ry:ry+rh, rx:rx+rw]
        rout = output_arr[ry:ry+rh, rx:rx+rw]
        gin = np.mean(np.abs(cv2.Sobel(cv2.cvtColor(rin, cv2.COLOR_BGR2GRAY), cv2.CV_64F, 1, 1)))
        gout = np.mean(np.abs(cv2.Sobel(cv2.cvtColor(rout, cv2.COLOR_BGR2GRAY), cv2.CV_64F, 1, 1)))
        reduc = ((gin - gout) / max(1e-5, gin)) * 100.0
        text_energy_reductions.append(reduc)

    wm_energy_reductions = []
    for cand in inpainted_wm_candidates:
        rx = cand.get("x", cand.get("box_x", 0))
        ry = cand.get("y", cand.get("box_y", 0))
        rw = cand.get("width", cand.get("box_w", 0))
        rh = cand.get("height", cand.get("box_h", 0))
        rin = input_arr[ry:ry+rh, rx:rx+rw]
        rout = output_arr[ry:ry+rh, rx:rx+rw]
        gin = np.mean(np.abs(cv2.Sobel(cv2.cvtColor(rin, cv2.COLOR_BGR2GRAY), cv2.CV_64F, 1, 1)))
        gout = np.mean(np.abs(cv2.Sobel(cv2.cvtColor(rout, cv2.COLOR_BGR2GRAY), cv2.CV_64F, 1, 1)))
        reduc = ((gin - gout) / max(1e-5, gin)) * 100.0
        wm_energy_reductions.append(reduc)

    avg_text_reduc = round(float(np.mean(text_energy_reductions)), 2) if text_energy_reductions else 0.0
    avg_wm_reduc = round(float(np.mean(wm_energy_reductions)), 2) if wm_energy_reductions else 0.0

    # Save comparison crops
    # Text crop
    t_crop_path = out_dir / f"syn_crop_text_asset_{aid}.png"
    if inpainted_text_regions:
        reg = inpainted_text_regions[0]
        rx = reg.get("x", reg.get("box_x", 0))
        ry = reg.get("y", reg.get("box_y", 0))
        rw = reg.get("width", reg.get("box_w", 0))
        rh = reg.get("height", reg.get("box_h", 0))
        pad = 12
        x1, y1 = max(0, rx - pad), max(0, ry - pad)
        x2, y2 = min(w, rx + rw + pad), min(h, ry + rh + pad)
        b_crop = input_arr[y1:y2, x1:x2]
        a_crop = output_arr[y1:y2, x1:x2]
        div = np.ones((3, b_crop.shape[1], 3), dtype=np.uint8) * 200
        cv2.imwrite(str(t_crop_path), np.vstack([b_crop, div, a_crop]))

    # Watermark crop
    wm_crop_path = out_dir / f"syn_crop_wm_asset_{aid}.png"
    if inpainted_wm_candidates:
        cand = inpainted_wm_candidates[0]
        rx = cand.get("x", cand.get("box_x", 0))
        ry = cand.get("y", cand.get("box_y", 0))
        rw = cand.get("width", cand.get("box_w", 0))
        rh = cand.get("height", cand.get("box_h", 0))
        pad = 12
        x1, y1 = max(0, rx - pad), max(0, ry - pad)
        x2, y2 = min(w, rx + rw + pad), min(h, ry + rh + pad)
        b_crop = input_arr[y1:y2, x1:x2]
        a_crop = output_arr[y1:y2, x1:x2]
        div = np.ones((b_crop.shape[0], 3, 3), dtype=np.uint8) * 200
        cv2.imwrite(str(wm_crop_path), np.hstack([b_crop, div, a_crop]))

    item_res = {
        "asset_id": aid,
        "filename": filename,
        "text_regions_inpainted": len(inpainted_text_regions),
        "wm_candidates_inpainted": len(inpainted_wm_candidates),
        "max_diff_outside_mask": max_diff_outside,
        "mean_diff_outside_mask": mean_diff_outside,
        "text_stroke_energy_reduction_pct": avg_text_reduc,
        "wm_stroke_energy_reduction_pct": avg_wm_reduc,
        "text_crop_path": str(t_crop_path) if inpainted_text_regions else "N/A",
        "wm_crop_path": str(wm_crop_path) if inpainted_wm_candidates else "N/A",
    }
    results.append(item_res)
    print(f"Asset #{aid}: text_inpainted={len(inpainted_text_regions)} ({avg_text_reduc}%), wm_inpainted={len(inpainted_wm_candidates)} ({avg_wm_reduc}%), outside_diff: max={max_diff_outside:.3f}, mean={mean_diff_outside:.4f}")

print("\n--- FINAL SYNTHETIC REMOVAL TEST RESULTS ---")
print(json.dumps(results, indent=2))
