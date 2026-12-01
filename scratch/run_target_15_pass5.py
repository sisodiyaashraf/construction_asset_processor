import sys
import json
import sqlite3
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import db
from core.pipeline_engine import PipelineEngine, PipelineProfile

def main():
    target_ids = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]
    engine = PipelineEngine(profile=PipelineProfile.get_preset("Balanced"))

    # 1. Reset Asset #2 current_path to original_path to ensure unaltered input
    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute("UPDATE assets SET current_path = original_path WHERE id = 2")
        # Clear checkpoints for the 15 target images
        cur.execute(f"DELETE FROM pipeline_checkpoints WHERE asset_id IN ({','.join(map(str, target_ids))})")
        # Clear child cutouts from previous test runs for target parent assets
        cur.execute(f"DELETE FROM assets WHERE parent_asset_id IN ({','.join(map(str, target_ids))})")
        cur.execute(f"DELETE FROM extracted_assets WHERE source_asset_id IN ({','.join(map(str, target_ids))})")

    results = []
    print(f"Running Pass 5 Pipeline on {len(target_ids)} Target Images...\n")

    for aid in target_ids:
        asset = db.get_asset(aid)
        if not asset:
            print(f"Asset #{aid} not found in DB!")
            continue

        fname = asset.get("filename", "")
        res = engine.run_asset(asset, force=True)
        v = res.get("verdict")
        c = res.get("confidence")
        cb = res.get("confidence_breakdown")
        warns = res.get("warnings", [])

        print(f"Asset #{aid:3d} ({fname[:30]:30s}) -> Verdict: {v:16s} | Conf: {c:5.1f}% | Breakdown: {cb}")
        if warns:
            for w in warns[:3]:
                print(f"    - Warn: {w}")

        results.append(res)

    # Save summary report
    out_json = Path("reports/validation/pipeline_run_results_pass5.json")
    out_json.parent.mkdir(parents=True, exist_ok=True)
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"\nSaved results to {out_json}")

    # Check confidence histogram for rule: fail if >3 share same value
    conf_counts = {}
    for r in results:
        val = r.get("confidence", 0.0)
        conf_counts[val] = conf_counts.get(val, 0) + 1

    print("\nConfidence Value Distribution:")
    for val, count in sorted(conf_counts.items()):
        print(f"  {val:5.1f}% : {count} image(s)")

    max_shared = max(conf_counts.values()) if conf_counts else 0
    if max_shared > 3:
        print(f"\n[FAIL] >3 images share the same confidence value ({max_shared} share)!")
    else:
        print(f"\n[PASS] No more than 3 images share the same confidence value (max shared = {max_shared}).")

if __name__ == "__main__":
    main()
