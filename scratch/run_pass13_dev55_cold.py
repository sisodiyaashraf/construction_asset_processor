"""Run Pass 13 cold DEV55 benchmark (15 targets + 40 dev, NEVER Seed 11 or Seed 23).
Deletes data/ocr_cache.json (backing it up first) before running PipelineEngine so OCR timing is 100% cold.
"""
import hashlib
import json
import shutil
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Step 0: Backup and delete data/ocr_cache.json BEFORE importing/instantiating TextDetectionEngine
ocr_cache_path = ROOT / "data" / "ocr_cache.json"
ocr_backup_path = ROOT / "scratch" / "ocr_cache_backup_pre_pass13.json"
if ocr_cache_path.exists():
    if not ocr_backup_path.exists():
        shutil.copy2(ocr_cache_path, ocr_backup_path)
    ocr_cache_path.unlink()
    print(f"Deleted {ocr_cache_path.name} (backup at {ocr_backup_path.name}) for 100% cold OCR run", flush=True)
else:
    print("No existing ocr_cache.json; starting cold naturally", flush=True)

from core.pipeline_engine import PipelineEngine, PipelineProfile

SEED23_IDS = {83, 92, 93, 110, 129, 140, 148}

with open(ROOT / "reports" / "validation" / "pass12_results_15.json", "r", encoding="utf-8") as f:
    p12_15 = json.load(f)
with open(ROOT / "reports" / "validation" / "pass12_results_40_dev.json", "r", encoding="utf-8") as f:
    p12_40 = json.load(f)

IDS_15 = [int(x["asset_id"]) for x in p12_15]
IDS_40 = [int(x["asset_id"]) for x in p12_40]
DEV55_IDS = IDS_15 + IDS_40
assert len(IDS_15) == 15 and len(IDS_40) == 40
assert set(DEV55_IDS).isdisjoint(SEED23_IDS), "Overlap with Seed 23 forbidden!"

