"""
Pass 12 Full 55-Image Cold Validation Run, Per-Step Share Audit, Visual Crops, and SHA-256 Check.
Executed in a fresh Python process AFTER backing up & deleting data/ocr_cache.json.
Strictly NEVER runs Seed 11, Seed 23, or any new images.
"""

import hashlib
import json
import os
import shutil
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, ".")
from core.database import db
from core.pipeline_engine import PipelineEngine, PipelineProfile
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template

snap = json.load(open("reports/validation/config_snapshot_pre_eval_v5.json"))
TARGET_15 = list(snap["dataset_splits"]["target_15_ids"])
DEV_40 = list(snap["dataset_splits"]["pass_5_holdout_40_ids"])
SEED_11 = set(snap["dataset_splits"]["seed_11_CONTAMINATED_DO_NOT_USE"])
SEED_23 = set(snap["dataset_splits"]["seed_23_fresh_untouched_ids_FROZEN_DO_NOT_RUN"])
ALL_55 = TARGET_15 + DEV_40
assert not (set(ALL_55) & SEED_11)
assert not (set(ALL_55) & SEED_23)

p11_map = {
    r["asset_id"]: r
    for r in (
        json.load(open("reports/validation/pass11_results_15.json"))
        + json.load(open("reports/validation/pass11_results_40_dev.json"))
    )
}


def enrich_result(aid, res):
    with db.get_connection() as conn:
        children = conn.execute(
            "SELECT filter_verdict, COUNT(*) as cnt FROM assets WHERE parent_asset_id = ? GROUP BY filter_verdict",
            (aid,),
        ).fetchall()
    cc = {"ready": 0, "review": 0, "rejected": 0}
    for r in children:
        v = r["filter_verdict"] or ""
        if v == "GAME_READY":
            cc["ready"] += r["cnt"]
        elif v == "REJECTED":
            cc["rejected"] += r["cnt"]
        else:
            cc["review"] += r["cnt"]
    res["children_counts"] = cc
    rev_act = 1 if res["verdict"] in ("NEEDS_REVIEW", "DUPLICATE_REVIEW", "NEEDS_REGENERATE") else 0
    rev_act += cc["review"]
    res["review_actions_needed"] = rev_act
    res["prev_verdict_pass11"] = p11_map.get(aid, {}).get("verdict", "UNKNOWN")
    return res


