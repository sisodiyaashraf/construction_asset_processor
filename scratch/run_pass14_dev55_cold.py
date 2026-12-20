"""Run Pass 14 cold DEV55 benchmark (15 targets + 40 dev, NEVER Seed 11 or Seed 23).
Deletes data/ocr_cache.json and data/classification_cache.json (backing up ocr_cache first)
before running PipelineEngine so classification & OCR timing are 100% cold.
Afterwards measures warm classification cache speed, verifies 161/161 SHA-256 hashes,
and merges pre-existing non-DEV55 OCR cache entries back from backup.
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

# Step 0: Backup and clear BOTH caches BEFORE importing engines
ocr_cache_path = ROOT / "data" / "ocr_cache.json"
ocr_backup_path = ROOT / "scratch" / "ocr_cache_backup_pre_pass14.json"
cls_cache_path = ROOT / "data" / "classification_cache.json"

if ocr_cache_path.exists():
    shutil.copy2(ocr_cache_path, ocr_backup_path)
    ocr_cache_path.unlink()
    print(f"Backed up {ocr_cache_path.name} -> {ocr_backup_path.name} and deleted for 100% cold run", flush=True)
else:
    print("No existing ocr_cache.json; starting cold naturally", flush=True)

if cls_cache_path.exists():
    cls_cache_path.unlink()
    print(f"Deleted {cls_cache_path.name} for 100% cold classification run", flush=True)

from core.pipeline_engine import PipelineEngine, PipelineProfile
from core.processors.classification_processor import ClassificationProcessor

SEED23_IDS = {83, 92, 93, 110, 129, 140, 148}
SEED11_IDS_PATH = ROOT / "reports" / "validation" / "config_snapshot_pre_eval_v6.json"

with open(ROOT / "reports" / "validation" / "pass13_results_15.json", "r", encoding="utf-8") as f:
    p13_15 = json.load(f)
with open(ROOT / "reports" / "validation" / "pass13_results_40_dev.json", "r", encoding="utf-8") as f:
    p13_40 = json.load(f)

IDS_15 = [int(x["asset_id"]) for x in p13_15]
IDS_40 = [int(x["asset_id"]) for x in p13_40]
DEV55_IDS = IDS_15 + IDS_40
assert len(IDS_15) == 15 and len(IDS_40) == 40
assert set(DEV55_IDS).isdisjoint(SEED23_IDS), "Overlap with Seed 23 forbidden!"

p13_map = {int(x["asset_id"]): x for x in (p13_15 + p13_40)}

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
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

    conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
    conn.row_factory = sqlite3.Row
    ch_rows = conn.execute(
        "SELECT pipeline_status FROM assets WHERE parent_asset_id = ?", (aid,)
    ).fetchall()
    conn.close()
    ch_counts = dict(Counter(r["pipeline_status"] or "UNKNOWN" for r in ch_rows))
    res["children_counts"] = ch_counts
    res["prev_verdict_pass13"] = p13_map[aid]["verdict"]
    print(
        f"[{idx:2d}/55] #{aid:3d} {asset['filename']:48s} "
        f"{p13_map[aid]['verdict']:14s} -> {res['verdict']:14s} "
        f"conf={res['confidence']:5.1f} flags={res['active_risk_flags']} "
        f"(cls={res.get('timings',{}).get('classification',0):.2f}s tot={dt:.1f}s)",
        flush=True,
    )
    if aid in set(IDS_15):
        results_15.append(res)
    else:
        results_40.append(res)

total_sec = round(time.perf_counter() - t_all0, 2)
all_res = results_15 + results_40

out_dir = ROOT / "reports" / "validation"
with open(out_dir / "pass14_results_15.json", "w", encoding="utf-8") as f:
    json.dump(results_15, f, indent=2, default=str)
with open(out_dir / "pass14_results_40_dev.json", "w", encoding="utf-8") as f:
    json.dump(results_40, f, indent=2, default=str)

# Warm ClassificationProcessor benchmark on DEV55 (signal cache active)
cls_proc = ClassificationProcessor()
t_warm0 = time.perf_counter()
warm_hits = 0
for aid in DEV55_IDS:
    r_w = cls_proc.run(dict(rows_by_id[aid]))
    if r_w.metadata.get("classification_cache_hit"):
        warm_hits += 1
warm_cls_sec = round(time.perf_counter() - t_warm0, 4)

# Cold timing distribution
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
    "warm_classification_55_sec": warm_cls_sec,
    "warm_classification_hits": warm_hits,
    "step_shares": step_shares,
}

# Signed sparkle score summary on DEV55
sparkle_dev_rows = []
for r in all_res:
    aid = int(r["asset_id"])
    wm_m = r.get("step_results", {}).get("watermark_cleanup", {}).get("metadata", {})
    for c in wm_m.get("candidates", []):
        sc = c.get("signed_scores") or {}
        sparkle_dev_rows.append({
            "asset_id": aid,
            "is_new7": aid in (2, 3, 12, 37, 54, 87, 141),
            "corner": c.get("corner"),
            "gate_route": c.get("gate_route", "standard"),
            "score_before": c.get("score_before"),
            "score_after": c.get("score_after"),
            "signed_u_pre": sc.get("signed_u_pre"),
            "signed_u_post": sc.get("signed_u_post"),
            "signed_m_pre": sc.get("signed_m_pre"),
            "signed_m_post": sc.get("signed_m_post"),
            "inverse_star_u_post": sc.get("inverse_star_u_post"),
            "inverse_star_m_post": sc.get("inverse_star_m_post"),
            "reverted": bool(c.get("reverted_inverse_star", False)),
            "removed": bool(c.get("removed", False)),
        })

# Child audit across DEV55 & the Pass-13 9 sheets
pass13_9_ids = {3, 20, 23, 37, 86, 141, 26, 27, 65}
all_children = []
p13_9_children = []
missed_obj_parents = []
for r in all_res:
    aid = int(r["asset_id"])
    sp_m = r.get("step_results", {}).get("splitter", {}).get("metadata", {})
    if not sp_m:
        continue
    for ch in sp_m.get("child_assets", []):
        rec = {**ch, "parent_id": aid}
        all_children.append(rec)
        if aid in pass13_9_ids:
            p13_9_children.append(rec)
    missed = sp_m.get("possibly_missed_objects") or []
    if missed:
        missed_obj_parents.append({"parent_id": aid, "filename": r["filename"], "count": len(missed), "items": missed})

child_audit = {
    "all_dev55_children": {
        "total": len(all_children),
        "verdicts": dict(Counter(c["verdict"] for c in all_children)),
        "below_85_conf_count": sum(1 for c in all_children if float(c.get("confidence", 0)) < 85.0),
        "review_groups": dict(Counter(c.get("review_group") or "none" for c in all_children)),
    },
    "pass13_9_sheets": {
        "total": len(p13_9_children),
        "verdicts": dict(Counter(c["verdict"] for c in p13_9_children)),
        "below_85_conf_count": sum(1 for c in p13_9_children if float(c.get("confidence", 0)) < 85.0),
        "review_groups": dict(Counter(c.get("review_group") or "none" for c in p13_9_children)),
        "p3_children": [
            {
                "index": c["index"],
                "verdict": c["verdict"],
                "confidence": c["confidence"],
                "review_group": c.get("review_group"),
                "artifact_reason": c.get("artifact_reason"),
                "artifact_crop": c.get("artifact_crop"),
            }
            for c in p13_9_children if c["parent_id"] == 3
        ],
        "id141_small_items": [
            c["index"] for c in p13_9_children if c["parent_id"] == 141 and c.get("review_group") == "small_items"
        ],
    },
    "possibly_missed_objects": missed_obj_parents,
}

# Verdict & review breakdown + diffs vs Pass 13
verdicts_15 = dict(Counter(r["verdict"] for r in results_15))
verdicts_40 = dict(Counter(r["verdict"] for r in results_40))
verdicts_55 = dict(Counter(r["verdict"] for r in all_res))
nr_55 = [r for r in all_res if r["verdict"] == "NEEDS_REVIEW"]
nr_reasons = Counter()
for r in nr_55:
    flags = r.get("active_risk_flags") or []
    key = "|".join(sorted(flags)) if flags else "unspecified"
    nr_reasons[key] += 1

diffs_vs_p13 = []
for r in all_res:
    aid = int(r["asset_id"])
    old_v = p13_map[aid]["verdict"]
    new_v = r["verdict"]
    old_f = p13_map[aid].get("active_risk_flags", [])
    new_f = r.get("active_risk_flags", [])
    old_c = p13_map[aid].get("children_counts", {})
    new_c = r.get("children_counts", {})
    if old_v != new_v or sorted(old_f) != sorted(new_f) or old_c != new_c:
        diffs_vs_p13.append({
            "asset_id": aid,
            "filename": r["filename"],
            "pass13_verdict": old_v,
            "pass14_verdict": new_v,
            "pass13_flags": old_f,
            "pass14_flags": new_f,
            "pass13_children": old_c,
            "pass14_children": new_c,
        })

# Merge pre-existing non-DEV55 OCR cache entries back so global cache isn't lost
if ocr_backup_path.exists():
    try:
        old_cache = json.loads(ocr_backup_path.read_text(encoding="utf-8"))
        cur_cache = json.loads(ocr_cache_path.read_text(encoding="utf-8")) if ocr_cache_path.exists() else {}
        if isinstance(old_cache, dict) and isinstance(cur_cache, dict):
            for k, v in old_cache.items():
                if k not in cur_cache:
                    cur_cache[k] = v
            ocr_cache_path.write_text(json.dumps(cur_cache, indent=1), encoding="utf-8")
            print(f"Merged non-DEV55 OCR cache keys back ({len(cur_cache)} total entries)", flush=True)
    except Exception as exc:
        print(f"Warn restoring non-DEV55 OCR cache keys: {exc}", flush=True)

# Verify 161/161 SHA-256 integrity
conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
orig_rows = conn.execute(
    "SELECT id, filename, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL AND id <= 161 ORDER BY id ASC"
).fetchall()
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
    "cold_timing": cold_stats,
    "verdicts_15": verdicts_15,
    "verdicts_40": verdicts_40,
    "verdicts_55": verdicts_55,
    "review_rate_55_pct": round(100.0 * len(nr_55) / len(all_res), 2),
    "review_reasons_55": dict(nr_reasons),
    "diffs_vs_pass13": diffs_vs_p13,
    "sparkle_signed_dev55": sparkle_dev_rows,
    "child_audit": child_audit,
    "sha256_integrity": {"verified": verified, "total": len(orig_rows), "bad": bad_hashes},
}
with open(out_dir / "pass14_summary.json", "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2, default=str)

print("\n=== PASS 14 DEV55 COLD RUN COMPLETE ===", flush=True)
print("Verdicts 15:", verdicts_15, flush=True)
print("Verdicts 40:", verdicts_40, flush=True)
print("Verdicts 55:", verdicts_55, f"Review rate: {summary['review_rate_55_pct']}% ({len(nr_55)}/55)", flush=True)
print("Review reasons:", dict(nr_reasons), flush=True)
print("Child audit (9 sheets):", json.dumps(child_audit["pass13_9_sheets"], indent=2), flush=True)
print("Child audit (all DEV55):", json.dumps(child_audit["all_dev55_children"], indent=2), flush=True)
print("Possibly missed objects:", json.dumps(missed_obj_parents, indent=2), flush=True)
print("Diffs vs Pass 13:", json.dumps(diffs_vs_p13, indent=2), flush=True)
print("Cold + warm timing:", json.dumps(cold_stats, indent=2), flush=True)
print(f"SHA256 integrity: {verified}/{len(orig_rows)} bad={len(bad_hashes)}", flush=True)