p12_map = {int(x["asset_id"]): x for x in (p12_15 + p12_40)}

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
rows_by_id = {
    int(r["id"]): dict(r)
    for r in conn.execute("SELECT * FROM assets WHERE id <= 161 ORDER BY id ASC").fetchall()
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
    # Gather child verdicts
    conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
    conn.row_factory = sqlite3.Row
    ch_rows = conn.execute(
        "SELECT pipeline_status FROM assets WHERE parent_asset_id = ?", (aid,)
    ).fetchall()
    conn.close()
    ch_counts = dict(Counter(r["pipeline_status"] or "UNKNOWN" for r in ch_rows))
    res["children_counts"] = ch_counts
    res["prev_verdict_pass12"] = p12_map[aid]["verdict"]
    print(
        f"[{idx:2d}/55] #{aid:3d} {asset['filename']:50s} "
        f"{p12_map[aid]['verdict']:14s} -> {res['verdict']:14s} "
        f"conf={res['confidence']:5.1f} flags={res['active_risk_flags']} ({dt:.1f}s)",
        flush=True,
    )
    if aid in set(IDS_15):
        results_15.append(res)
    else:
        results_40.append(res)

total_sec = round(time.perf_counter() - t_all0, 2)
all_res = results_15 + results_40

# Save individual results JSONs
out_dir = ROOT / "reports" / "validation"
with open(out_dir / "pass13_results_15.json", "w", encoding="utf-8") as f:
    json.dump(results_15, f, indent=2, default=str)
with open(out_dir / "pass13_results_40_dev.json", "w", encoding="utf-8") as f:
    json.dump(results_40, f, indent=2, default=str)

# Timing distribution
totals = [float(r.get("timings", {}).get("total_sec", 0.0)) for r in all_res]
step_keys = [
    "classification", "watermark_cleanup", "background_removal", "text_cleanup",
    "splitter", "edge_cleanup", "dedupe", "renaming", "validate"
]
step_totals = {
    k: round(sum(float(r.get("timings", {}).get(k, 0.0)) for r in all_res), 2)
    for k in step_keys
}
sum_steps = max(1e-6, sum(step_totals.values()))
step_shares = {
    k: {"sec": v, "share_pct": round(100.0 * v / sum_steps, 2)}
    for k, v in sorted(step_totals.items(), key=lambda kv: kv[1], reverse=True)
}
cold_stats = {
    "n": len(all_res),
    "wall_sec": total_sec,
    "sum_asset_sec": round(sum(totals), 2),
    "total_min": round(sum(totals) / 60.0, 2),
    "mean_sec": round(float(np.mean(totals)), 2),
    "median_sec": round(float(np.median(totals)), 2),
    "p90_sec": round(float(np.percentile(totals, 90)), 2),
    "max_sec": round(float(np.max(totals)), 2),
    "extrapolated_161_sec": round(float(np.mean(totals)) * 161.0, 2),
    "extrapolated_161_min": round(float(np.mean(totals)) * 161.0 / 60.0, 2),
    "step_shares": step_shares,
}

# Verdict & review breakdown
verdicts_15 = dict(Counter(r["verdict"] for r in results_15))
verdicts_40 = dict(Counter(r["verdict"] for r in results_40))
verdicts_55 = dict(Counter(r["verdict"] for r in all_res))
nr_55 = [r for r in all_res if r["verdict"] == "NEEDS_REVIEW"]
nr_reasons = Counter()
for r in nr_55:
    flags = r.get("active_risk_flags") or []
    key = "|".join(sorted(flags)) if flags else "unspecified"
    nr_reasons[key] += 1

diffs_vs_p12 = []
for r in all_res:
    aid = int(r["asset_id"])
    old_v = p12_map[aid]["verdict"]
    new_v = r["verdict"]
    old_f = p12_map[aid].get("active_risk_flags", [])
    new_f = r.get("active_risk_flags", [])
    if old_v != new_v or sorted(old_f) != sorted(new_f):
        diffs_vs_p12.append({
            "asset_id": aid,
            "filename": r["filename"],
            "pass12_verdict": old_v,
            "pass13_verdict": new_v,
            "pass12_flags": old_f,
            "pass13_flags": new_f,
        })

# Check 161/161 SHA-256 integrity against original DB hashes
conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
orig_rows = conn.execute("SELECT id, filename, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL AND id <= 161 ORDER BY id ASC").fetchall()
conn.close()
verified = 0
bad_hashes = []
for orow in orig_rows:
    p = Path(orow["original_path"])
    if not p.exists():
        bad_hashes.append({"id": orow["id"], "error": "missing"})
        continue
    h_now = hashlib.sha256(p.read_bytes()).hexdigest()
    if orow["file_hash"] and h_now != orow["file_hash"]:
        bad_hashes.append({"id": orow["id"], "expected": orow["file_hash"], "actual": h_now})
    else:
        verified += 1

summary = {
    "cold_timing_no_ocr_cache": cold_stats,
    "verdicts_15": verdicts_15,
    "verdicts_40": verdicts_40,
    "verdicts_55": verdicts_55,
    "review_rate_55_pct": round(100.0 * len(nr_55) / len(all_res), 2),
    "review_reasons_55": dict(nr_reasons),
    "diffs_vs_pass12": diffs_vs_p12,
    "sha256_integrity": {"verified": verified, "total": len(orig_rows), "bad": bad_hashes},
}
with open(out_dir / "pass13_summary.json", "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2, default=str)

print("\n=== PASS 13 DEV55 COLD RUN COMPLETE ===", flush=True)
print("Verdicts 15:", verdicts_15, flush=True)
print("Verdicts 40:", verdicts_40, flush=True)
print("Verdicts 55:", verdicts_55, f"Review rate: {summary['review_rate_55_pct']}% ({len(nr_55)}/55)", flush=True)
print("Review reasons:", dict(nr_reasons), flush=True)
print("Diffs vs Pass 12:", json.dumps(diffs_vs_p12, indent=2), flush=True)
print("Cold timing:", json.dumps(cold_stats, indent=2), flush=True)
print(f"SHA256 verified: {verified}/{len(orig_rows)}, bad={len(bad_hashes)}", flush=True)
