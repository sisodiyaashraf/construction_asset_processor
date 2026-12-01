import sys
import os
import cv2
import numpy as np
from pathlib import Path

sys.path.insert(0, os.path.abspath("."))
from core.database import db
from scratch.sweep_gemini_sparkle_161 import get_sparkle_template

out_dir = Path("reports/validation/sparkle_inpaint_crops")
out_dir.mkdir(parents=True, exist_ok=True)

def compute_template_score(roi_bgr, tpl):
    if roi_bgr is None or roi_bgr.size == 0:
        return 0.0
    th, tw = tpl.shape[:2]
    gray = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY) if len(roi_bgr.shape) == 3 else roi_bgr
    patch = cv2.resize(gray, (tw, th)).astype(np.float32)
    patch -= np.mean(patch)
    std = np.std(patch)
    if std > 1e-3:
        patch /= std
        score_pos = float(np.sum(patch * tpl)) / float(tw * th)
        score_neg = float(np.sum(-patch * tpl)) / float(tw * th)
        return round(max(score_pos, score_neg), 3)
    return 0.0

def inpaint_mark(img_path, candidate_boxes, asset_id, stem):
    img = cv2.imread(str(img_path))
    h, w = img.shape[:2]
    tpl = get_sparkle_template()

    results = []
    cleaned = img.copy()

    for idx, (bx, by, bw, bh) in enumerate(candidate_boxes, start=1):
        pad = 8
        x1, y1 = max(0, bx - pad), max(0, by - pad)
        x2, y2 = min(w, bx + bw + pad), min(h, by + bh + pad)

        crop_before = img[max(0, by - 15):min(h, by + bh + 15), max(0, bx - 15):min(w, bx + bw + 15)].copy()
        score_before = compute_template_score(img[by:by+bh, bx:bx+bw], tpl)

        # Inpaint mask
        mask = np.zeros((h, w), dtype=np.uint8)
        mask[y1:y2, x1:x2] = 255

        # Inpaint
        inpainted = cv2.inpaint(cleaned, mask, 3, cv2.INPAINT_TELEA)

        # Outside-mask diff check
        diff = np.abs(inpainted.astype(int) - cleaned.astype(int))
        outside_diff = int(diff[mask == 0].max()) if np.any(mask == 0) else 0

        # After crop
        crop_after = inpainted[max(0, by - 15):min(h, by + bh + 15), max(0, bx - 15):min(w, bx + bw + 15)].copy()
        score_after = compute_template_score(inpainted[by:by+bh, bx:bx+bw], tpl)

        cleaned = inpainted

        # Save side-by-side comparison
        comp = np.hstack([crop_before, crop_after])
        comp_file = out_dir / f"{stem}_mark_{idx}_before_after.png"
        cv2.imwrite(str(comp_file), comp)

        # Texture variance
        gray_after = cv2.cvtColor(inpainted[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
        var_after = float(np.var(gray_after))

        results.append({
            "idx": idx,
            "box": (bx, by, bw, bh),
            "score_before": score_before,
            "score_after": score_after,
            "outside_diff": outside_diff,
            "texture_var": round(var_after, 2),
            "comp_file": str(comp_file)
        })

    return results

def main():
    print("=" * 70)
    print("INPAINTING SPARKLE & CORNER WATERMARK MARKS: ASSET #31 & #124")
    print("=" * 70)

    # Asset #31
    p31 = db.get_asset(31)["original_path"]
    boxes_31 = [(2519, 1414, 24, 20)]
    res31 = inpaint_mark(p31, boxes_31, 31, "asset_31")

    print("\n--- Asset #31 Results ---")
    for r in res31:
        print(f"  Mark #{r['idx']} at {r['box']}:")
        print(f"    Template Match Score: {r['score_before']:.3f} -> {r['score_after']:.3f} (Residual)")
        print(f"    Outside-Mask Max Pixel Diff: {r['outside_diff']} px (MUST BE 0)")
        print(f"    Inpainted Texture Variance: {r['texture_var']}")
        print(f"    Side-by-side Crop: {r['comp_file']}")

    # Asset #124
    p124 = db.get_asset(124)["original_path"]
    boxes_124 = [
        (2479, 1313, 30, 23),
        (2501, 1265, 46, 38),
        (2556, 1259, 46, 27),
        (102, 22, 25, 43),
        (47, 22, 29, 43)
    ]
    res124 = inpaint_mark(p124, boxes_124, 124, "asset_124")

    print("\n--- Asset #124 Results ---")
    for r in res124:
        print(f"  Mark #{r['idx']} at {r['box']}:")
        print(f"    Template Match Score: {r['score_before']:.3f} -> {r['score_after']:.3f} (Residual)")
        print(f"    Outside-Mask Max Pixel Diff: {r['outside_diff']} px (MUST BE 0)")
        print(f"    Inpainted Texture Variance: {r['texture_var']}")
        print(f"    Side-by-side Crop: {r['comp_file']}")

if __name__ == "__main__":
    main()
