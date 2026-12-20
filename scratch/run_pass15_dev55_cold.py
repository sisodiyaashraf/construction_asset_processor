"""Run Pass 15 cold DEV55 benchmark (15 targets + 40 dev, NEVER Seed 11 or Seed 23).
Clears data/ocr_cache.json and data/classification_cache.json (backing up ocr_cache first)
for a 100% cold benchmark, then produces all Pass 15 audit sheets, workload tables,
speed split, 161-image sparkle audit, queue checks, diffs vs Pass 13 & Pass 14, and SHA-256 check.
"""
import hashlib
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Step 0: Backup and delete caches BEFORE importing engines
ocr_cache_path = ROOT / "data" / "ocr_cache.json"
ocr_backup_path = ROOT / "scratch" / "ocr_cache_backup_pre_pass15.json"
cls_cache_path = ROOT / "data" / "classification_cache.json"

if ocr_cache_path.exists():
    shutil.copy2(ocr_cache_path, ocr_backup_path)
    ocr_cache_path.unlink()
    print(f"Backed up {ocr_cache_path.name} -> {ocr_backup_path.name} and deleted for 100% cold OCR run", flush=True)
if cls_cache_path.exists():
    cls_cache_path.unlink()
    print(f"Deleted {cls_cache_path.name} for 100% cold classification run", flush=True)

from core.pipeline_engine import PipelineEngine, PipelineProfile
from core.watermark_engine import WatermarkDetectionEngine

SEED23_IDS = {83, 92, 93, 110, 129, 140, 148}

p13_15 = json.load(open(ROOT / "reports/validation/pass13_results_15.json", encoding="utf-8"))
p13_40 = json.load(open(ROOT / "reports/validation/pass13_results_40_dev.json", encoding="utf-8"))
p14_15 = json.load(open(ROOT / "reports/validation/pass14_results_15.json", encoding="utf-8"))
p14_40 = json.load(open(ROOT / "reports/validation/pass14_results_40_dev.json", encoding="utf-8"))
p13_map = {int(x["asset_id"]): x for x in (p13_15 + p13_40)}
p14_map = {int(x["asset_id"]): x for x in (p14_15 + p14_40)}

IDS_15 = [int(x["asset_id"]) for x in p14_15]
IDS_40 = [int(x["asset_id"]) for x in p14_40]
DEV55_IDS = IDS_15 + IDS_40
assert len(IDS_15) == 15 and len(IDS_40) == 40
assert set(DEV55_IDS).isdisjoint(SEED23_IDS), "Overlap with Seed 23 forbidden!"

conn = sqlite3.connect(str(ROOT / "data/assets.db"))
conn.row_factory = sqlite3.Row
rows_by_id = {
    int(r["id"]): dict(r)
    for r in conn.execute("SELECT * FROM assets WHERE id <= 161 AND parent_asset_id IS NULL ORDER BY id ASC").fetchall()
}
conn.close()

pe = PipelineEngine(PipelineProfile.get_preset("Balanced"))

results_15 = []
results_40 = []
t_all0 = time.perf_counter()

for idx, aid in enumerate(DEV55_IDS, start=1):
    asset = dict(rows_by_id[aid])
    t0 = time.perf_counter()
    res = pe.run_asset(asset, force=True)
    dt = round(time.perf_counter() - t0, 4)

    conn = sqlite3.connect(str(ROOT / "data/assets.db"))
    conn.row_factory = sqlite3.Row
    ch_rows = conn.execute(
        "SELECT filter_verdict, pipeline_status FROM assets WHERE parent_asset_id = ?", (aid,)
    ).fetchall()
    conn.close()
    ch_counts = dict(Counter((r["filter_verdict"] or r["pipeline_status"] or "UNKNOWN") for r in ch_rows))
    res["children_counts"] = ch_counts
    print(
        f"[{idx:2d}/55] #{aid:3d} {asset['filename']:46s} "
        f"P14={p14_map[aid]['verdict']:14s} -> P15={res['verdict']:14s} "
        f"conf={res['confidence']:5.1f} flags={res['active_risk_flags']} ({dt:.1f}s)",
        flush=True,
    )
    if aid in set(IDS_15):
        results_15.append(res)
    else:
        results_40.append(res)

