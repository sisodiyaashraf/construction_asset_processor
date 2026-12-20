"""
Pass 11 Complete Validation & Benchmark Runner:
- Measures COLD-cache (fresh process, pass 1) and WARM-cache (pass 2) timing across all 55 non-fresh images.
- Evaluates both scene_text_policy="needs_review" (default saved) and "log_only" on 15 targets + 40 dev.
- Tests forced-kill checkpoint resumption on dev asset #1.
- Saves pass11_results_15.json, pass11_results_40_dev.json, pass11_timing_summary.json,
  and pass11_post_audit.json (Part 2c/d/e + Part 6 disk usage + 161 SHA-256 verification).
Strictly NEVER runs Seed 11 or Seed 23 images.
"""

import hashlib
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, ".")
from core.database import db
from core.pipeline_engine import PipelineEngine, PipelineProfile
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template, compute_masked_ncc_map

snap = json.load(open("reports/validation/config_snapshot_pre_fresh_test_v4.json"))
TARGET_15 = list(snap["dataset_splits"]["target_15_ids"])
DEV_40 = list(snap["dataset_splits"]["pass_5_holdout_40_ids"])
SEED_11 = set(snap["dataset_splits"]["seed_11_CONTAMINATED_DO_NOT_USE"])
SEED_23 = set(snap["dataset_splits"]["seed_23_fresh_untouched_ids_FROZEN_DO_NOT_RUN"])

ALL_55 = TARGET_15 + DEV_40
assert not (set(ALL_55) & SEED_11), "SAFETY ABORT: Seed 11 overlap!"
assert not (set(ALL_55) & SEED_23), "SAFETY ABORT: Seed 23 overlap!"

p10_map = {
    r["asset_id"]: r
    for r in (
        json.load(open("reports/validation/pass10_results_15.json"))
        + json.load(open("reports/validation/pass10_results_40_dev.json"))
    )
}


