"""Post-run verification for Pass 13 Parts 2, 3, 5 + config_snapshot_pre_eval_v7.json."""
import datetime
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.transparency_engine import (
    assess_checkerboard_edge_safety,
    detect_checkerboard_background,
    save_checkerboard_edge_crop_3x,
    TransparencyEngine,
)
from core.processors.background_processor import BackgroundProcessor

CHECKERBOARD_IDS = [3, 20, 23, 37, 86, 141]
COLLECTION_IDS = [26, 27, 65]
ALL_9_PARENTS = CHECKERBOARD_IDS + COLLECTION_IDS

with open(ROOT / "reports" / "validation" / "pass13_results_15.json", "r", encoding="utf-8") as f:
    r15 = json.load(f)
with open(ROOT / "reports" / "validation" / "pass13_results_40_dev.json", "r", encoding="utf-8") as f:
    r40 = json.load(f)
P13 = {int(x["asset_id"]): x for x in (r15 + r40)}

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
parents_db = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM assets WHERE id <= 161").fetchall()}

# Merge OCR cache backup back for non-DEV55 keys without overwriting fresh Pass 13 entries
ocr_cur_p = ROOT / "data" / "ocr_cache.json"
ocr_bak_p = ROOT / "scratch" / "ocr_cache_backup_pre_pass13.json"
if ocr_cur_p.exists() and ocr_bak_p.exists():
    cur_c = json.loads(ocr_cur_p.read_text(encoding="utf-8"))
    bak_c = json.loads(ocr_bak_p.read_text(encoding="utf-8"))
    added = 0
    for k, v in bak_c.items():
        if k not in cur_c:
            cur_c[k] = v
            added += 1
    ocr_cur_p.write_text(json.dumps(cur_c), encoding="utf-8")
    ocr_bak_p.unlink()
    print(f"Merged {added} prior OCR cache keys into warm ocr_cache.json (total={len(cur_c)})")

print("\n=== PART 2 FINAL: CHECKERBOARD OBJECT-EDGE SAFETY ON PASS 13 OUTPUTS ===")
edge_dir = ROOT / "reports" / "validation" / "pass13_checkerboard_edges"
edge_dir.mkdir(parents=True, exist_ok=True)
cb_safety_rows = []
for aid in CHECKERBOARD_IDS:
    sr = P13[aid]["step_results"]
    bg_m = sr.get("background_removal", {}).get("metadata", {})
    wm_out = sr.get("watermark_cleanup", {}).get("output_path")
    pre_cb_path = wm_out if (wm_out and Path(wm_out).exists()) else parents_db[aid]["original_path"]
    post_cb_path = bg_m.get("transparent_path")
    img_pre = cv2.imread(pre_cb_path, cv2.IMREAD_COLOR)
    rgba_post = cv2.imread(post_cb_path, cv2.IMREAD_UNCHANGED)
    _, _, tones = detect_checkerboard_background(img_pre)
    safety = assess_checkerboard_edge_safety(img_pre, rgba_post, tones)
    t_lo = float(np.median([t[0] for t in tones])) if tones else 160.0
    t_hi = float(np.median([t[1] for t in tones])) if tones else 215.0
    crop_blobs = list(safety["enclosed_blobs"])
    if aid == 37 and not crop_blobs:
        # Target metallic dial bezel (2541, 1296) specifically to visually verify rim stayed sealed!
        crop_blobs = [{"x": 2541, "y": 1270, "w": 60, "h": 60, "area": 0, "fg_perim_frac": 0.0}]
    cpath = edge_dir / f"final_id_{aid}_3x.png"
    save_checkerboard_edge_crop_3x(
        img_pre, rgba_post, cpath, crop_blobs, t_low=t_lo, t_high=t_hi, title_prefix=f"ID #{aid} Pass13"
    )
    print(
        f"  #{aid:3d}: bg_pct={bg_m.get('checkerboard_removed_pct')} "
        f"near_light={safety['near_border_light_changed_px']} "
        f"enclosed_leak={safety['enclosed_light_leak_px']} "
        f"holes={safety['interior_holes_count']} ({safety['interior_holes_px']}px) "
        f"guard={safety['cb_edge_guard_triggered']}"
    )
    cb_safety_rows.append({"asset_id": aid, **safety, "final_crop_3x": str(cpath)})

# Prove guard fires cleanly on raw uncleaned #37 in a temp folder (deleted right after)
tmp_cb_dir = Path(tempfile.mkdtemp(prefix="pass13_cb_guard_"))
try:
    te = TransparencyEngine()
    ok_g, meta_g, _ = te.remove_checkerboard_background(Path(parents_db[37]["original_path"]), tmp_cb_dir / "raw37_cb.png")
    print(f"  Guard trigger check (uncleaned raw #37): ok={ok_g} triggered={meta_g.get('cb_edge_guard_triggered')} enclosed_leak={meta_g.get('enclosed_light_leak_px')}px crop_exists={bool(meta_g.get('cb_edge_guard_crop') and Path(meta_g['cb_edge_guard_crop']).exists())}")