wall_sec = round(time.perf_counter() - t_all0, 2)
all_res = results_15 + results_40

out_dir = ROOT / "reports" / "validation"
audit_dir = out_dir / "pass15_audits"
audit_dir.mkdir(parents=True, exist_ok=True)
(out_dir / "pass15_results_15.json").write_text(json.dumps(results_15, indent=2, default=str), encoding="utf-8")
(out_dir / "pass15_results_40_dev.json").write_text(json.dumps(results_40, indent=2, default=str), encoding="utf-8")

# --- 1. Timing & Sub-component Split ---
totals = [float(r.get("timings", {}).get("total_sec", 0.0)) for r in all_res]
step_keys = [
    "classification", "watermark_cleanup", "background_removal", "text_cleanup",
    "splitter", "edge_cleanup", "dedupe", "renaming", "validate"
]
step_totals = {k: round(sum(float(r.get("timings", {}).get(k, 0.0)) for r in all_res), 2) for k in step_keys}
sum_steps = max(1e-6, sum(step_totals.values()))
step_shares = {k: {"sec": v, "share_pct": round(100.0 * v / sum_steps, 2)} for k, v in sorted(step_totals.items(), key=lambda kv: kv[1], reverse=True)}

ch_bg_tot = round(sum(float(r.get("step_results", {}).get("splitter", {}).get("metadata", {}).get("child_bg_sec", 0.0)) for r in all_res), 2)
ch_edge_tot = round(sum(float(r.get("step_results", {}).get("splitter", {}).get("metadata", {}).get("child_edge_sec", 0.0)) for r in all_res), 2)
ch_val_tot = round(sum(float(r.get("step_results", {}).get("splitter", {}).get("metadata", {}).get("child_val_sec", 0.0)) for r in all_res), 2)
ch_ocr_tot = round(sum(float(r.get("step_results", {}).get("splitter", {}).get("metadata", {}).get("child_ocr_sec", 0.0)) for r in all_res), 2)
sp_det_tot = round(sum(float(r.get("step_results", {}).get("splitter", {}).get("metadata", {}).get("splitter_detect_sec", 0.0)) for r in all_res), 2)
ocr_checked_tot = sum(int(r.get("step_results", {}).get("splitter", {}).get("metadata", {}).get("ocr_checked_children", 0)) for r in all_res)
ocr_skipped_tot = sum(int(r.get("step_results", {}).get("splitter", {}).get("metadata", {}).get("ocr_skipped_children", 0)) for r in all_res)

cold_stats = {
    "n": len(all_res),
    "wall_sec": wall_sec,
    "sum_asset_sec": round(sum(totals), 2),
    "total_min": round(sum(totals) / 60.0, 2),
    "mean_sec": round(float(np.mean(totals)), 2),
    "median_sec": round(float(np.median(totals)), 2),
    "p90_sec": round(float(np.percentile(totals, 90)), 2),
    "max_sec": round(float(np.max(totals)), 2),
    "extrapolated_161_sec": round(float(np.mean(totals)) * 161.0, 2),
    "extrapolated_161_min": round(float(np.mean(totals)) * 161.0 / 60.0, 2),
    "step_shares": step_shares,
    "functional_split_sec": {
        "ocr_total_est_sec": round(step_totals["text_cleanup"] + ch_ocr_tot + step_totals["classification"], 2),
        "text_cleanup_sec": step_totals["text_cleanup"],
        "classification_sec": step_totals["classification"],
        "child_ocr_sec": ch_ocr_tot,
        "child_ocr_checked_vs_skipped": f"{ocr_checked_tot} checked / {ocr_skipped_tot} skipped",
        "background_removal_total_sec": round(step_totals["background_removal"] + ch_bg_tot, 2),
        "parent_bg_removal_sec": step_totals["background_removal"],
        "child_bg_removal_sec": ch_bg_tot,
        "splitting_sec": round(step_totals["splitter"] - ch_bg_tot - ch_val_tot - ch_ocr_tot, 2),
        "splitter_total_sec": step_totals["splitter"],
        "splitter_detect_sec": sp_det_tot,
        "child_edge_cleanup_sec": ch_edge_tot,
        "validation_total_sec": round(step_totals["validate"] + ch_val_tot, 2),
        "parent_validate_sec": step_totals["validate"],
        "child_val_sec": ch_val_tot,
    },
}

