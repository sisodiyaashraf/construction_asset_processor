import sys
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template

eng = WatermarkDetectionEngine()
tpl = load_sparkle_template()
star_core = tpl > 0.55

out_dir = Path("reports/validation/pass9_sparkle")
checks = [
    (75, "Bottom-Left"),
    (150, "Top-Right"),
    (150, "Bottom-Left"),
    (22, "Bottom-Left"),
    (81, "Bottom-Left"),
    (25, "Bottom-Left"),
    (88, "Bottom-Left"),
    (89, "Bottom-Right"),
    (126, "Bottom-Right"),
    (85, "Bottom-Right"),
    (151, "Bottom-Right"),
]

tiles = []
for aid, corner in checks:
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    cands, _ = eng.detect_gemini_sparkles(img)
    match = [c for c in cands if c["corner"] == corner]
    if not match:
        continue
    c = match[0]
    bx, by, bw, bh = c["x"], c["y"], c["width"], c["height"]
    patch = img[by:by+bh, bx:bx+bw]
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sc = cv2.resize(star_core.astype(np.uint8), (bw, bh), interpolation=cv2.INTER_NEAREST).astype(bool)
    nw_c = float(np.mean(gray[sc] < 248.0))
    dark_c = float(np.mean(gray[sc] < 75.0))
    core_std = float(np.std(gray[sc]))
    # Compute internal 2D correlation of star core with center-brightening (mean top-bottom/left-right difference, etc.)
    up = cv2.resize(patch, (bw * 3, bh * 3), interpolation=cv2.INTER_NEAREST)
    cv2.putText(up, f"#{aid} {corner[:2]} NCC={c['ncc_score']:.3f}", (6, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 255), 2)
    cv2.putText(up, f"nwC={nw_c:.2f} dkC={dark_c:.2f} cStd={core_std:.1f}", (6, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (0, 220, 120), 2)
    tiles.append(up)
    print(f"ID {aid:3d} {corner:12s} box=({bx},{by}) NCC={c['ncc_score']:.4f} nw_core={nw_c:.2f} dark_core={dark_c:.2f} core_std={core_std:.2f} img_shape={img.shape[:2]}")

cols = 4
tw, th = 324, 324
rows = (len(tiles) + cols - 1) // cols
grid = np.zeros((rows * th, cols * tw, 3), dtype=np.uint8)
for i, t in enumerate(tiles):
    r, c_i = divmod(i, cols)
    grid[r*th:(r+1)*th, c_i*tw:(c_i+1)*tw] = t
cv2.imwrite(str(out_dir / "questionable_hits_3x.png"), grid)
print("Saved", out_dir / "questionable_hits_3x.png")
