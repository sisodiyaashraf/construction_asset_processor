import sys, os, cv2, json
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.processors.classification_processor import ClassificationProcessor, CLASSIFIER_VERSION, CLASSIFIER_CHANGELOG
from core.processors.splitter_processor import SplitterProcessor, SPLITTER_VERSION, SPLITTER_CHANGELOG

def main():
    print("=== 1b. CLASSIFICATION IDEMPOTENCY TEST (2 CLEAN RUNS x 15 TARGETS) ===")
    print(f"Classifier Version: {CLASSIFIER_VERSION}")
    print(f"Changelog: {CLASSIFIER_CHANGELOG.get(CLASSIFIER_VERSION)}\n")
    target_ids = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]
    cp = ClassificationProcessor()

    run1 = {}
    run2 = {}
    for run_num, store in [(1, run1), (2, run2)]:
        print(f"--- Clean Run {run_num} ---")
        for aid in target_ids:
            asset = db.get_asset(aid)
            # Reset simulated pipeline working copy to original_path for clean test
            asset["current_path"] = asset["original_path"]
            res = cp.run(asset)
            m = res.metadata
            store[aid] = (m["main_category"], m["composition_type"], res.confidence)
            print(f"  ID #{aid:3d}: cat={m['main_category']:12s} comp={m['composition_type']:17s} conf={res.confidence:5.1f}% ver={m['classifier_version']} std={m['border_std']:.1f} q_u={m['q_uniformity']:.2f} comps={m['component_count']}")

    diffs = [aid for aid in target_ids if run1[aid] != run2[aid]]
    print(f"\nIdempotency Check: {len(target_ids) - len(diffs)}/{len(target_ids)} identical | Diffs: {diffs}")

    # Also test idempotency EVEN IF current_path was mutated by BG removal!
    print("\n--- Run 3 (Simulating mutated current_path from prior run) ---")
    run3_diffs = []
    for aid in target_ids:
        asset = db.get_asset(aid)
        res3 = cp.run(asset)
        m3 = res3.metadata
        val3 = (m3["main_category"], m3["composition_type"], res3.confidence)
        if val3 != run1[aid]:
            run3_diffs.append((aid, run1[aid], val3))
    print(f"Idempotency with mutated current_path: {len(target_ids) - len(run3_diffs)}/{len(target_ids)} identical | Diffs: {run3_diffs}")

    # 1c. Splitter test on #52 and #53: verify 16 boxes, draw numbered boxes
    print(f"\n=== 1c. SPLITTER ON #52 AND #53 (Version {SPLITTER_VERSION}) ===")
    sp = SplitterProcessor()
    out_dir = Path("reports/validation/pass8_splitter")
    out_dir.mkdir(parents=True, exist_ok=True)
    for aid in [52, 53]:
        asset = db.get_asset(aid)
        asset["current_path"] = asset["original_path"]
        asset["composition_type"] = "multiple_objects"
        res = sp.run(asset)
        children = res.metadata.get("child_assets", [])
        print(f"Asset #{aid} ({asset['filename']}): verdict={res.recommended_verdict} | cutouts={len(children)} | discarded={res.metadata.get('discarded_fragments')}")
        im = cv2.imread(asset["original_path"])
        with db.get_connection() as conn:
            crows = conn.execute("SELECT id, filename, width, height, metadata_json, filter_verdict, pipeline_confidence FROM assets WHERE parent_asset_id=? ORDER BY id", (aid,)).fetchall()
            print(f"  DB child count now for #{aid}: {len(crows)}")
            for idx, cr in enumerate(crows, 1):
                meta = json.loads(cr["metadata_json"] or "{}")
                bx, by, bw, bh = meta.get("crop_box", (0,0,0,0))
                cv2.rectangle(im, (bx, by), (bx+bw, by+bh), (0, 180, 0), 3)
                cv2.putText(im, str(idx), (bx+8, by+38), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 255), 3)
        cv2.imwrite(str(out_dir / f"asset_{aid}_boxes_{len(crows)}_numbered.png"), im)
        print(f"  Saved numbered boxes visualization: {out_dir / f'asset_{aid}_boxes_{len(crows)}_numbered.png'}")

if __name__ == "__main__":
    main()