finally:
    shutil.rmtree(tmp_cb_dir, ignore_errors=True)

print("\n=== PART 3: CHILD CUTOUT QUALITY AUDIT (9 SPLIT SHEETS) ===")
audit_dir = ROOT / "reports" / "validation" / "pass13_children_audit"
audit_dir.mkdir(parents=True, exist_ok=True)
all_children_9 = []

for aid in ALL_9_PARENTS:
    sp_m = P13[aid]["step_results"].get("splitter", {}).get("metadata", {})
    # Query DB children + extracted_assets joined
    ch_rows = conn.execute(
        """
        SELECT a.id as child_id, a.filename, a.current_path, a.width, a.height,
               a.pipeline_status, a.pipeline_confidence, a.confidence_score,
               ea.output_path, ea.source_region_id
        FROM assets a
        LEFT JOIN extracted_assets ea ON ea.output_path = a.original_path OR ea.source_asset_id = a.parent_asset_id
        WHERE a.parent_asset_id = ?
        GROUP BY a.id
        ORDER BY a.id ASC
        """,
        (aid,),
    ).fetchall()
    # Read regions from collection_regions for this parent
    reg_rows = conn.execute(
        "SELECT id, x, y, width, height, region_type FROM collection_regions WHERE asset_id = ? ORDER BY id ASC",
        (aid,),
    ).fetchall()
    img_p = cv2.imread(parents_db[aid]["original_path"])
    ph, pw = img_p.shape[:2]
    vis = img_p.copy()
    tiny_list = []
    border_list = []
    for idx_r, rr in enumerate(reg_rows, start=1):
        rx, ry, rw, rh = int(rr["x"]), int(rr["y"]), int(rr["width"]), int(rr["height"])
        cv2.rectangle(vis, (rx, ry), (rx + rw, ry + rh), (0, 200, 0), 4)
        cv2.putText(vis, str(idx_r), (rx + 6, ry + 32), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 3)
        ar = (rw * rh) / float(pw * ph)
        if rx <= 2 or ry <= 2 or (rx + rw) >= (pw - 2) or (ry + rh) >= (ph - 2):
            border_list.append((idx_r, rx, ry, rw, rh))
        if ar < 0.008 or rw < 28 or rh < 28:
            tiny_list.append((idx_r, rw, rh, round(ar, 4)))

    # Save 50% scaled annotated parent sheet for visual expectation verification
    vis_sm = cv2.resize(vis, (pw // 2, ph // 2), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(audit_dir / f"parent_{aid}_boxes.png"), vis_sm)

    verdict_counts = dict(Counter(r["pipeline_status"] for r in ch_rows))
    disc_cnt = sp_m.get("discarded_fragments", 0)
    print(
        f"  Parent #{aid:3d}: kept_children={len(ch_rows)} (regs={len(reg_rows)}) disc_frags={disc_cnt} "
        f"verdicts={verdict_counts} border_touch={len(border_list)} tiny(<0.8%)={len(tiny_list)} "
        f"min_conf={min([float(r['pipeline_confidence'] or r['confidence_score'] or 0) for r in ch_rows], default=0):.1f}"
    )

    for r in ch_rows:
        p_child = Path(r["current_path"]) if r["current_path"] and Path(r["current_path"]).exists() else Path(r["output_path"] or "")
        conf_val = float(r["pipeline_confidence"] if r["pipeline_confidence"] is not None else (r["confidence_score"] or 0.0))
        all_children_9.append({
            "parent_id": aid,
            "child_id": r["child_id"],
            "filename": r["filename"],
            "path": str(p_child),
            "width": r["width"],
            "height": r["height"],
            "verdict": r["pipeline_status"],
            "confidence": conf_val,
        })

# Build contact sheet of 20 lowest-confidence children
lowest20 = sorted(all_children_9, key=lambda c: (c["confidence"], c["child_id"]))[:20]
print(f"\nTotal children across 9 sheets: {len(all_children_9)} | 20 Lowest Confidence:")
cols_g, rows_g = 5, 4
cell_w, cell_h = 260, 260
canvas = np.full((rows_g * cell_h, cols_g * cell_w, 3), 38, dtype=np.uint8)
for idx, ch in enumerate(lowest20):
    print(f"  [{idx+1:2d}] parent=#{ch['parent_id']:3d} child=#{ch['child_id']:4d} conf={ch['confidence']:5.1f} verdict={ch['verdict']} {ch['width']}x{ch['height']} {ch['filename']}")
    img_c = cv2.imread(ch["path"], cv2.IMREAD_UNCHANGED)
    r_idx, c_idx = divmod(idx, cols_g)
    x0, y0 = c_idx * cell_w, r_idx * cell_h
    if img_c is not None:
        if len(img_c.shape) == 3 and img_c.shape[2] == 4:
            af = img_c[:, :, 3:4].astype(np.float32) / 255.0
            rgb = np.clip(img_c[:, :, :3].astype(np.float32) * af + 45.0 * (1.0 - af), 0, 255).astype(np.uint8)
        else:
            rgb = img_c[:, :, :3]
        ih, iw = rgb.shape[:2]
        sc = min((cell_w - 20) / max(1, iw), (cell_h - 46) / max(1, ih))
        nw, nh = max(1, int(iw * sc)), max(1, int(ih * sc))
        res_c = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA)
        px = x0 + (cell_w - nw) // 2
        py = y0 + 10 + (cell_h - 46 - nh) // 2
        canvas[py:py+nh, px:px+nw] = res_c
    cv2.rectangle(canvas, (x0+2, y0+2), (x0+cell_w-2, y0+cell_h-2), (90, 90, 90), 1)
    cv2.putText(canvas, f"#{idx+1} P#{ch['parent_id']} C#{ch['child_id']} ({ch['confidence']:.1f}%)", (x0 + 8, y0 + cell_h - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
    cv2.putText(canvas, f"{ch['verdict']} {ch['width']}x{ch['height']}", (x0 + 8, y0 + cell_h - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (200, 220, 200), 1)

contact_path = audit_dir / "lowest20_children_contact.png"
cv2.imwrite(str(contact_path), canvas)
print(f"Saved lowest-20 children contact sheet: {contact_path}")

print("\n=== PART 5: LABELS & HEADLESS REVIEW QUEUE CHECK ===")
gt_counts = [tuple(r) for r in conn.execute(
    "SELECT candidate_type, labeled_by, user_label, source, COUNT(*) FROM ground_truth GROUP BY candidate_type, labeled_by, user_label, source"
).fetchall()]
human_cnt = conn.execute("SELECT COUNT(*) FROM ground_truth WHERE labeled_by = 'human'").fetchone()[0]
conn.close()
print("DB ground_truth breakdown:", gt_counts)
print("DB labeled_by='human' count:", human_cnt)

# Headless queue test
from PySide6.QtWidgets import QApplication
from ui.views.candidate_review_queue import CandidateReviewQueueWidget
app = QApplication.instance() or QApplication([])
w = CandidateReviewQueueWidget()
w.load_unverified_sparkles()
n_sparkles = len(getattr(w, "candidates", []))
w.load_text_inpaints()
n_text_inpaints = len(getattr(w, "candidates", []))
w.load_scene_text_flags()
n_scene_flags = len(getattr(w, "candidates", []))
print(f"Headless CandidateReviewQueueWidget loaded: unverified_sparkles={n_sparkles}, text_inpaints={n_text_inpaints}, scene_text_flags={n_scene_flags}")

# Evaluate metrics script
eval_res = subprocess.run([sys.executable, str(ROOT / "scripts" / "evaluate_detector_metrics.py")], capture_output=True, text=True)
print("evaluate_detector_metrics.py output:\n" + eval_res.stdout.strip())

# Save config_snapshot_pre_eval_v7.json
with open(ROOT / "reports" / "validation" / "config_snapshot_pre_eval_v6.json", "r", encoding="utf-8") as f:
    snap = json.load(f)
snap["timestamp"] = datetime.datetime.now().astimezone().isoformat()
snap["tag_target"] = "pre-eval-v7"
snap["git"]["base_commit_before_tag"] = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT)).decode().strip()
snap["pipeline_configuration"]["classifier_version"] = "3.3.0"
snap["pipeline_configuration"]["watermark_engine_version"] = "3.4.0"
snap["processor_thresholds"]["watermark_processor"].update({
    "sparkle_ncc_threshold_canonical_br": 0.25,
    "canonical_min_nonwhite_frac": 0.08,
    "canonical_subtle_uniform_u_min": 0.58,
    "canonical_nodark_studio_floor_min": 0.55,
})
snap["processor_thresholds"]["background_removal"] = {
    "checkerboard_light_edge_guard_px": 120,
    "checkerboard_interior_hole_guard_px": 64,
    "enclosed_fg_perimeter_min_frac": 0.55,
}
snap["processor_thresholds"]["classification"]["ui_asset_detector"] = {
    "enabled": True,
    "max_fg_frac": 0.85,
    "min_short_inside_ocr": 5,
    "min_inside_ocr_ratio": 0.50,
}
snap["processor_thresholds"]["text_processor"]["ui_text_policy"] = "log_only_non_blocking_no_inpaint"
with open(ROOT / "reports" / "validation" / "config_snapshot_pre_eval_v7.json", "w", encoding="utf-8") as f:
    json.dump(snap, f, indent=2)
print("Saved reports/validation/config_snapshot_pre_eval_v7.json")
