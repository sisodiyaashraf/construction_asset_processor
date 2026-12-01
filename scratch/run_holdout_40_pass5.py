import sys
import json
import sqlite3
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import db
from core.pipeline_engine import PipelineEngine, PipelineProfile

def main():
    holdout_ids = [11, 12, 13, 15, 18, 20, 21, 23, 24, 31, 32, 33, 37, 46, 47, 64, 68, 69, 76, 86, 87, 88, 89, 95, 97, 108, 116, 120, 122, 123, 124, 126, 133, 135, 136, 137, 141, 144, 145, 152]
    engine = PipelineEngine(profile=PipelineProfile.get_preset("Balanced"))

    print(f"Running Pass 5 Pipeline on 40 Holdout Images (seed 7)...\n")

    # Clear previous checkpoints/cutouts for clean holdout evaluation
    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute(f"DELETE FROM pipeline_checkpoints WHERE asset_id IN ({','.join(map(str, holdout_ids))})")
        cur.execute(f"DELETE FROM assets WHERE parent_asset_id IN ({','.join(map(str, holdout_ids))})")
        cur.execute(f"DELETE FROM extracted_assets WHERE source_asset_id IN ({','.join(map(str, holdout_ids))})")

    results = []
    verdicts = {}
    review_reasons = {}
    inpaint_count = 0
    total_children = 0

    for idx, aid in enumerate(holdout_ids, start=1):
        asset = db.get_asset(aid)
        if not asset:
            print(f"Asset #{aid} not found in DB!")
            continue

        fname = asset.get("filename", "")
        res = engine.run_asset(asset, force=True)
        v = res.get("verdict", "NEEDS_REVIEW")
        c = res.get("confidence", 0.0)
        warns = res.get("warnings", [])

        verdicts[v] = verdicts.get(v, 0) + 1
        print(f"[{idx:2d}/40] Asset #{aid:3d} ({fname[:28]:28s}) -> Verdict: {v:16s} | Conf: {c:5.1f}%")

        # Track review reasons
        if v in ("NEEDS_REVIEW", "NEEDS_REGENERATE", "DUPLICATE_REVIEW"):
            if not warns:
                reason = "Low aggregate confidence (< 85%)"
                review_reasons[reason] = review_reasons.get(reason, 0) + 1
            for w in warns:
                # Group reason cleanly
                r_group = w.split(";")[0].split("(")[0].strip()
                review_reasons[r_group] = review_reasons.get(r_group, 0) + 1

        # Check inpaint count
        wm_res = res.get("step_results", {}).get("watermark_cleanup", {})
        if wm_res.get("metadata", {}).get("candidates_inpainted"):
            inpaint_count += len(wm_res["metadata"]["candidates_inpainted"])

        # Check children count
        split_res = res.get("step_results", {}).get("splitter", {})
        if split_res.get("metadata", {}).get("components_count"):
            total_children += split_res["metadata"]["components_count"]

        results.append(res)

    # Save summary
    out_file = Path("reports/validation/pipeline_run_holdout_pass5.json")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print("\n" + "="*50)
    print("HOLDOUT SET EVALUATION SUMMARY (40 IMAGES)")
    print("="*50)
    print(f"Total processed: {len(results)}")
    print("\nVerdict Distribution:")
    for v, count in sorted(verdicts.items()):
        pct = (count / len(results)) * 100
        print(f"  {v:18s} : {count:2d} ({pct:5.1f}%)")

    print(f"\nTotal Watermark Inpaints Applied: {inpaint_count}")
    print(f"Total Child Cutout Assets Created: {total_children}")

    print("\nTop Review Reasons:")
    for r, count in sorted(review_reasons.items(), key=lambda x: x[1], reverse=True):
        print(f"  [{count:2d}] {r}")

    # Confidence distribution
    conf_buckets = {"85.0-100.0%": 0, "70.0-84.9%": 0, "50.0-69.9%": 0, "< 50.0%": 0}
    for r in results:
        val = r.get("confidence", 0.0)
        if val >= 85.0:
            conf_buckets["85.0-100.0%"] += 1
        elif val >= 70.0:
            conf_buckets["70.0-84.9%"] += 1
        elif val >= 50.0:
            conf_buckets["50.0-69.9%"] += 1
        else:
            conf_buckets["< 50.0%"] += 1

    print("\nConfidence Buckets:")
    for b, count in conf_buckets.items():
        print(f"  {b:15s} : {count:2d} ({count/len(results)*100:5.1f}%)")

    print("\nDetector Precision / Recall on Holdout Set: NOT MEASURED (unlabeled holdout set)")

if __name__ == "__main__":
    main()
