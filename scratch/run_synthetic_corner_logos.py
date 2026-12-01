import sys
import os
import shutil
from pathlib import Path

sys.path.insert(0, os.path.abspath("."))
import cv2
import numpy as np
from core.database import db
from core.processors.watermark_processor import WatermarkProcessor
from scratch.sweep_gemini_sparkle_161 import GeminiSparkleDetector, get_sparkle_template

temp_dir = Path("output/temp_synthetic_corner_logos")
if temp_dir.exists():
    shutil.rmtree(temp_dir)
temp_dir.mkdir(parents=True, exist_ok=True)

# Base images from catalog
a1 = db.get_asset(1)
img_a1 = cv2.imread(a1["original_path"])  # Flat studio white
a26 = db.get_asset(26)
img_a26 = cv2.imread(a26["original_path"]) # Dirt / sky scene

def stamp_corner_logo(base_img, pos, opacity, size=35):
    img = base_img.copy()
    overlay = img.copy()
    cx, cy = pos
    r = size // 2
    # 4-pointed sparkle star logo
    pts_h = np.array([[cx - r, cy], [cx, cy - 4], [cx + r, cy], [cx, cy + 4]], dtype=np.int32)
    pts_v = np.array([[cx, cy - r], [cx - 4, cy], [cx, cy + r], [cx + 4, cy]], dtype=np.int32)
    cv2.fillPoly(overlay, [pts_h], (30, 30, 30))
    cv2.fillPoly(overlay, [pts_v], (30, 30, 30))
    cv2.circle(overlay, (cx, cy), 3, (30, 30, 30), -1)
    return cv2.addWeighted(overlay, opacity, img, 1.0 - opacity, 0)

wp = WatermarkProcessor()
sparkle_detector = GeminiSparkleDetector()

opacities = [0.20, 0.35, 0.60]

# Corner targets on flat backdrop and dirt/sky
targets = [
    ("flat_backdrop", img_a1, [
        ("TL", (120, 100)),
        ("TR", (img_a1.shape[1] - 120, 100)),
        ("BR", (img_a1.shape[1] - 120, img_a1.shape[0] - 100)),
    ]),
    ("dirt_or_sky", img_a26, [
        ("TL", (120, 100)),
        ("TR", (img_a26.shape[1] - 120, 100)),
        ("BR", (img_a26.shape[1] - 120, img_a26.shape[0] - 100)),
    ]),
]

rows = []
cid = 97001

print("=" * 85)
print("SYNTHETIC CORNER LOGO RECALL TEST SUITE")
print("=" * 85)

for bname, bimg, positions in targets:
    for op in opacities:
        for cname, pos in positions:
            stamped = stamp_corner_logo(bimg, pos, op, size=36)
            fpath = temp_dir / f"syn_corner_{bname}_{int(op*100)}_{cname}.png"
            cv2.imwrite(str(fpath), stamped)

            asset_dict = {
                "id": cid,
                "filename": fpath.name,
                "current_path": str(fpath),
                "original_path": str(fpath),
                "main_category": "vehicle" if bname == "flat_backdrop" else "environment",
                "composition_type": "single_object" if bname == "flat_backdrop" else "scene",
            }

            # 1. Sparkle detector direct check
            sparkle_hits = sparkle_detector.detect_in_image(stamped)
            has_sparkle_hit = any(h["corner"] == cname for h in sparkle_hits)

            # 2. Watermark processor check
            res_wm = wp.run(asset_dict)
            cands, _, _, _ = wp.detector.detect_watermarks(asset_dict)

            was_detected = has_sparkle_hit or (len(cands) > 0)
            was_inpainted = (res_wm.output_path is not None)
            was_refused = (res_wm.recommended_verdict == "NEEDS_REVIEW")
            was_missed = not was_detected

            outcome = "INPAINTED" if was_inpainted else ("REFUSED (REVIEW)" if was_refused else "MISSED")

            rows.append({
                "bg": bname,
                "opacity": f"{int(op*100)}%",
                "corner": cname,
                "detected": was_detected,
                "inpainted": was_inpainted,
                "refused": was_refused,
                "missed": was_missed,
                "outcome": outcome,
                "verdict": res_wm.recommended_verdict,
            })
            cid += 1

print("\nRECALL TABLE — SYNTHETIC CORNER LOGOS:")
print(f"{'Background':<15} | {'Opacity':<8} | {'Corner':<7} | {'Detected':<9} | {'Inpainted':<10} | {'Refused':<8} | {'Missed':<7} | {'Outcome'}")
print("-" * 88)

for r in rows:
    print(f"{r['bg']:<15} | {r['opacity']:<8} | {r['corner']:<7} | {str(r['detected']):<9} | {str(r['inpainted']):<10} | {str(r['refused']):<8} | {str(r['missed']):<7} | {r['outcome']}")

total_cases = len(rows)
tot_det = sum(1 for r in rows if r["detected"])
tot_inp = sum(1 for r in rows if r["inpainted"])
tot_ref = sum(1 for r in rows if r["refused"])
tot_mis = sum(1 for r in rows if r["missed"])

print("=" * 88)
print(f"TOTALS ({total_cases} Cases): Detected={tot_det}/{total_cases} ({tot_det/total_cases*100:.1f}%), Inpainted={tot_inp}/{total_cases} ({tot_inp/total_cases*100:.1f}%), Refused={tot_ref}/{total_cases} ({tot_ref/total_cases*100:.1f}%), Missed={tot_mis}/{total_cases} ({tot_mis/total_cases*100:.1f}%)")

# Clean up temp folder completely
if temp_dir.exists():
    shutil.rmtree(temp_dir)
print("\nTemp test directory output/temp_synthetic_corner_logos cleaned up completely.")
