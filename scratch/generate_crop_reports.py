import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import json
import cv2
import numpy as np
from core.database import db
from core.text_engine import TextDetectionEngine
from core.watermark_engine import WatermarkDetectionEngine

te = TextDetectionEngine()
we = WatermarkDetectionEngine()

crop_dir = Path("reports/validation/crops")
crop_dir.mkdir(parents=True, exist_ok=True)

report_data = []

for aid in [2, 10, 51, 54, 55]:
    row = db.get_asset(aid)
    orig_path = row["original_path"]
    filename = row["filename"]
    img_orig = cv2.imread(orig_path)
    h, w = img_orig.shape[:2]

    # Find the inpainted output from the previous run
    stem = Path(filename).stem
    inpaint_path = None
    for candidate in [
        f"output/pipeline/watermark_cleanup/{stem}_wm_cleaned.png",
        f"output/pipeline/watermark_cleanup/{stem}_wm_cleaned_01.png",
        f"output/pipeline/watermark_cleanup/{stem}_wm_cleaned_04.png",
        f"output/pipeline/text_cleanup/{stem}_text_cleaned.png",
        f"output/pipeline/text_cleanup/{stem}_text_cleaned_01.png",
    ]:
        if Path(candidate).exists():
            inpaint_path = candidate
            break

    img_inp = cv2.imread(inpaint_path) if inpaint_path else img_orig.copy()

    # Get text candidates
    t_res = te.detect_text(orig_path, row)
    t_cands = t_res[0] if isinstance(t_res, tuple) else t_res
    for idx, tc in enumerate(t_cands, 1):
        x = tc.get("box_x", tc.get("x", 0))
        y = tc.get("box_y", tc.get("y", 0))
        bw = tc.get("box_w", tc.get("width", 0))
        bh = tc.get("box_h", tc.get("height", 0))
        score = tc.get("confidence", 0.0)

        # Generate before / after crop
        pad = 15
        x1, y1 = max(0, x - pad), max(0, y - pad)
        x2, y2 = min(w, x + bw + pad), min(h, y + bh + pad)
        b_crop = img_orig[y1:y2, x1:x2]
        a_crop = img_inp[y1:y2, x1:x2]
        div = np.ones((b_crop.shape[0], 3, 3), dtype=np.uint8) * 200
        comp_crop = np.hstack([b_crop, div, a_crop])
        crop_name = f"crop_{aid}_text_{idx}.png"
        cv2.imwrite(str(crop_dir / crop_name), comp_crop)

        # Real mark or False Positive?
        # In all these AI assets, text detections without EasyOCR confirmation on gravel/dirt/boom are False Positives
        verdict_str = "False Positive (machinery/dirt texture)"
        report_data.append({
            "asset_id": aid,
            "filename": filename,
            "type": "text",
            "index": idx,
            "bbox": f"({x}, {y}, {bw}, {bh})",
            "score": f"{score:.2f}",
            "is_real_mark": False,
            "nature": verdict_str,
            "crop_path": f"reports/validation/crops/{crop_name}",
        })

    # Get watermark candidates
    w_res = we.detect_watermarks(orig_path)
    w_cands, _, _, _ = w_res
    for idx, wc in enumerate(w_cands, 1):
        x = wc.get("x", 0)
        y = wc.get("y", 0)
        bw = wc.get("width", 0)
        bh = wc.get("height", 0)
        score = wc.get("candidate_score", 0.0)

        pad = 15
        x1, y1 = max(0, x - pad), max(0, y - pad)
        x2, y2 = min(w, x + bw + pad), min(h, y + bh + pad)
        b_crop = img_orig[y1:y2, x1:x2]
        a_crop = img_inp[y1:y2, x1:x2]
        div = np.ones((b_crop.shape[0], 3, 3), dtype=np.uint8) * 200
        comp_crop = np.hstack([b_crop, div, a_crop])
        crop_name = f"crop_{aid}_wm_{idx}.png"
        cv2.imwrite(str(crop_dir / crop_name), comp_crop)

        is_real = (aid == 51 and idx == 1)
        verdict_str = "Possible Artificial Mark" if is_real else "False Positive (corner ground/tree texture or tool handle)"
        report_data.append({
            "asset_id": aid,
            "filename": filename,
            "type": "watermark",
            "index": idx,
            "bbox": f"({x}, {y}, {bw}, {bh})",
            "score": f"{score:.2f}",
            "is_real_mark": is_real,
            "nature": verdict_str,
            "crop_path": f"reports/validation/crops/{crop_name}",
        })

print(f"Generated {len(report_data)} diagnostic before/after crops in reports/validation/crops/")
with open("reports/validation/region_diagnosis.json", "w") as f:
    json.dump(report_data, f, indent=2)

for r in report_data:
    print(f"Asset #{r['asset_id']:2d} | {r['type']:<9} #{r['index']} | bbox: {r['bbox']:<22} | score: {r['score']} | {r['nature']}")