# --- 2. Child Severity Tiers, Tile Workload & Stratified Contact Sheet ---
all_children = []
all_missed = []
for r in all_res:
    aid = int(r["asset_id"])
    sp_m = r.get("step_results", {}).get("splitter", {}).get("metadata", {})
    if not sp_m:
        continue
    for ch in sp_m.get("child_assets", []):
        all_children.append({**ch, "parent_id": aid, "parent_filename": r["filename"]})
    for mo in sp_m.get("possibly_missed_objects", []):
        all_missed.append({**mo, "parent_id": aid, "parent_filename": r["filename"]})

blocking_kids = [c for c in all_children if c.get("severity_tier") == "blocking"]
advisory_kids = [c for c in all_children if c.get("severity_tier") == "advisory"]
clean_kids = [c for c in all_children if c.get("severity_tier") == "clean"]

def _render_cutout_rgb(path_str: str) -> np.ndarray:
    im = cv2.imread(path_str, cv2.IMREAD_UNCHANGED)
    if im is None:
        return np.full((120, 120, 3), 40, dtype=np.uint8)
    if len(im.shape) == 3 and im.shape[2] == 4:
        af = im[:, :, 3:4].astype(np.float32) / 255.0
        return np.clip(im[:, :, :3].astype(np.float32) * af + 40.0 * (1.0 - af), 0, 255).astype(np.uint8)
    return im[:, :, :3]

