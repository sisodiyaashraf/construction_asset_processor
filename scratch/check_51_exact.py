import json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template, compute_masked_ncc_map

eng = WatermarkDetectionEngine()
tpl = load_sparkle_template()
a51 = db.get_asset(51)
img = cv2.imread(a51["original_path"], cv2.IMREAD_COLOR)
h, w = img.shape[:2]
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)

out_dir = Path("reports/validation/pass11_sparkle")
crops = []
for dy in range(-3, 2):
    for dx in range(-2, 2):
        bx, by = (w - 166) + dx, (h - 166) + dy
        patch = img[by:by+108, bx:bx+108]
        ok, sc, diag = eng.evaluate_patch_gates(patch, "Bottom-Right")
        m_ncc = float(compute_masked_ncc_map(cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).astype(np.float32), tpl)[0, 0])
        rev, _ = eng.reverse_alpha_remove_sparkle(img, bx, by, 108, 108)
        r_roi = rev[1362:1482, 2579:2699]
        if (dx, dy) in ((0, 0), (-1, -2), (-1, -1), (0, -1), (-1, 0)):
            print(f"dx={dx:2d}, dy={dy:2d} -> box=({bx},{by}) ok={ok} sc={sc:.4f} m_ncc={m_ncc:.4f} diag={diag}")
            if (dx, dy) in ((0, 0), (-1, -2), (-1, 0), (0, -1)):
                c3 = cv2.resize(r_roi, (r_roi.shape[1]*3, r_roi.shape[0]*3), interpolation=cv2.INTER_NEAREST)
                cv2.putText(c3, f"dx={dx},dy={dy}", (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
                crops.append(c3)

if crops:
    cv2.imwrite(str(out_dir / "id_51_alignment_compare.png"), np.hstack(crops))
    print("Saved alignment compare:", out_dir / "id_51_alignment_compare.png")
