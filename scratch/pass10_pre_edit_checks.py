import json
import sys
from pathlib import Path
import cv2
import numpy as np

sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template, compute_masked_ncc_map

TARGET_15 = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]
DEV_40 = [11, 12, 13, 15, 18, 20, 21, 23, 24, 31, 32, 33, 37, 46, 47, 64, 68, 69, 76, 86, 87, 88, 89, 95, 97, 108, 116, 120, 122, 123, 124, 126, 133, 135, 136, 137, 141, 144, 145, 152]
SEED_11 = [5, 8, 9, 14, 17, 19, 28, 30, 40, 42, 45, 48, 49, 59, 71, 74, 84, 94, 96, 99, 100, 105, 106, 107, 109, 112, 117, 118, 121, 127, 128, 142, 147, 151, 153, 154, 155, 156, 157, 161]

# 1. Check ALL JSONs under reports/ (including pass1..pass7) for EXACT asset_id appearances
with db.get_connection() as conn:
    by_id = {r["id"]: dict(r) for r in conn.execute("SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()}
    cp_ids = {r["asset_id"] for r in conn.execute("SELECT asset_id FROM pipeline_checkpoints").fetchall()}
    gt_text_ids = {r["asset_id"] for r in conn.execute("SELECT DISTINCT asset_id FROM ground_truth WHERE source = 'pipeline_candidate'").fetchall()}
    gt_sp9_ids = {r["asset_id"] for r in conn.execute("SELECT DISTINCT asset_id FROM ground_truth WHERE source = 'sparkle_sweep_unverified'").fetchall()}

json_ids = set()
for jp in Path("reports").rglob("*.json"):
    if "config_snapshot" in jp.name:
        continue
    try:
        obj = json.loads(jp.read_text(encoding="utf-8", errors="ignore"))
        if isinstance(obj, list):
            for el in obj:
                if isinstance(el, dict) and isinstance(el.get("asset_id"), int):
                    json_ids.add(el["asset_id"])
    except Exception:
        pass

# Check Pass 8 92-hit sweep + 200-corner non-BR calibration + template extraction (#153)
eng = WatermarkDetectionEngine()
# Remember 200-corner negs in Pass 8 / Pass 9 scanned non-SEED11 IDs <= 82
neg_calib_ids = {aid for aid in by_id if aid not in SEED_11 and aid <= 82}
pass8_sweep_ids = set()
# Re-collect Pass 8 92-hit IDs (from contact_sheet_sparkle_sweep_161_calibrated or old threshold 0.55)
from scratch.pass10_test_rev_alpha import *  # avoid importing main side-effect, let's not import it

tpl = load_sparkle_template()
new_canon_14 = [7, 18, 26, 39, 42, 50, 62, 91, 104, 112, 125, 127, 139, 150]
tiles = []
for aid in new_canon_14:
    img = cv2.imread(by_id[aid]["original_path"])
    ih, iw = img.shape[:2]
    cx, cy = max(0, iw - 166), max(0, ih - 166)
    x1, y1, x2, y2 = max(0, cx - 6), max(0, cy - 6), min(iw, cx + 114), min(ih, cy + 114)
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    nmap = compute_masked_ncc_map(g[y1:y2, x1:x2], tpl)
    _, mv, _, ml = cv2.minMaxLoc(nmap)
    gx, gy = x1 + int(ml[0]), y1 + int(ml[1])
    patch = img[gy:gy+108, gx:gx+108]
    up = cv2.resize(patch, (324, 324), interpolation=cv2.INTER_NEAREST)
    cv2.putText(up, f"ID {aid} NCC={mv:.3f}", (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 255, 255), 2)
    tiles.append(up)

cols = 5
rows = (len(tiles) + cols - 1) // cols
grid = np.zeros((rows * 324, cols * 324, 3), dtype=np.uint8)
for i, t in enumerate(tiles):
    r_i, c_i = divmod(i, cols)
    grid[r_i*324:(r_i+1)*324, c_i*324:(c_i+1)*324] = t
cv2.imwrite("reports/validation/pass10_sparkle/new_canonical_14_hits_3x.png", grid)
print("Saved new_canonical_14_hits_3x.png")

print("JSON report IDs count:", len(json_ids))
print("Unseen Seed-11 IDs check in json_ids:", [x for x in [14, 17, 49, 74, 94, 105, 109, 155, 156] if x in json_ids])
print("Strictly non-Seed11 untouched IDs in json_ids:", [x for x in [83, 92, 93, 110, 129, 140, 148] if x in json_ids])

# 2. Check pure visual signals on key scenes without filename rules
print("\n=== PURE VISUAL SIGNALS CHECK (#3, #26, #27, #29, #32, #33, #37, #86, #120, #141) ===")
for aid in (3, 26, 27, 29, 32, 33, 37, 86, 120, 141, 2, 7, 10, 52, 53, 54, 55, 65, 159):
    img = cv2.imread(by_id[aid]["original_path"])
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    b = max(4, int(min(h, w) * 0.02))
    border_px = np.concatenate([gray[:b,:].flatten(), gray[-b:,:].flatten(), gray[:,:b].flatten(), gray[:,-b:].flatten()])
    b_std, b_mean = float(np.std(border_px)), float(np.mean(border_px))
    edges = cv2.Canny(gray, 50, 150)
    my, mx = h // 2, w // 2
    qs = [np.count_nonzero(edges[:my,:mx])/(my*mx), np.count_nonzero(edges[:my,mx:])/(my*(w-mx)), np.count_nonzero(edges[my:,:mx])/((h-my)*mx), np.count_nonzero(edges[my:,mx:])/((h-my)*(w-mx))]
    q_u = min(qs) / max(1e-5, max(qs))
    bg_w = b_mean > 220 and b_std < 25.0
    _, th = cv2.threshold(gray, 240 if bg_w else int(max(10, b_mean - 15)), 255, cv2.THRESH_BINARY_INV)
    ncc, _, st, _ = cv2.connectedComponentsWithStats(th)
    comps = sum(1 for k in range(1, ncc) if st[k, cv2.CC_STAT_AREA] > w * h * 0.01)
    print(f"  ID {aid:3d} ({by_id[aid]['filename'][:34]:34s}): b_mean={b_mean:5.1f} b_std={b_std:5.2f} q_u={q_u:.2f} comps={comps:2d} bg_w={bg_w}")
