import sys, os, shutil
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
import cv2
import numpy as np
from core.database import db
from core.processors.text_processor import TextProcessor
from core.processors.watermark_processor import WatermarkProcessor

temp_dir = Path("output/temp_synthetic_pass6")
if temp_dir.exists():
    shutil.rmtree(temp_dir)
temp_dir.mkdir(parents=True, exist_ok=True)

# Base images from catalog
a1 = db.get_asset(1)
img_a1 = cv2.imread(a1["original_path"])  # Excavator on studio white
a2 = db.get_asset(2)
img_a2 = cv2.imread(a2["original_path"])  # Excavator multi-frame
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
    cv2.circle(overlay, (lx, ly), 18, (25, 25, 25), -1)
    cv2.line(overlay, (lx - 22, ly), (lx + 22, ly), (20, 20, 20), 3)
    cv2.line(overlay, (lx, ly - 22), (lx, ly + 22), (20, 20, 20), 3)
    return cv2.addWeighted(overlay, opacity, img, 1.0 - opacity, 0)

tp = TextProcessor()
wp = WatermarkProcessor()

opacities = [0.20, 0.35, 0.60]

# Text targets: 3 positions for each backdrop
text_targets = [
    ("flat_backdrop", img_a1, [(150, 150), (400, 200), (2000, 150)]),
    ("dirt_or_sky", img_a26, [(500, 200), (1200, 250), (1800, 220)]),
    ("machine_edge", img_a1, [(1150, 650), (1250, 850), (900, 950)]),
]

# Watermark-only stamps on machine edge (no text)
wm_edge_targets = [
    ("machine_edge", img_a1, [(1150, 650), (1250, 850), (900, 950)]),
]

text_rows = []
wm_rows = []

print("RUNNING PASS 6 SYNTHETIC TEST SUITE:")
print("=" * 80)

cid = 95001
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

            # Evaluate detection signals
            detect_res = tp.detector.detect_text(fpath, asset_dict)
            cands = detect_res[0]
            ocr_cands = [c for c in cands if c.get("ocr_verified", False)]
            
            was_detected = (len(cands) > 0)
            was_ocr_read = (len(ocr_cands) > 0)
            was_inpainted = (res.output_path is not None)
            was_refused = (res.recommended_verdict == "NEEDS_REVIEW")
            was_missed = not was_detected

            outcome = "INPAINTED" if was_inpainted else ("REFUSED (REVIEW)" if was_refused else "MISSED")

            text_rows.append({
                "type": "Text",
                "bg": bname,
                "opacity": f"{int(op*100)}%",
                "pos": pidx,
                "detected": was_detected,
                "ocr_read": was_ocr_read,
                "inpainted": was_inpainted,
                "refused": was_refused,
                "missed": was_missed,
                "outcome": outcome,
                "verdict": res.recommended_verdict,
            })
            cid += 1

print("\nRUNNING WATERMARK-ONLY STAMPS ON MACHINE EDGE:")
print("=" * 80)

cid_wm = 96001
for bname, bimg, positions in wm_edge_targets:
    for op in opacities:
        for pidx, pos in enumerate(positions, 1):
            stamped = stamp_logo(bimg, pos, op)
            fpath = temp_dir / f"syn_wm_edge_{int(op*100)}_{pidx}.png"
            cv2.imwrite(str(fpath), stamped)

            asset_dict = {
                "id": cid_wm,
                "filename": fpath.name,
                "current_path": str(fpath),
                "original_path": str(fpath),
                "main_category": "vehicle",
                "composition_type": "single_object",
            }
            # Test text detector: should have NO OCR reading
            det_text = tp.detector.detect_text(fpath, asset_dict)
            text_ocr_read = any(c.get("ocr_verified", False) for c in det_text[0])

            # Test watermark detector
            res_wm = wp.run(asset_dict)
            wm_detected = (res_wm.recommended_verdict != "GAME_READY") or (res_wm.output_path is not None)
            wm_inpainted = (res_wm.output_path is not None)
            wm_refused = (res_wm.recommended_verdict == "NEEDS_REVIEW")
            wm_missed = not wm_detected

            outcome = "INPAINTED" if wm_inpainted else ("REFUSED (REVIEW)" if wm_refused else "MISSED")

            wm_rows.append({
                "type": "WM Logo",
                "bg": bname,
                "opacity": f"{int(op*100)}%",
                "pos": pidx,
                "detected": wm_detected,
                "ocr_read": text_ocr_read,
                "inpainted": wm_inpainted,
                "refused": wm_refused,
                "missed": wm_missed,
                "outcome": outcome,
                "verdict": res_wm.recommended_verdict,
            })
            cid_wm += 1

print("\nRECALL TABLE — SYNTHETIC TEST SUITE (Pass 6):")
print(f"{'Type':<8} | {'Background':<14} | {'Opacity':<8} | {'Pos':<4} | {'Detected':<9} | {'OCR-Read':<9} | {'Inpainted':<10} | {'Refused':<8} | {'Missed':<7} | {'Outcome'}")
print("-" * 105)

for r in text_rows + wm_rows:
    print(f"{r['type']:<8} | {r['bg']:<14} | {r['opacity']:<8} | #{r['pos']:<3} | {str(r['detected']):<9} | {str(r['ocr_read']):<9} | {str(r['inpainted']):<10} | {str(r['refused']):<8} | {str(r['missed']):<7} | {r['outcome']}")

# Summary totals
all_rows = text_rows + wm_rows
total_cases = len(all_rows)
tot_det = sum(1 for r in all_rows if r["detected"])
tot_ocr = sum(1 for r in all_rows if r["ocr_read"])
tot_inp = sum(1 for r in all_rows if r["inpainted"])
tot_ref = sum(1 for r in all_rows if r["refused"])
tot_mis = sum(1 for r in all_rows if r["missed"])

print("=" * 105)
print(f"TOTALS ({total_cases} Cases): Detected={tot_det}/{total_cases} ({tot_det/total_cases*100:.1f}%), OCR-Read={tot_ocr}/{total_cases} ({tot_ocr/total_cases*100:.1f}%), Inpainted={tot_inp}/{total_cases} ({tot_inp/total_cases*100:.1f}%), Refused={tot_ref}/{total_cases} ({tot_ref/total_cases*100:.1f}%), Missed={tot_mis}/{total_cases} ({tot_mis/total_cases*100:.1f}%)")

# Cleanup temp test folder completely
if temp_dir.exists():
    shutil.rmtree(temp_dir)
print("\nTemp test directory output/temp_synthetic_pass6 cleaned up completely.")
