"""Execute Pass 13 Part 1(b), 1(c), 1(d):
- Verify canonical threshold & controls on WatermarkDetectionEngine v3.4.0
- Read-only sparkle corner sweep on all 161 originals -> list new hits vs prior 93 -> enqueue in ground_truth
- Run reverse-alpha removal on all new DEV55 hits, save 6x before/after crops & measure residuals
- Run 10-image 10/20/30/40% stamped sparkle recall suite in temp folder + temp IDs & clean up after
"""
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import WatermarkDetectionEngine, SPARKLE_NCC_THRESHOLD_CANONICAL
from core.database import db

CLEAN_BR_IDS = [1, 10, 11, 13, 15, 24, 46, 55, 88, 89, 95, 97, 108, 123, 124, 145]
CLEAN10_SMOOTH = [
    (120, 0), (133, -1), (32, 1), (136, 1), (137, 0),
    (135, -1), (126, 1), (122, 0), (116, 0), (31, 0),
]

with open(ROOT / "reports" / "validation" / "pass12_results_15.json", "r", encoding="utf-8") as f:
    r15 = json.load(f)
with open(ROOT / "reports" / "validation" / "pass12_results_40_dev.json", "r", encoding="utf-8") as f:
    r40 = json.load(f)
DEV55_IDS = set([int(x["asset_id"]) for x in (r15 + r40)])

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
prior_sparkle_rows = conn.execute("SELECT asset_id FROM ground_truth WHERE source='sparkle_sweep_unverified'").fetchall()
PRIOR_93_IDS = set(r["asset_id"] for r in prior_sparkle_rows)
originals = [dict(r) for r in conn.execute(
    "SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id ASC"
).fetchall()]
conn.close()

# Filter to the 161 canonical originals (avoid any stale extracted rows if >161)
orig_161 = [r for r in originals if r["id"] <= 161 and r["original_path"] and Path(r["original_path"]).exists()]
rows_by_id = {r["id"]: r for r in orig_161}
print(f"Originals loaded: {len(orig_161)} (prior sweep hits: {len(PRIOR_93_IDS)})")

eng = WatermarkDetectionEngine()
print(f"Engine v{eng.get_engine_info()['version']} SPARKLE_NCC_THRESHOLD_CANONICAL={SPARKLE_NCC_THRESHOLD_CANONICAL}")

# 1. Verify full engine detect_gemini_sparkles on 16 Clean BR controls
fp_clean_br = []
for aid in CLEAN_BR_IDS:
    img = cv2.imread(rows_by_id[aid]["original_path"])
    hits, diag = eng.detect_gemini_sparkles(img)
    if hits:
        fp_clean_br.append((aid, hits))
print(f"Full detector on 16 Clean BR controls: {len(fp_clean_br)} hits -> {fp_clean_br}")

# 2. Sweep ALL 161 originals (READ-ONLY corner detection!)
sweep_dir = ROOT / "reports" / "validation" / "pass13_faint_sparkles" / "sweep_tiles"
sweep_dir.mkdir(parents=True, exist_ok=True)
all_sweep_hits = []
new_hits = []

for r in orig_161:
    aid = r["id"]
    img = cv2.imread(r["original_path"])
    hits, diag = eng.detect_gemini_sparkles(img)
    if hits:
        # Take highest score hit (same per-asset queue design as prior 93)
        h0 = max(hits, key=lambda x: x["ncc_score"])
        x, y, bw, bh = int(h0["x"]), int(h0["y"]), int(h0["width"]), int(h0["height"])
        crop = img[y:y+bh, x:x+bw]
        crop_enlarged = cv2.resize(crop, (bw * 3, bh * 3), interpolation=cv2.INTER_NEAREST)
        cname_slug = h0["corner"].replace("-", "_")
        crop_rel = f"reports/validation/pass13_faint_sparkles/sweep_tiles/id_{aid}_{cname_slug}.png"
        cv2.imwrite(str(ROOT / crop_rel), crop_enlarged)
        entry = {
            "asset_id": aid,
            "filename": r["filename"],
            "candidate_type": "Gemini Sparkle Mark",
            "crop_path": crop_rel,
            "box_x": x,
            "box_y": y,
            "box_w": bw,
            "box_h": bh,
            "corner": h0["corner"],
            "ncc_score": float(h0["ncc_score"]),
            "gate_route": h0.get("structure_diag", {}).get("gate_route", "standard"),
        }
        all_sweep_hits.append(entry)
        if aid not in PRIOR_93_IDS:
            new_hits.append(entry)

lost_hits = sorted(PRIOR_93_IDS - set(h["asset_id"] for h in all_sweep_hits))
print(f"\n=== 1B: 161 ORIGINALS SWEEP RESULTS ===")
print(f"Total hitting now: {len(all_sweep_hits)} / {len(orig_161)} (prior={len(PRIOR_93_IDS)}, net new={len(new_hits)}, lost={lost_hits})")
print("New hits:")
for nh in new_hits:
    in_dev = "DEV55" if nh["asset_id"] in DEV55_IDS else "OTHER(NOT_RUN)"
    print(f"  #{nh['asset_id']:3d} [{in_dev:14s}] {nh['filename']} corner={nh['corner']} score={nh['ncc_score']:.4f} route={nh['gate_route']} box=({nh['box_x']},{nh['box_y']},{nh['box_w']},{nh['box_h']})")

# Enqueue updated sparkle tiles in ground_truth (system pending only, human labels untouched)
inserted = db.enqueue_unverified_sparkle_candidates(all_sweep_hits)
print(f"Enqueued unverified sparkle tiles in DB: {inserted}")