def save_checkerboard_crop(aid, res, out_dir):
    a = db.get_asset(aid)
    orig = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    sr = res["step_results"]
    bg_out = sr.get("background_removal", {}).get("output_path")
    if not bg_out or not Path(bg_out).exists():
        return None
    rgba = cv2.imread(bg_out, cv2.IMREAD_UNCHANGED)
    if rgba is None or len(rgba.shape) < 3 or rgba.shape[2] < 4:
        return None
    alpha = rgba[:, :, 3]
    fg_m = alpha > 200
    bg_m = alpha < 25
    # Verify inside-object RGB diff vs original (using initial rgb before watermark/text if no other edits)
    # Wait: compare against watermark_cleanup output if present, else original, to isolate checkerboard removal diff!
    ref_p = sr.get("watermark_cleanup", {}).get("output_path") or a["original_path"]
    ref = cv2.imread(ref_p, cv2.IMREAD_COLOR)
    # Only check core foreground (eroded 2px from boundary to ignore 1px AA feather ring)
    core_fg = cv2.erode(fg_m.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    fg_diff = int(np.max(np.abs(rgba[:, :, :3][core_fg].astype(np.int16) - ref[:, :, :3][core_fg].astype(np.int16)))) if np.any(core_fg) else 0
    bg_pct = round(float(np.mean(bg_m) * 100.0), 2)

    # Render side-by-side composite over magenta matte with split cutout boxes
    comp_bg = np.full_like(orig, [255, 0, 255], dtype=np.float32)
    af = alpha[:, :, None].astype(np.float32) / 255.0
    vis_aft = np.clip(rgba[:, :, :3].astype(np.float32) * af + comp_bg * (1.0 - af), 0, 255).astype(np.uint8)
    chs = sr.get("splitter", {}).get("metadata", {}).get("child_assets", [])
    for c in chs:
        bb = c.get("bbox")
        if bb:
            x, y, bw, bh = bb
            cv2.rectangle(vis_aft, (x, y), (x + bw, y + bh), (0, 220, 0), 3)
    sc = min(1.0, 960.0 / orig.shape[1])
    tw, th = int(orig.shape[1] * sc), int(orig.shape[0] * sc)
    comb = np.hstack([cv2.resize(orig, (tw, th)), np.zeros((th, 4, 3), dtype=np.uint8), cv2.resize(vis_aft, (tw, th))])
    out_p = out_dir / f"id_{aid}_pass12_final_cb.png"
    cv2.imwrite(str(out_p), comb)
    return {
        "asset_id": aid,
        "bg_removed_pct": bg_pct,
        "core_object_rgb_diff": fg_diff,
        "split_count": len(chs),
        "crop_path": str(out_p),
    }


def main():
    ocr_cache_file = Path("data/ocr_cache.json")
    print(f"=== COLD PASS START (ocr_cache.json exists? {ocr_cache_file.exists()}) ===", flush=True)

    profile = PipelineProfile.get_preset("Balanced", scene_text_policy="needs_review")
    engine = PipelineEngine(profile=profile)

    results = []
    times = []
    step_sums = defaultdict(float)
    for idx, aid in enumerate(ALL_55, start=1):
        asset = db.get_asset(aid)
        t0 = time.perf_counter()
        res = engine.run_asset(asset, force=True)
        dt = time.perf_counter() - t0
        times.append(dt)
        enrich_result(aid, res)
        results.append(res)
        for sname, ssec in res.get("timings", {}).items():
            if sname in ("dedupe", "classification", "text_cleanup", "watermark_cleanup", "splitter", "background_removal", "edge_cleanup", "validate", "renaming"):
                step_sums[sname] += float(ssec)
        if idx % 10 == 0 or idx == len(ALL_55):
            print(f"[COLD55] {idx}/{len(ALL_55)} last=#{aid} {res['verdict']} ({dt:.2f}s)", flush=True)

    r15 = [r for r in results if r["asset_id"] in set(TARGET_15)]
    r40 = [r for r in results if r["asset_id"] in set(DEV_40)]
    Path("reports/validation/pass12_results_15.json").write_text(json.dumps(r15, indent=2, default=str), encoding="utf-8")
    Path("reports/validation/pass12_results_40_dev.json").write_text(json.dumps(r40, indent=2, default=str), encoding="utf-8")

    # Timing & per-step shares
    tot_t = float(sum(times))
    med_t = float(np.median(times))
    p90_t = float(np.percentile(times, 90))
    step_shares = {
        k: {"sec": round(v, 2), "share_pct": round((v / max(1e-6, tot_t)) * 100.0, 2)}
        for k, v in sorted(step_sums.items(), key=lambda x: -x[1])
    }

    # Save checkerboard visual proofs for #3, #20, #23, #37, #86, #141
    cb_dir = Path("reports/validation/pass12_checkerboard")
    cb_dir.mkdir(parents=True, exist_ok=True)
    cb_proofs = []
    for r in results:
        if r["step_results"].get("classification", {}).get("metadata", {}).get("is_checkerboard_background"):
            pinfo = save_checkerboard_crop(r["asset_id"], r, cb_dir)
            if pinfo:
                cb_proofs.append(pinfo)

    # Save #26, #27, #65 final before/after & child verdicts
    sheet_details = {}
    for aid in (26, 27, 65):
        rec = [x for x in results if x["asset_id"] == aid][0]
        chs = rec["step_results"].get("splitter", {}).get("metadata", {}).get("child_assets", [])
        sheet_details[aid] = {
            "verdict": rec["verdict"],
            "confidence": rec["confidence"],
            "child_count": len(chs),
            "child_verdicts": dict(Counter(c["verdict"] for c in chs)),
        }

    # Diffs vs Pass 11
    diffs_vs_p11 = [
        {
            "asset_id": r["asset_id"],
            "filename": r["filename"],
            "pass11": r["prev_verdict_pass11"],
            "pass12": r["verdict"],
            "flags": r["active_risk_flags"],
        }
        for r in results
        if r["verdict"] != r["prev_verdict_pass11"]
    ]

    # DB labels query (Part 6)
    with db.get_connection() as conn:
        gt_by_actor_label = [
            dict(x)
            for x in conn.execute(
                "SELECT labeled_by, candidate_type, user_label, COUNT(*) as count FROM ground_truth GROUP BY labeled_by, candidate_type, user_label ORDER BY labeled_by, count DESC"
            ).fetchall()
        ]
        orig_rows = conn.execute("SELECT id, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()

    # Queue counts waiting across all 4 UI loader types (non-destructive count)
    with db.get_connection() as conn:
        unverified_sparkles = int(
            conn.execute("SELECT COUNT(*) FROM ground_truth WHERE source='sparkle_sweep_unverified' AND labeled_by='system' AND user_label='pending'").fetchone()[0]
        )
        non_ready_children = int(
            conn.execute("SELECT COUNT(*) FROM assets WHERE parent_asset_id IS NOT NULL AND COALESCE(filter_verdict,'NEEDS_REVIEW')!='GAME_READY'").fetchone()[0]
        )
    text_inpaints_cnt = sum(
        len(r["step_results"].get("text_cleanup", {}).get("metadata", {}).get("regions", []))
        for r in results
        if r["step_results"].get("text_cleanup", {}).get("output_path")
    )
    scene_text_cnt = sum(
        len(r["step_results"].get("text_cleanup", {}).get("metadata", {}).get("crops", []))
        for r in results
        if r["step_results"].get("text_cleanup", {}).get("metadata", {}).get("is_protected")
    )

    # Verify 161/161 original SHA-256 hashes
    sha_ok, sha_bad = 0, []
    for row in orig_rows:
        h = hashlib.sha256()
        with open(row["original_path"], "rb") as f:
            while ch := f.read(65536):
                h.update(ch)
        if h.hexdigest().lower() == str(row["file_hash"]).lower():
            sha_ok += 1
        else:
            sha_bad.append(row["id"])

    summary = {
        "cold_timing_no_ocr_cache": {
            "n": len(times),
            "total_sec": round(tot_t, 2),
            "total_min": round(tot_t / 60.0, 2),
            "mean_sec": round(tot_t / max(1, len(times)), 2),
            "median_sec": round(med_t, 2),
            "p90_sec": round(p90_t, 2),
            "max_sec": round(max(times), 2),
            "extrapolated_161_sec": round((tot_t / max(1, len(times))) * 161.0, 2),
            "extrapolated_161_min": round(((tot_t / max(1, len(times))) * 161.0) / 60.0, 2),
            "step_shares": step_shares,
        },
        "verdicts_15": dict(Counter(r["verdict"] for r in r15)),
        "verdicts_40": dict(Counter(r["verdict"] for r in r40)),
        "diffs_vs_pass11": diffs_vs_p11,
        "collection_sheets_detail": sheet_details,
        "checkerboard_proofs": cb_proofs,
        "labels_and_queue": {
            "ground_truth_breakdown": gt_by_actor_label,
            "waiting_queues": {
                "unverified_sparkles": unverified_sparkles,
                "active_text_inpaints_in_55": text_inpaints_cnt,
                "active_scene_text_flags_in_55": scene_text_cnt,
                "non_ready_children": non_ready_children,
            },
        },
        "sha256_integrity": {"verified": sha_ok, "total": len(orig_rows), "bad": sha_bad},
    }
    Path("reports/validation/pass12_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\nSaved reports/validation/pass12_summary.json | SHA-256 verified:", f"{sha_ok}/{len(orig_rows)}", flush=True)


if __name__ == "__main__":
    main()