# Stratified child contact sheet (2b): 12 random per band (<70, 70-80, 80-85, 85-90, >=90)
rng_strat = random.Random(15)
bands_def = [("<70", 0.0, 70.0), ("70-80", 70.0, 80.0), ("80-85", 80.0, 85.0), ("85-90", 85.0, 90.0), (">=90", 90.0, 101.0)]
strat_tiles_manifest = []
strat_imgs = []
band_stats = {}
tile_num = 0
for bname, lo, hi in bands_def:
    sub = [c for c in all_children if lo <= float(c["confidence"]) < hi]
    if sub:
        band_stats[bname] = {
            "count": len(sub),
            "pct": round(100.0 * len(sub) / max(1, len(all_children)), 2),
            "med_sharpness": round(float(np.median([c["signals"]["alpha_edge_sharpness"] for c in sub])), 1),
            "med_halo": round(float(np.median([c["signals"]["halo_score"] for c in sub])), 1),
            "med_smooth": round(float(np.median([c["signals"]["mask_smoothness"] for c in sub])), 1),
            "med_size_sib": round(float(np.median([c["signals"]["size_vs_siblings"] for c in sub])), 2),
        }
    else:
        band_stats[bname] = {"count": 0, "pct": 0.0}
    sampled = sub if len(sub) <= 12 else rng_strat.sample(sub, 12)
    for c in sampled:
        tile_num += 1
        rgb = _render_cutout_rgb(c["final_path"])
        ih, iw = rgb.shape[:2]
        sc = min(196.0 / max(1, iw), 124.0 / max(1, ih))
        cell = np.full((176, 210, 3), 36, dtype=np.uint8)
        rr = cv2.resize(rgb, (max(1, int(iw * sc)), max(1, int(ih * sc))), interpolation=cv2.INTER_AREA)
        nh, nw = rr.shape[:2]
        cell[(130 - nh) // 2 : (130 - nh) // 2 + nh, (210 - nw) // 2 : (210 - nw) // 2 + nw] = rr
        sg = c["signals"]
        cv2.putText(cell, f"#{tile_num} [{bname}] P{c['parent_id']}#{c['index']} {c['confidence']:.1f}%", (4, 148), cv2.FONT_HERSHEY_SIMPLEX, 0.39, (0, 255, 255), 1)
        cv2.putText(cell, f"sh={sg['alpha_edge_sharpness']:.0f} ha={sg['halo_score']:.0f} sm={sg['mask_smoothness']:.0f} sz={sg['size_vs_siblings']:.2f}", (4, 166), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (220, 220, 220), 1)
        strat_imgs.append(cell)
        strat_tiles_manifest.append({
            "asset_id": c["child_id"],
            "parent_asset_id": c["parent_id"],
            "candidate_type": "child_cutout_tile",
            "band": bname,
            "tile_number": tile_num,
            "filename": Path(c["final_path"]).name,
            "crop_path": c["final_path"],
            "box_x": 0, "box_y": 0, "box_w": c["width"], "box_h": c["height"],
            "score": f"#{tile_num} [{bname}] conf={c['confidence']:.2f}% | sh={sg['alpha_edge_sharpness']} ha={sg['halo_score']} sm={sg['mask_smoothness']} sz={sg['size_vs_siblings']}",
        })

cols_st = 6
rows_st = (len(strat_imgs) + cols_st - 1) // cols_st
while len(strat_imgs) < rows_st * cols_st:
    strat_imgs.append(np.full((176, 210, 3), 24, dtype=np.uint8))
cv2.imwrite(str(audit_dir / "stratified_child_calibration_sheet.png"), np.vstack([np.hstack(strat_imgs[r * cols_st : (r + 1) * cols_st]) for r in range(rows_st)]))
(audit_dir / "stratified_child_tiles.json").write_text(json.dumps(strat_tiles_manifest, indent=2), encoding="utf-8")

# Render Pass 15 leftover_artifact contact sheet & quick-scan sheets
def _write_grid(items_list, out_name: Path, cols_g: int = 8, tag_fn=None):
    tiles = []
    for idx_t, c in enumerate(items_list, 1):
        p = c.get("artifact_crop") if (c.get("artifact_crop") and Path(c["artifact_crop"]).exists()) else c["final_path"]
        rgb = _render_cutout_rgb(p) if not str(p).endswith("_artifact.png") else cv2.imread(str(p))
        if rgb is None:
            rgb = np.full((120, 120, 3), 40, dtype=np.uint8)
        ih, iw = rgb.shape[:2]
        sc = min(156.0 / max(1, iw), 116.0 / max(1, ih))
        cell = np.full((150, 170, 3), 36, dtype=np.uint8)
        rr = cv2.resize(rgb, (max(1, int(iw * sc)), max(1, int(ih * sc))), interpolation=cv2.INTER_AREA)
        nh, nw = rr.shape[:2]
        cell[(120 - nh) // 2 : (120 - nh) // 2 + nh, (170 - nw) // 2 : (170 - nw) // 2 + nw] = rr
        lbl = tag_fn(idx_t, c) if tag_fn else f"{idx_t}. P{c['parent_id']}#{c['index']} {c['confidence']:.1f}%"
        cv2.putText(cell, lbl[:27], (4, 140), cv2.FONT_HERSHEY_SIMPLEX, 0.37, (0, 255, 255), 1)
        tiles.append(cell)
    if not tiles:
        return
    rows_g = (len(tiles) + cols_g - 1) // cols_g
    while len(tiles) < rows_g * cols_g:
        tiles.append(np.full((150, 170, 3), 24, dtype=np.uint8))
    cv2.imwrite(str(out_name), np.vstack([np.hstack(tiles[r * cols_g : (r + 1) * cols_g]) for r in range(rows_g)]))

art_p15 = [c for c in all_children if "leftover_artifact" in (c.get("blocking_flags") or [])]
sm_p15 = [c for c in all_children if c.get("small_item")]
lc_adv_p15 = [c for c in all_children if "low_confidence" in (c.get("advisory_flags") or [])]
_write_grid(art_p15, audit_dir / "pass15_leftover_artifact_contact.png", cols_g=5)
_write_grid(sm_p15, audit_dir / "small_items_dev55_108_quickscan.png", cols_g=12)
_write_grid(lc_adv_p15, audit_dir / "advisory_low_conf_quickscan.png", cols_g=14)

# --- 3. Sparkle Removals Bounds + Full 161 Scan ---
bound_rows = []
bound_strips = []
all_dev_sparkles = []
for r in all_res:
    aid = int(r["asset_id"])
    wm = r.get("step_results", {}).get("watermark_cleanup", {})
    out_p = wm.get("output_path")
    for c in wm.get("metadata", {}).get("candidates", []):
        k = float(c.get("k_est", 1.0))
        dx, dy = c.get("shift", [0, 0])
        at_bound = (c.get("removal_method") != "flagged_not_removed_low_sym") and (
            (k <= 0.751) or (k >= 1.149) or (abs(dx) >= 2) or (abs(dy) >= 2)
        )
        rec_sp = {
            "asset_id": aid,
            "score_before": c.get("score_before"),
            "score_after": c.get("score_after"),
            "k_est": k,
            "shift": [dx, dy],
            "sigma": c.get("sigma", 0.0),
            "at_bound": at_bound,
            "removal_method": c.get("removal_method"),
            "visible_trace": bool(c.get("visible_trace", False)),
            "signed_scores": c.get("signed_scores"),
        }
        all_dev_sparkles.append(rec_sp)
        if at_bound:
            bound_rows.append(rec_sp)
            bx, by, bw, bh = int(c["x"]), int(c["y"]), int(c["width"]), int(c["height"])
            pre = cv2.imread(rows_by_id[aid]["original_path"])
            post = cv2.imread(out_p) if out_p and Path(out_p).exists() else pre
            p0 = pre[by:by+bh, bx:bx+bw]
            p1 = post[by:by+bh, bx:bx+bw]
            diff = np.clip(np.abs(p0.astype(np.int16) - p1.astype(np.int16)) * 5, 0, 255).astype(np.uint8)
            s = np.hstack([cv2.resize(p0, (324, 324), interpolation=cv2.INTER_NEAREST), cv2.resize(p1, (324, 324), interpolation=cv2.INTER_NEAREST), cv2.resize(diff, (324, 324), interpolation=cv2.INTER_NEAREST)])
            cv2.putText(s, f"#{aid} k={k:.2f} shift=[{dx:+d},{dy:+d}] sig={c.get('sigma',0.0)} sc={c.get('score_before',0):.3f}->{c.get('score_after',0):.3f}", (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (0, 255, 255), 2)
            bound_strips.append(s)
if bound_strips:
    cv2.imwrite(str(audit_dir / "pass15_adaptive_bounds_6x.png"), np.vstack(bound_strips))

wm_eng = WatermarkDetectionEngine()
hits_161_table = []
for aid in sorted(rows_by_id):
    im_o = cv2.imread(rows_by_id[aid]["original_path"])
    hs, _ = wm_eng.detect_gemini_sparkles(im_o)
    for h in hs:
        sd = h.get("structure_diag", {})
        hits_161_table.append({
            "asset_id": aid,
            "in_dev55": aid in set(DEV55_IDS),
            "score": round(float(h["ncc_score"]), 4),
            "route": sd.get("gate_route", "standard"),
            "would_be_removed": bool(h.get("should_remove", True)),
            "star_shape": sd.get("star_shape", {}),
        })

# --- 4. Verdicts, Workload Comparison & Diffs vs Pass 13 AND Pass 14 ---
verdicts_15 = dict(Counter(r["verdict"] for r in results_15))
verdicts_40 = dict(Counter(r["verdict"] for r in results_40))
verdicts_55 = dict(Counter(r["verdict"] for r in all_res))
nr_55 = [r for r in all_res if r["verdict"] == "NEEDS_REVIEW"]

def _summarize_workload(results_list):
    p_dec = sum(1 for r in results_list if r["verdict"] in ("NEEDS_REVIEW", "DUPLICATE_REVIEW"))
    c_grp = Counter()
    c_tot = 0
    for r in results_list:
        for ch in r.get("step_results", {}).get("splitter", {}).get("metadata", {}).get("child_assets", []):
            c_tot += 1
            if ch.get("verdict") != "GAME_READY":
                c_grp[ch.get("review_group") or "validation"] += 1
    return {"parent_decisions": p_dec, "children_total": c_tot, "blocking_child_tiles": sum(c_grp.values()), "child_tiles_by_reason": dict(c_grp)}

workload_before_p14 = _summarize_workload(p14_15 + p14_40)
workload_after_p15 = {
    "parent_decisions": sum(1 for r in all_res if r["verdict"] in ("NEEDS_REVIEW", "DUPLICATE_REVIEW")),
    "parent_verdicts": verdicts_55,
    "children_total": len(all_children),
    "blocking_child_tiles": len(blocking_kids),
    "blocking_child_by_reason": dict(Counter(c.get("review_group") or "validation" for c in blocking_kids)),
    "blocking_missed_region_tiles": sum(1 for m in all_missed if m.get("severity") == "blocking"),
    "advisory_child_tiles": len(advisory_kids),
    "advisory_child_by_reason": dict(Counter(f for c in advisory_kids for f in (c.get("advisory_flags") or []))),
    "advisory_missed_region_tiles": sum(1 for m in all_missed if m.get("severity") == "advisory"),
    "clean_children": len(clean_kids),
}

diffs_vs_p13, diffs_vs_p14 = [], []
for r in all_res:
    aid = int(r["asset_id"])
    v15, f15, c15 = r["verdict"], r.get("active_risk_flags", []), r.get("children_counts", {})
    if v15 != p13_map[aid]["verdict"] or sorted(f15) != sorted(p13_map[aid].get("active_risk_flags", [])) or c15 != p13_map[aid].get("children_counts", {}):
        diffs_vs_p13.append({"asset_id": aid, "p13_v": p13_map[aid]["verdict"], "p15_v": v15, "p13_f": p13_map[aid].get("active_risk_flags", []), "p15_f": f15, "p13_ch": p13_map[aid].get("children_counts", {}), "p15_ch": c15})
    if v15 != p14_map[aid]["verdict"] or sorted(f15) != sorted(p14_map[aid].get("active_risk_flags", [])) or c15 != p14_map[aid].get("children_counts", {}):
        diffs_vs_p14.append({"asset_id": aid, "p14_v": p14_map[aid]["verdict"], "p15_v": v15, "p14_f": p14_map[aid].get("active_risk_flags", []), "p15_f": f15, "p14_ch": p14_map[aid].get("children_counts", {}), "p15_ch": c15})

# --- 5. Merge non-DEV55 OCR cache & Check 161/161 SHA-256 + Labels + Headless Queues ---
if ocr_backup_path.exists():
    try:
        old_c = json.loads(ocr_backup_path.read_text(encoding="utf-8"))
        cur_c = json.loads(ocr_cache_path.read_text(encoding="utf-8")) if ocr_cache_path.exists() else {}
        if isinstance(old_c, dict) and isinstance(cur_c, dict):
            for k, v in old_c.items():
                if k not in cur_c:
                    cur_c[k] = v
            ocr_cache_path.write_text(json.dumps(cur_c), encoding="utf-8")
    except Exception as exc:
        print(f"Warn restoring OCR cache: {exc}", flush=True)

conn = sqlite3.connect(str(ROOT / "data/assets.db"))
conn.row_factory = sqlite3.Row
orig_rows = conn.execute("SELECT id, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL AND id <= 161 ORDER BY id ASC").fetchall()
gt_human = conn.execute("SELECT candidate_type, COUNT(*) FROM ground_truth WHERE labeled_by = 'human' GROUP BY candidate_type").fetchall()
gt_all = conn.execute("SELECT labeled_by, candidate_type, COUNT(*) FROM ground_truth GROUP BY labeled_by, candidate_type").fetchall()
conn.close()
verified = 0
bad_hashes = []
for orow in orig_rows:
    p = Path(orow["original_path"])
    h_now = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else "MISSING"
    if orow["file_hash"] and h_now != orow["file_hash"]:
        bad_hashes.append({"id": orow["id"], "expected": orow["file_hash"], "actual": h_now})
    else:
        verified += 1

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from ui.views.candidate_review_queue import CandidateReviewQueueWidget
app = QApplication.instance() or QApplication([])
wq = CandidateReviewQueueWidget()
wq.load_unverified_sparkles(); q_sp = len(wq._all_candidates)
wq.load_text_inpaints(); q_tx = len(wq._all_candidates)
wq.load_stratified_children(); q_st = len(wq._all_candidates)
wq.load_leftover_artifacts(); q_art = len(wq._all_candidates)
wq.load_advisory_quickscan(); q_qs = len(wq._all_candidates)
wq.load_small_items(); q_sm = len(wq._all_candidates)

summary = {
    "cold_timing": cold_stats,
    "verdicts_15": verdicts_15,
    "verdicts_40": verdicts_40,
    "verdicts_55": verdicts_55,
    "review_rate_55_pct": round(100.0 * len(nr_55) / len(all_res), 2),
    "workload_before_pass14": workload_before_p14,
    "workload_after_pass15": workload_after_p15,
    "child_conf_bands": band_stats,
    "sparkle_dev55": all_dev_sparkles,
    "sparkle_bounds_count": len(bound_rows),
    "sparkle_161_hits": hits_161_table,
    "human_labels": [tuple(x) for x in gt_human],
    "ground_truth_all": [tuple(x) for x in gt_all],
    "queue_counts": {"sparkles": q_sp, "text_inpaints": q_tx, "stratified_children": q_st, "leftover_artifacts": q_art, "quickscan_advisory": q_qs, "small_items": q_sm},
    "diffs_vs_pass13": diffs_vs_p13,
    "diffs_vs_pass14": diffs_vs_p14,
    "sha256_integrity": {"verified": verified, "total": len(orig_rows), "bad": bad_hashes},
}
(out_dir / "pass15_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

print("\n=== PASS 15 DEV55 COLD RUN COMPLETE ===", flush=True)
print("Verdicts 15:", verdicts_15, "| Verdicts 40:", verdicts_40, "| Verdicts 55:", verdicts_55, flush=True)
print("Workload Pass 14 vs Pass 15:", json.dumps({"before_p14": workload_before_p14, "after_p15": workload_after_p15}, indent=2), flush=True)
print("Child conf bands:", json.dumps(band_stats, indent=2), flush=True)
print("Cold timing:", json.dumps(cold_stats, indent=2), flush=True)
print("Queue counts:", summary["queue_counts"], "Human labels:", summary["human_labels"], flush=True)
print(f"Sparkle DEV bounds={len(bound_rows)}/{len(all_dev_sparkles)} | 161 hits={len(hits_161_table)} | SHA256={verified}/{len(orig_rows)} bad={len(bad_hashes)}", flush=True)
