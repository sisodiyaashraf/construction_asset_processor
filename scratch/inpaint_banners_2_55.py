import sys
import os
import cv2
import numpy as np
from pathlib import Path
from rapidocr_onnxruntime import RapidOCR

ocr = RapidOCR()
rep_dir = Path("reports/validation/banner_inpaint_crops")
rep_dir.mkdir(parents=True, exist_ok=True)

def process_banner_inpaint(img_path, banners, asset_id, asset_stem):
    img = cv2.imread(str(img_path))
    assert img is not None, f"Failed to read {img_path}"
    h, w = img.shape[:2]
    
    cleaned = img.copy()
    results = []

    for idx, (label, box_coords) in enumerate(banners, start=1):
        # box_coords: [[x1, y1], [x2, y2], [x3, y3], [x4, y4]] or (x, y, w, h)
        if isinstance(box_coords, list):
            pts = np.array(box_coords, dtype=np.int32)
            bx, by, bw, bh = cv2.boundingRect(pts)
        else:
            bx, by, bw, bh = box_coords

        pad = 8
        x1 = max(0, bx - pad)
        y1 = max(0, by - pad)
        x2 = min(w, bx + bw + pad)
        y2 = min(h, by + bh + pad)

        # Before crop
        crop_before = img[max(0, y1 - 15):min(h, y2 + 15), max(0, x1 - 15):min(w, x2 + 15)].copy()

        # Inpaint mask for this banner
        mask = np.zeros((h, w), dtype=np.uint8)
        mask[y1:y2, x1:x2] = 255
        
        # Telea inpainting on flat background
        cleaned_bgr = cv2.inpaint(cleaned, mask, 3, cv2.INPAINT_TELEA)

        # Outside mask diff check
        diff = np.abs(cleaned_bgr.astype(int) - cleaned.astype(int))
        outside_diff = diff[mask == 0].max() if np.any(mask == 0) else 0

        # After crop
        crop_after = cleaned_bgr[max(0, y1 - 15):min(h, y2 + 15), max(0, x1 - 15):min(w, x2 + 15)].copy()

        # Update running cleaned image
        cleaned = cleaned_bgr

        # Side-by-side comparison image
        comp = np.hstack([crop_before, crop_after])
        comp_file = rep_dir / f"{asset_stem}_banner_{idx}_before_after.png"
        cv2.imwrite(str(comp_file), comp)

        # RapidOCR re-read on the cleaned ROI
        cleaned_roi = cleaned_bgr[max(0, y1 - 10):min(h, y2 + 10), max(0, x1 - 10):min(w, x2 + 10)]
        ocr_res, _ = ocr(cleaned_roi)
        chars_read = sum(len(r[1]) for r in ocr_res) if ocr_res else 0
        read_text = [r[1] for r in ocr_res] if ocr_res else []

        # Texture variance check inside mask
        roi_after_mask = cleaned_bgr[y1:y2, x1:x2]
        gray_roi = cv2.cvtColor(roi_after_mask, cv2.COLOR_BGR2GRAY)
        texture_var = float(np.var(gray_roi))

        results.append({
            "banner_idx": idx,
            "label": label,
            "box": (bx, by, bw, bh),
            "outside_diff": int(outside_diff),
            "chars_read": chars_read,
            "read_text": read_text,
            "texture_var": round(texture_var, 2),
            "comp_file": str(comp_file)
        })

    # Save overall cleaned image
    out_cleaned_file = rep_dir / f"{asset_stem}_fully_cleaned.png"
    cv2.imwrite(str(out_cleaned_file), cleaned)

    return results, str(out_cleaned_file)

def main():
    print("=" * 70)
    print("INPAINTING AND OCR RE-READ AUDIT FOR ASSET #2 AND #55 BANNERS")
    print("=" * 70)

    # Asset #2
    p2 = Path(r"C:\Users\sk\Desktop\construction_asset_processor\excavater\excavator_excavation_site_background_02.png")
    banners_2 = [
        ("A. Empty bucket sequence", (48, 32, 508, 68)),
        ("B. 8-Frame Soil collection sprite sheet", (790, 32, 725, 65)),
        ("C. 8-Frame Soil carrying sprite sheet", (46, 388, 700, 66)),
        ("D. 8-Frame Soil dumping sprite sheet", (50, 758, 718, 66)),
        ("E. Independent Soil effects sprites (vehicle-free)", (50, 1138, 970, 62)),
    ]

    res2, cleaned_p2 = process_banner_inpaint(p2, banners_2, 2, "asset_2")
    print(f"\n--- Asset #2 ({len(res2)} banners inpainted) ---")
    for r in res2:
        print(f"  Banner {r['banner_idx']}: '{r['label']}'")
        print(f"    ROI Box: {r['box']}")
        print(f"    Outside Mask Max Diff: {r['outside_diff']} px (MUST BE 0)")
        print(f"    OCR Re-Read Chars: {r['chars_read']} (Text: {r['read_text']})")
        print(f"    Inpainted Texture Variance: {r['texture_var']}")
        print(f"    Comparison Crop: {r['comp_file']}")

    # Asset #55
    p55 = Path(r"C:\Users\sk\Desktop\construction_asset_processor\excavater\other images\Gemini_Generated_Image_8j4twm8j4twm8j4t (1).png")
    banners_55 = [
        ("C. Building Destruction States", (45, 18, 532, 55)),
        ("D. Standalone Debris & Dust Effects", (42, 810, 632, 57)),
    ]

    res55, cleaned_p55 = process_banner_inpaint(p55, banners_55, 55, "asset_55")
    print(f"\n--- Asset #55 ({len(res55)} banners inpainted) ---")
    for r in res55:
        print(f"  Banner {r['banner_idx']}: '{r['label']}'")
        print(f"    ROI Box: {r['box']}")
        print(f"    Outside Mask Max Diff: {r['outside_diff']} px (MUST BE 0)")
        print(f"    OCR Re-Read Chars: {r['chars_read']} (Text: {r['read_text']})")
        print(f"    Inpainted Texture Variance: {r['texture_var']}")
        print(f"    Comparison Crop: {r['comp_file']}")

if __name__ == "__main__":
    main()
