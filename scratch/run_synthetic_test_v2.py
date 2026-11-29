import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os
import shutil
import cv2
import numpy as np

from core.processors.text_processor import TextProcessor
from core.processors.watermark_processor import WatermarkProcessor
from core.database import db

temp_dir = Path("output/temp_synthetic_test")
temp_dir.mkdir(parents=True, exist_ok=True)
report_dir = Path("reports/validation/synthetic_test_v2")
report_dir.mkdir(parents=True, exist_ok=True)

# Clean original base images for the 3 test cases
# (a) Flat backdrop: Asset #1 (isolated excavator on white)
r1 = db.get_asset(1)
base_flat = cv2.imread(r1["original_path"])

# (b) Textured area: Asset #26 (environment scene with sky/ground)
r26 = db.get_asset(26)
base_textured = cv2.imread(r26["original_path"])

# (c) Overlapping machine edge: Asset #1 on the excavator boom
base_machine = cv2.imread(r1["original_path"])

test_cases = [
    {
        "id": 90001,
        "name": "case_a_flat_backdrop",
        "description": "(a) Flat Backdrop: single text & logo on solid backdrop",
        "base_img": base_flat,
        "text_pos": (int(base_flat.shape[1] * 0.35), int(base_flat.shape[0] * 0.15)),
        "wm_pos": (int(base_flat.shape[1] * 0.92), int(base_flat.shape[0] * 0.92)),
        "expect_inpaint": True,
    },
    {
        "id": 90002,
        "name": "case_b_textured_area",
        "description": "(b) Textured Area: single text in sky & logo in corner ground",
        "base_img": base_textured,
        "text_pos": (int(base_textured.shape[1] * 0.40), int(base_textured.shape[0] * 0.12)),
        "wm_pos": (int(base_textured.shape[1] * 0.92), int(base_textured.shape[0] * 0.92)),
        "expect_inpaint": False, # Scene category skips inpainting in protected check-only mode
    },
    {
        "id": 90003,
        "name": "case_c_machine_edge_overlap",
        "description": "(c) Overlapping Machine Edge: text and logo directly overlapping excavator boom",
        "base_img": base_machine,
        # Centered directly over the excavator hydraulic boom / arm
        "text_pos": (int(base_machine.shape[1] * 0.48), int(base_machine.shape[0] * 0.45)),
        "wm_pos": (int(base_machine.shape[1] * 0.52), int(base_machine.shape[0] * 0.50)),
        "expect_inpaint": False, # Safety guard should abort to protect machine structure
    },
]

tp = TextProcessor()
wp = WatermarkProcessor()

summary_results = []

