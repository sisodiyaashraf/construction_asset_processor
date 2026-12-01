import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.database import db
from core.processors.classification_processor import ClassificationProcessor

def test_idempotency():
    target_ids = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]
    proc = ClassificationProcessor()
    
    run1 = {}
    run2 = {}
    
    print("Run 1:")
    for aid in target_ids:
        asset = db.get_asset(aid)
        res1 = proc.run(asset)
        cat1 = res1.metadata.get("main_category")
        comp1 = res1.metadata.get("composition_type")
        conf1 = res1.confidence
        run1[aid] = (cat1, comp1, conf1)
        print(f"Asset #{aid:3d} ({asset['filename'][:30]:30s}): cat={cat1:15s} comp={comp1:18s} conf={conf1:.1f}")

    print("\nRun 2:")
    for aid in target_ids:
        asset = db.get_asset(aid)
        res2 = proc.run(asset)
        cat2 = res2.metadata.get("main_category")
        comp2 = res2.metadata.get("composition_type")
        conf2 = res2.confidence
        run2[aid] = (cat2, comp2, conf2)

    diffs = []
    for aid in target_ids:
        if run1[aid] != run2[aid]:
            diffs.append((aid, run1[aid], run2[aid]))

    if diffs:
        print(f"\nFAILED IDEMPOTENCY: {len(diffs)} differences found!")
        for aid, r1, r2 in diffs:
            print(f"Asset #{aid}: Run1={r1} != Run2={r2}")
        sys.exit(1)
    else:
        print("\nPASSED IDEMPOTENCY: All 15 assets classified identically across successive runs!")

if __name__ == "__main__":
    test_idempotency()
