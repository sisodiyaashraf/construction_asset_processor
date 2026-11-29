import sys, os, shutil
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np
from core.database import db
from core.processors.text_processor import TextProcessor
from core.processors.watermark_processor import WatermarkProcessor

temp_dir = Path("output/temp_synthetic_v3")
if temp_dir.exists():
    shutil.rmtree(temp_dir)
temp_dir.mkdir(parents=True, exist_ok=True)

rep_dir = Path("reports/validation/synthetic_v3")
rep_dir.mkdir(parents=True, exist_ok=True)

# Base image: Asset 1 (excavator on white) and Asset 2 (excavator on excavation site dirt)
a1 = db.get_asset(1)
img_a1 = cv2.imread(a1["original_path"])
a2 = db.get_asset(2)
img_a2 = cv2.imread(a2["original_path"])

def stamp_faint_mark(base_img, text, text_pos, logo_pos, opacity=0.35):
    img = base_img.copy()
    overlay = img.copy()
    
    # 1. Stamp text
    tx, ty = text_pos
    cv2.putText(overlay, text, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (20, 20, 20), 3)
    
    # 2. Stamp small logo
    lx, ly = logo_pos
    cv2.circle(overlay, (lx, ly), 16, (30, 30, 30), -1)
    cv2.line(overlay, (lx - 20, ly), (lx + 20, ly), (20, 20, 20), 3)
    cv2.line(overlay, (lx, ly - 20), (lx, ly + 20), (20, 20, 20), 3)
    
    # Blend with opacity
    blended = cv2.addWeighted(overlay, opacity, img, 1.0 - opacity, 0)
    return blended

# (a) Flat backdrop: Top-left white area of Asset 1
img_a = stamp_faint_mark(img_a1, "CATALOG SPEC", (200, 150), (2500, 1350), opacity=0.35)

# (b) Textured dirt area: Ground dirt texture on Asset 2 (bottom dirt area)
# Make sure it's vehicle category so it is eligible for inpaint
img_b = stamp_faint_mark(img_a2, "SITE STAMP", (400, 1350), (2400, 1350), opacity=0.35)

# (c) Overlapping machine edge: Asset 1, directly on the hydraulic cylinder / boom
img_c = stamp_faint_mark(img_a1, "BOOM LABEL", (1150, 650), (1250, 700), opacity=0.35)

cases = [
    ("case_a_flat", img_a, "Flat Backdrop"),
    ("case_b_textured", img_b, "Textured Dirt Area"),
    ("case_c_machine_edge", img_c, "Overlapping Machine Edge"),
]

tp = TextProcessor()
wp = WatermarkProcessor()

print("RUNNING SYNTHETIC TEST V3:")
print("=" * 75)

results = []

for cid, (cname, stamped, desc) in enumerate(cases, 91001):
    in_path = temp_dir / f"{cname}.png"
    cv2.imwrite(str(in_path), stamped)
    
    asset_dict = {
        "id": cid,
        "filename": f"{cname}.png",
        "current_path": str(in_path),
        "original_path": str(in_path),
        "main_category": "vehicle",
        "composition_type": "single_object",
    }
    
    # 1. Text processor
    t_res = tp.run(asset_dict)
    text_detected = len(t_res.metadata.get("regions", [])) > 0 or t_res.metadata.get("detected_candidates", 0) > 0
    text_inpainted = t_res.output_path is not None
    text_refused = "safety guard" in t_res.what_changed.lower() or "aborted" in t_res.what_changed.lower()
    
    if t_res.output_path:
        asset_dict["current_path"] = t_res.output_path
        
    # 2. Watermark processor
    w_res = wp.run(asset_dict)
    wm_detected = len(w_res.metadata.get("candidates", [])) > 0 or w_res.metadata.get("detected_candidates", 0) > 0
    wm_inpainted = w_res.output_path is not None
    wm_refused = "safety guard" in w_res.what_changed.lower() or "aborted" in w_res.what_changed.lower()
    
    final_out = w_res.output_path or t_res.output_path or str(in_path)
    
    # Outside mask diff check
    final_img = cv2.imread(final_out)
    diff = np.abs(final_img.astype(int) - stamped.astype(int))
    
    res_entry = {
        "id": cid,
        "case": cname,
        "desc": desc,
        "text_detected": text_detected,
        "text_inpainted": text_inpainted,
        "text_refused": text_refused,
        "wm_detected": wm_detected,
        "wm_inpainted": wm_inpainted,
        "wm_refused": wm_refused,
        "verdict": w_res.recommended_verdict if w_res.recommended_verdict != "GAME_READY" else t_res.recommended_verdict
    }
    results.append(res_entry)
    
    print(f"Case {cname} ({desc}):")
    print(f"  Text: detected={text_detected}, inpainted={text_inpainted}, refused={text_refused}")
    print(f"  WM:   detected={wm_detected}, inpainted={wm_inpainted}, refused={wm_refused}")
    print(f"  Verdict: {res_entry['verdict']}")
    print(f"  Text what_changed: {t_res.what_changed}")
    print(f"  WM what_changed: {w_res.what_changed}")
    print("-" * 60)

# Clean up temp folder
if temp_dir.exists():
    shutil.rmtree(temp_dir)
print("Temp directory cleaned up successfully.")