for tc in test_cases:
    case_id = tc["id"]
    case_name = tc["name"]
    img = tc["base_img"].copy()
    h, w = img.shape[:2]

    tx, ty = tc["text_pos"]
    wx, wy = tc["wm_pos"]

    # 1. Stamp text 'SAMPLE ASSET'
    cv2.putText(img, "SAMPLE ASSET", (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (45, 45, 45), 3)

    # 2. Stamp small 40x40 sparkle logo
    cv2.circle(img, (wx, wy), 16, (55, 55, 55), -1)
    cv2.line(img, (wx - 22, wy), (wx + 22, wy), (40, 40, 40), 3)
    cv2.line(img, (wx, wy - 22), (wx, wy + 22), (40, 40, 40), 3)

    input_path = temp_dir / f"{case_name}_input.png"
    cv2.imwrite(str(input_path), img)

    # Run processors with isolated temp asset dict (separate ID, separate temp output)
    test_asset_dict = {
        "id": case_id,
        "filename": f"{case_name}_input.png",
        "current_path": str(input_path),
        "original_path": str(input_path),
        "main_category": "environment" if "case_b" in case_name else "vehicle",
        "composition_type": "background_scene" if "case_b" in case_name else "single_object",
    }

    t_res = tp.run(test_asset_dict)
    if t_res.output_path:
        test_asset_dict["current_path"] = t_res.output_path

    w_res = wp.run(test_asset_dict)
    final_output_path = w_res.output_path or t_res.output_path or str(input_path)

    # Compare before vs after
    inp_arr = cv2.imread(str(input_path))
    out_arr = cv2.imread(str(final_output_path))

    # Mask of inpainted regions
    mask = np.zeros((h, w), dtype=np.uint8)
    inpainted_text_count = 0
    inpainted_wm_count = 0

    if t_res.output_path:
        for r in t_res.metadata.get("regions", []):
            rx = r.get("box_x", r.get("x", 0))
            ry = r.get("box_y", r.get("y", 0))
            rw = r.get("box_w", r.get("width", 0))
            rh = r.get("box_h", r.get("height", 0))
            cv2.rectangle(mask, (max(0, rx-6), max(0, ry-6)), (min(w, rx+rw+6), min(h, ry+rh+6)), 255, -1)
            inpainted_text_count += 1

    if w_res.output_path:
        for c in w_res.metadata.get("candidates", []):
            rx = c.get("x", c.get("box_x", 0))
            ry = c.get("y", c.get("box_y", 0))
            rw = c.get("width", c.get("box_w", 0))
            rh = c.get("height", c.get("box_h", 0))
            cv2.rectangle(mask, (max(0, rx-6), max(0, ry-6)), (min(w, rx+rw+6), min(h, ry+rh+6)), 255, -1)
            inpainted_wm_count += 1

    outside = (mask == 0)
    diff = np.abs(inp_arr[outside].astype(float) - out_arr[outside].astype(float))
    max_outside_diff = float(np.max(diff)) if np.count_nonzero(outside) > 0 else 0.0
    mean_outside_diff = float(np.mean(diff)) if np.count_nonzero(outside) > 0 else 0.0

    # Save before/after crops
    # Text ROI crop
    tw, th = 300, 50
    t_crop_in = inp_arr[max(0, ty-40):min(h, ty+10), max(0, tx-10):min(w, tx+tw)]
    t_crop_out = out_arr[max(0, ty-40):min(h, ty+10), max(0, tx-10):min(w, tx+tw)]
    div_t = np.ones((3, t_crop_in.shape[1], 3), dtype=np.uint8) * 200
    t_comp = np.vstack([t_crop_in, div_t, t_crop_out])
    t_crop_file = report_dir / f"{case_name}_text_compare.png"
    cv2.imwrite(str(t_crop_file), t_comp)

    # WM ROI crop
    ww, wh = 80, 80
    wm_crop_in = inp_arr[max(0, wy-40):min(h, wy+40), max(0, wx-40):min(w, wx+40)]
    wm_crop_out = out_arr[max(0, wy-40):min(h, wy+40), max(0, wx-40):min(w, wx+40)]
    div_wm = np.ones((wm_crop_in.shape[0], 3, 3), dtype=np.uint8) * 200
    wm_comp = np.hstack([wm_crop_in, div_wm, wm_crop_out])
    wm_crop_file = report_dir / f"{case_name}_wm_compare.png"
    cv2.imwrite(str(wm_crop_file), wm_comp)

    # Determine extra / missed regions
    expected_text = 1 if tc["expect_inpaint"] else 0
    expected_wm = 1 if tc["expect_inpaint"] else 0
    extra_regions = max(0, inpainted_text_count - expected_text) + max(0, inpainted_wm_count - expected_wm)
    missed_regions = max(0, expected_text - inpainted_text_count) + max(0, expected_wm - inpainted_wm_count)

    item = {
        "case": case_name,
        "description": tc["description"],
        "inpainted_text": inpainted_text_count,
        "inpainted_watermark": inpainted_wm_count,
        "extra_regions": extra_regions,
        "missed_regions": missed_regions,
        "max_outside_diff": max_outside_diff,
        "mean_outside_diff": mean_outside_diff,
        "text_crop": str(t_crop_file),
        "wm_crop": str(wm_crop_file),
        "text_processor_msg": t_res.what_changed,
        "wm_processor_msg": w_res.what_changed,
    }
    summary_results.append(item)
    print(f"\n[{case_name}]")
    print(f"  Description: {tc['description']}")
    print(f"  Inpainted: Text={inpainted_text_count}, WM={inpainted_wm_count} | Extra={extra_regions}, Missed={missed_regions}")
    print(f"  Outside-mask Diff: Max={max_outside_diff:.4f}, Mean={mean_outside_diff:.5f}")
    print(f"  Text Msg: {t_res.what_changed}")
    print(f"  WM Msg: {w_res.what_changed}")

# Clean up temporary test files
print("\nCleaning up temporary synthetic test directory...")
if temp_dir.exists():
    shutil.rmtree(temp_dir)
print("Temp directory cleaned up successfully.")

import json
print("\n=== SYNTHETIC TEST v2 FINAL SUMMARY ===")
print(json.dumps(summary_results, indent=2))