# 3. 1(c): Remove each new hit inside DEV55 with reverse alpha + ring cleanup (DO NOT touch Seed 11 / Seed 23!)
new_dev_hits = [nh for nh in new_hits if nh["asset_id"] in DEV55_IDS]
print(f"\n=== 1C: REVERSE ALPHA REMOVAL ON NEW DEV55 HITS ({len(new_dev_hits)}) ===")
rem_dir = ROOT / "reports" / "validation" / "pass13_faint_sparkles"
for nh in new_dev_hits:
    aid = nh["asset_id"]
    img = cv2.imread(rows_by_id[aid]["original_path"])
    hits, _ = eng.detect_gemini_sparkles(img)
    h0 = max(hits, key=lambda x: x["ncc_score"])
    bx, by, bw, bh = int(h0["x"]), int(h0["y"]), int(h0["width"]), int(h0["height"])
    cleaned, diag_r = eng.reverse_alpha_with_ring_cleanup(img, h0)
    # Check outside-mask diff == 0
    mask = eng.get_sparkle_inpaint_mask(img.shape[:2], bx, by, bw, bh, dilate_px=3) > 0
    outside_diff = int(np.count_nonzero(np.any(img != cleaned, axis=2) & (~mask)))
    # Measure residual correlation on cleaned patch inside exact box
    clean_patch = cleaned[by:by+bh, bx:bx+bw]
    clean_gray = cv2.cvtColor(clean_patch, cv2.COLOR_BGR2GRAY).astype(np.float32)
    tpl = eng._sparkle_tpl
    u_after = float(cv2.matchTemplate(clean_gray, tpl, cv2.TM_CCOEFF_NORMED)[0, 0])
    _, sc_after, _ = eng.evaluate_patch_gates(clean_patch, h0["corner"], canonical_br=True)
    # Also compute residual_drop from diag_r
    print(f"  #{aid:3d} ({nh['corner']}, pre_score={nh['ncc_score']:.4f}): diag={diag_r} u_after={u_after:.4f} gated_after={sc_after:.4f} outside_diff_px={outside_diff}")
    # Save 6x before/after crop
    b_crop = cv2.resize(img[by:by+bh, bx:bx+bw], (bw*6, bh*6), interpolation=cv2.INTER_NEAREST)
    a_crop = cv2.resize(clean_patch, (bw*6, bh*6), interpolation=cv2.INTER_NEAREST)
    diff_vis = cv2.resize(np.clip(np.abs(img[by:by+bh, bx:bx+bw].astype(np.int16) - clean_patch.astype(np.int16)) * 6, 0, 255).astype(np.uint8), (bw*6, bh*6), interpolation=cv2.INTER_NEAREST)
    panel = np.hstack([b_crop, a_crop, diff_vis])
    res_pct = diag_r.get("residual_drop_ratio", 0.0) * 100.0 if isinstance(diag_r, dict) else 0.0
    cv2.putText(panel, f"ID #{aid} pre={nh['ncc_score']:.3f} | post | 6x diff (drop={res_pct:.1f}%)", (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 255), 2)
    cv2.imwrite(str(rem_dir / f"id_{aid}_removal_6x.png"), panel)

# 4. 1(d): Stamped-sparkle recall test (10 clean corners x 4 opacities in TEMP folder, cleaned up after)
print("\n=== 1D: STAMPED SPARKLE RECALL SUITE (10 CLEAN CORNERS x 10/20/30/40%) ===")
alpha_tpl = eng._sparkle_alpha
alpha_norm = np.clip(alpha_tpl / float(np.max(alpha_tpl)), 0.0, 1.0)
th0, tw0 = eng._sparkle_tpl.shape
tmp_dir = Path(tempfile.mkdtemp(prefix="pass13_sparkle_recall_"))
try:
    for op in [0.10, 0.20, 0.30, 0.40]:
        detected = 0
        removed = 0
        missed = 0
        miss_details = []
        for idx, (aid, fl) in enumerate(CLEAN10_SMOOTH):
            temp_id = f"tmp_sp_{int(op*100)}_{idx}"
            base = cv2.flip(cv2.imread(rows_by_id[aid]["original_path"]), fl)
            h, w = base.shape[:2]
            cx, cy = w - 166, h - 166
            a = (alpha_norm * op)[..., None]
            roi = base[cy:cy+th0, cx:cx+tw0].astype(np.float32)
            base[cy:cy+th0, cx:cx+tw0] = np.clip(roi * (1.0 - a) + 255.0 * a, 0, 255).astype(np.uint8)
            tmp_path = tmp_dir / f"{temp_id}.png"
            cv2.imwrite(str(tmp_path), base)
            loaded = cv2.imread(str(tmp_path))
            hits, _ = eng.detect_gemini_sparkles(loaded)
            br_hits = [h_it for h_it in hits if h_it["corner"] == "Bottom-Right"]
            if not br_hits:
                missed += 1
                miss_details.append((temp_id, aid))
            else:
                detected += 1
                h0 = max(br_hits, key=lambda x: x["ncc_score"])
                cleaned, diag_r = eng.reverse_alpha_with_ring_cleanup(loaded, h0)
                if diag_r.get("removed", False) or diag_r.get("accepted", False) or diag_r.get("residual_drop_ratio", 0.0) >= 0.50:
                    removed += 1
        print(f"  opacity={int(op*100):2d}%: detected={detected}/10 removed={removed}/10 missed={missed}/10 fails={miss_details}")
finally:
    shutil.rmtree(tmp_dir, ignore_errors=True)
    print(f"Cleaned up temp folder: exists={tmp_dir.exists()}")
