import sys, os, shutil
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
import cv2
import numpy as np
from core.database import db
from core.processors.text_processor import TextProcessor
from core.processors.watermark_processor import WatermarkProcessor

temp_dir = Path("output/temp_synthetic_pass5")
if temp_dir.exists():
    shutil.rmtree(temp_dir)
temp_dir.mkdir(parents=True, exist_ok=True)

# Base images
a1 = db.get_asset(1)
img_a1 = cv2.imread(a1["original_path"])  # Excavator on white
a2 = db.get_asset(2)
img_a2 = cv2.imread(a2["original_path"])  # Excavator on excavation site dirt
a26 = db.get_asset(26)
img_a26 = cv2.imread(a26["original_path"]) # Building scene with sky

def stamp_text(base_img, text, pos, opacity):
    img = base_img.copy()
    overlay = img.copy()
    cv2.putText(overlay, text, pos, cv2.FONT_HERSHEY_SIMPLEX, 1.1, (20, 20, 20), 3)
    return cv2.addWeighted(overlay, opacity, img, 1.0 - opacity, 0)

def stamp_logo(base_img, pos, opacity):
    img = base_img.copy()
    overlay = img.copy()
    lx, ly = pos
    cv2.circle(overlay, (lx, ly), 16, (30, 30, 30), -1)
    cv2.line(overlay, (lx - 20, ly), (lx + 20, ly), (20, 20, 20), 3)
    cv2.line(overlay, (lx, ly - 20), (lx, ly + 20), (20, 20, 20), 3)
    return cv2.addWeighted(overlay, opacity, img, 1.0 - opacity, 0)

tp = TextProcessor()
wp = WatermarkProcessor()

opacities = [0.20, 0.35, 0.60]

# Background configs: (name, base_img, [pos1, pos2, pos3])
text_targets = [
    ("flat_backdrop", img_a1, [(150, 150), (400, 200), (2000, 150)]),
    ("dirt_or_sky", img_a2, [(300, 1350), (800, 1380), (1600, 1350)]),
    ("machine_edge", img_a1, [(1150, 650), (1250, 850), (900, 950)]),
]

# For watermarks: in corners (standard definition) and on machine edge (Case C test)
wm_targets = [
    ("flat_backdrop", img_a1, [(2500, 1380), (2500, 150), (150, 1380)]),
    ("dirt_or_sky", img_a2, [(2500, 1380), (2350, 1380), (2500, 1250)]),
    ("machine_edge", img_a1, [(1250, 700), (1100, 750), (1350, 680)]),
]

text_results = []
wm_results = []

print("RUNNING 27-CASE TEXT SYNTHETIC SUITE (Pass 5):")
print("=" * 80)

cid = 92001
for bname, bimg, positions in text_targets:
    for op in opacities:
        for pidx, pos in enumerate(positions, 1):
            stamped = stamp_text(bimg, "TEST STAMP", pos, op)
            fpath = temp_dir / f"syn_text_{bname}_{int(op*100)}_{pidx}.png"
            cv2.imwrite(str(fpath), stamped)
            
            asset_dict = {
                "id": cid,
                "filename": fpath.name,
                "current_path": str(fpath),
                "original_path": str(fpath),
                "main_category": "vehicle",
                "composition_type": "single_object",
            }
            res = tp.run(asset_dict)
            
            det_count = res.metadata.get("detected_regions", 0)
            if isinstance(det_count, list):
                det_count = len(det_count)
            supp_count = res.metadata.get("suppressed_candidates", 0)
            if isinstance(supp_count, list):
                supp_count = len(supp_count)
            was_detected = (det_count > 0) or (supp_count > 0) or ("flag" in res.what_changed.lower()) or ("detected" in res.what_changed.lower())
            was_inpainted = res.output_path is not None
            was_routed_review = (res.recommended_verdict == "NEEDS_REVIEW")
            was_missed = not was_detected
            
            outcome = "INPAINTED" if was_inpainted else ("REVIEW" if was_routed_review else "MISSED")
            
            text_results.append({
                "id": cid,
                "bg": bname,
                "opacity": f"{int(op*100)}%",
                "pos": pidx,
                "detected": was_detected,
                "inpainted": was_inpainted,
                "review": was_routed_review,
                "missed": was_missed,
                "outcome": outcome,
                "verdict": res.recommended_verdict,
                "reason": res.what_changed[:45]
            })
            cid += 1

print(f"{'BG':<14} | {'Opacity':<8} | {'Pos':<4} | {'Detected':<9} | {'Inpainted':<10} | {'Review':<7} | {'Missed':<7} | {'Outcome'}")
print("-" * 80)
for r in text_results:
    print(f"{r['bg']:<14} | {r['opacity']:<8} | #{r['pos']:<3} | {str(r['detected']):<9} | {str(r['inpainted']):<10} | {str(r['review']):<7} | {str(r['missed']):<7} | {r['outcome']}")

print("\nRUNNING 27-CASE WATERMARK SYNTHETIC SUITE (Pass 5):")
print("=" * 80)

cid_wm = 93001
for bname, bimg, positions in wm_targets:
    for op in opacities:
        for pidx, pos in enumerate(positions, 1):
            stamped = stamp_logo(bimg, pos, op)
            fpath = temp_dir / f"syn_wm_{bname}_{int(op*100)}_{pidx}.png"
            cv2.imwrite(str(fpath), stamped)
            
            asset_dict = {
                "id": cid_wm,
                "filename": fpath.name,
                "current_path": str(fpath),
                "original_path": str(fpath),
                "main_category": "vehicle",
                "composition_type": "single_object",
            }
            res = wp.run(asset_dict)
            
            cands = res.metadata.get("candidates", [])
            det_count = len(cands) or res.metadata.get("detected_candidates", 0)
            was_detected = (det_count > 0) or ("watermark" in res.what_changed.lower() and "0" not in res.what_changed)
            was_inpainted = res.output_path is not None
            was_routed_review = (res.recommended_verdict == "NEEDS_REVIEW")
            was_missed = not was_detected
            
            outcome = "INPAINTED" if was_inpainted else ("REVIEW" if was_routed_review else "MISSED")
            
            wm_results.append({
                "id": cid_wm,
                "bg": bname,
                "opacity": f"{int(op*100)}%",
                "pos": pidx,
                "detected": was_detected,
                "inpainted": was_inpainted,
                "review": was_routed_review,
                "missed": was_missed,
                "outcome": outcome,
                "verdict": res.recommended_verdict,
                "reason": res.what_changed[:45]
            })
            cid_wm += 1

print(f"{'BG':<14} | {'Opacity':<8} | {'Pos':<4} | {'Detected':<9} | {'Inpainted':<10} | {'Review':<7} | {'Missed':<7} | {'Outcome'}")
print("-" * 80)
for r in wm_results:
    print(f"{r['bg']:<14} | {r['opacity']:<8} | #{r['pos']:<3} | {str(r['detected']):<9} | {str(r['inpainted']):<10} | {str(r['review']):<7} | {str(r['missed']):<7} | {r['outcome']}")

# Cleanup temp folder completely
if temp_dir.exists():
    shutil.rmtree(temp_dir)
print("\nTemp test directory cleaned up successfully.")