def percentile_stats(times):
    arr = sorted(times)
    n = len(arr)
    med = float(np.median(arr))
    p90 = float(np.percentile(arr, 90))
    tot = float(sum(arr))
    return {
        "n": n,
        "total_sec": round(tot, 2),
        "total_min": round(tot / 60.0, 2),
        "mean_sec": round(tot / max(1, n), 2),
        "median_sec": round(med, 2),
        "p90_sec": round(p90, 2),
        "max_sec": round(max(arr), 2),
        "extrapolated_161_total_sec": round((tot / max(1, n)) * 161.0, 2),
        "extrapolated_161_total_min": round(((tot / max(1, n)) * 161.0) / 60.0, 2),
        "extrapolated_161_median_est_min": round((med * 161.0) / 60.0, 2),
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
    res["prev_verdict_pass10"] = p10_map.get(aid, {}).get("verdict", "UNKNOWN")
    return res


def run_batch(ids, profile, label):
    engine = PipelineEngine(profile=profile)
    out = []
    times = []
    for i, aid in enumerate(ids, start=1):
        asset = db.get_asset(aid)
        t0 = time.perf_counter()
        res = engine.run_asset(asset, force=True)
        dt = time.perf_counter() - t0
        times.append(dt)
        enrich_result(aid, res)
        out.append(res)
        if i % 10 == 0 or i == len(ids):
            print(f"[{label}] {i}/{len(ids)} last=#{aid} {res['verdict']} ({dt:.2f}s)", flush=True)
    return out, times


def measure_disk_usage(results):
    total_parent_bytes = 0
    total_child_bytes = 0
    dir_counts = Counter()
    dir_bytes = Counter()
    out_root = Path("output")
    for res in results:
        seen = set()
        sr = res.get("step_results", {})
        for sname, sres in sr.items():
            op = sres.get("output_path")
            if op and Path(op).is_file() and op not in seen:
                seen.add(op)
                sz = Path(op).stat().st_size
                total_parent_bytes += sz
                try:
                    rel = Path(op).resolve().relative_to(out_root.resolve()).parts[:2]
                    key = "/".join(rel)
                except Exception:
                    key = sname
                dir_counts[key] += 1
                dir_bytes[key] += sz
            sp_ch = sres.get("metadata", {}).get("child_assets", [])
            for ch in sp_ch:
                for ck in ("raw_cutout_path", "final_path"):
                    cp = ch.get(ck)
                    if cp and Path(cp).is_file() and cp not in seen:
                        seen.add(cp)
                        sz = Path(cp).stat().st_size
                        total_child_bytes += sz
                        try:
                            rel = Path(cp).resolve().relative_to(out_root.resolve()).parts[:2]
                            key = "/".join(rel)
                        except Exception:
                            key = "children"
                        dir_counts[key] += 1
                        dir_bytes[key] += sz
    n = max(1, len(results))
    combined = total_parent_bytes + total_child_bytes
    per_img_mb = combined / (n * 1024.0 * 1024.0)
    return {
        "n_images": len(results),
        "parent_bytes": total_parent_bytes,
        "child_bytes": total_child_bytes,
        "combined_bytes": combined,
        "avg_mb_per_image_with_children": round(per_img_mb, 3),
        "est_161_mb": round(per_img_mb * 161.0, 1),
        "est_161_gb": round((per_img_mb * 161.0) / 1024.0, 3),
        "folder_breakdown": {
            k: {"files": dir_counts[k], "mb": round(dir_bytes[k] / (1024.0 * 1024.0), 2)}
            for k in sorted(dir_counts.keys())
        },
    }


def main():
    print("=== 1. COLD-CACHE RUN (55 ASSETS, FRESH PROCESS, scene_text_policy='needs_review') ===", flush=True)
    prof_cold = PipelineProfile.get_preset("Balanced", scene_text_policy="needs_review")
    cold_res, cold_times = run_batch(ALL_55, prof_cold, "COLD")

    print("\n=== 2. CHECK log_only POLICY EFFECT ON PROTECTED ASSETS ===", flush=True)
    # Re-run assets that hit text_cleanup on protected scenes under log_only, keeping needs_review saved afterwards
    protected_ids = [
        r["asset_id"]
        for r in cold_res
        if r["step_results"].get("text_cleanup", {}).get("metadata", {}).get("is_protected")
    ]
    prof_log = PipelineProfile.get_preset("Balanced", scene_text_policy="log_only")
    eng_log = PipelineEngine(profile=prof_log)
    log_only_map = {}
    for aid in protected_ids:
        a = db.get_asset(aid)
        lr = eng_log.run_asset(a, force=True)
        log_only_map[aid] = lr["verdict"]
        print(f"  [log_only check] #{aid}: needs_review->{[r['verdict'] for r in cold_res if r['asset_id']==aid][0]} vs log_only->{lr['verdict']}")

    print("\n=== 3. WARM-CACHE RUN (55 ASSETS, WARM OCR & PROCESS, FINAL SAVED STATE='needs_review') ===", flush=True)
    prof_warm = PipelineProfile.get_preset("Balanced", scene_text_policy="needs_review")
    warm_res, warm_times = run_batch(ALL_55, prof_warm, "WARM")

    # Split back into 15 Targets and 40 Dev
    r15 = [r for r in warm_res if r["asset_id"] in set(TARGET_15)]
    r40 = [r for r in warm_res if r["asset_id"] in set(DEV_40)]
    Path("reports/validation/pass11_results_15.json").write_text(json.dumps(r15, indent=2, default=str), encoding="utf-8")
    Path("reports/validation/pass11_results_40_dev.json").write_text(json.dumps(r40, indent=2, default=str), encoding="utf-8")

    # Save log_only simulated review rate cleanly across exact full 15 + 40
    r15_log_verdicts = [log_only_map.get(r["asset_id"], r["verdict"]) for r in r15]
    r40_log_verdicts = [log_only_map.get(r["asset_id"], r["verdict"]) for r in r40]

    # 4. Forced-kill checkpoint resumption check on asset #1
    print("\n=== 4. FORCED-KILL RESUMABILITY CHECK ON ASSET #1 ===", flush=True)
    cp_before = db.get_pipeline_checkpoint(1)
    db.save_pipeline_checkpoint(
        asset_id=1,
        current_path=cp_before.get("current_path") or db.get_asset(1)["original_path"],
        last_completed_step="watermark_cleanup",
        verdict="GAME_READY",
        confidence=90.0,
        status="running",
        step_results=cp_before.get("step_results", {}),
        warnings=[],
    )
    t_res0 = time.perf_counter()
    resumed = PipelineEngine(profile=prof_warm).run_asset(db.get_asset(1), force=False)
    t_res = round(time.perf_counter() - t_res0, 2)
    res_steps_run = [k for k, v in resumed.get("timings", {}).items() if k != "total_sec"]
    print(f"  Resumed #1 from 'watermark_cleanup' (status='running') -> verdict={resumed['verdict']}, steps_timed={res_steps_run}, elapsed={t_res}s")
    # Restore complete clean checkpoint for #1
    full_1 = PipelineEngine(profile=prof_warm).run_asset(db.get_asset(1), force=True)
    enrich_result(1, full_1)
    r15 = [full_1 if x["asset_id"] == 1 else x for x in r15]
    Path("reports/validation/pass11_results_15.json").write_text(json.dumps(r15, indent=2, default=str), encoding="utf-8")

    # 5. Part 2(c/d/e) & Part 6 & 161 SHA-256 verification
    print("\n=== 5. VERIFY ALL 161 ORIGINAL SHA-256 HASHES ===", flush=True)
    with db.get_connection() as conn:
        orig_rows = conn.execute("SELECT id, filename, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()
    sha_ok, sha_bad = 0, []
    for row in orig_rows:
        p = Path(row["original_path"])
        h = hashlib.sha256()
        with open(p, "rb") as f:
            while ch := f.read(65536):
                h.update(ch)
        if h.hexdigest().lower() == str(row["file_hash"]).lower():
            sha_ok += 1
        else:
            sha_bad.append(row["id"])
    print(f"  SHA-256 integrity: {sha_ok}/{len(orig_rows)} verified unchanged (corrupted: {sha_bad})")

    disk_stats = measure_disk_usage(warm_res)
    summary = {
        "cold_timing_55": percentile_stats(cold_times),
        "warm_timing_55": percentile_stats(warm_times),
        "verdicts_15_needs_review": dict(Counter(r["verdict"] for r in r15)),
        "verdicts_40_needs_review": dict(Counter(r["verdict"] for r in r40)),
        "verdicts_15_log_only": dict(Counter(r15_log_verdicts)),
        "verdicts_40_log_only": dict(Counter(r40_log_verdicts)),
        "log_only_protected_flips": {aid: log_only_map[aid] for aid in sorted(log_only_map)},
        "resumability_test": {
            "asset_id": 1,
            "simulated_crash_step": "watermark_cleanup",
            "resumed_steps_executed": res_steps_run,
            "resumed_verdict": resumed["verdict"],
            "resumed_elapsed_sec": t_res,
        },
        "disk_usage_55_and_161_est": disk_stats,
        "sha256_integrity": {"verified": sha_ok, "total": len(orig_rows), "bad": sha_bad},
    }
    Path("reports/validation/pass11_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\nSaved reports/validation/pass11_summary.json")


if __name__ == "__main__":
    main()
