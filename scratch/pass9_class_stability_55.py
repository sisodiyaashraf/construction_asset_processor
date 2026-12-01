import sys
sys.path.insert(0, ".")
from core.database import db
from core.processors.classification_processor import ClassificationProcessor, CLASSIFIER_VERSION

TARGET_15 = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]
DEV_40 = [11, 12, 13, 15, 18, 20, 21, 23, 24, 31, 32, 33, 37, 46, 47, 64, 68, 69, 76, 86, 87, 88, 89, 95, 97, 108, 116, 120, 122, 123, 124, 126, 133, 135, 136, 137, 141, 144, 145, 152]
ALL_55 = TARGET_15 + DEV_40

clf = ClassificationProcessor()

def run_batch(label: str, mutate_current: bool = False):
    out = {}
    for aid in ALL_55:
        a = dict(db.get_asset(aid))
        if mutate_current:
            # Simulate prior mutated current_path pointing to another crop/trimmed PNG if available, or original_path != current_path
            a["current_path"] = "reports/validation/pass8_splitter/asset_52_boxes_16_numbered.png"
        else:
            a["current_path"] = a["original_path"]
        res = clf.run(a)
        m = res.metadata
        out[aid] = (
            m.get("main_category"),
            m.get("composition_type"),
            round(res.confidence, 1),
            bool(m.get("uncertain_classification")),
            m.get("classifier_version"),
        )
    print(f"Batch [{label}]: classified {len(out)} assets (version={CLASSIFIER_VERSION})")
    return out

r1 = run_batch("Clean Run 1", mutate_current=False)
r2 = run_batch("Clean Run 2", mutate_current=False)
r3 = run_batch("Mutated current_path Run 3", mutate_current=True)

diffs_12 = [aid for aid in ALL_55 if r1[aid] != r2[aid]]
diffs_13 = [aid for aid in ALL_55 if r1[aid] != r3[aid]]
print(f"Diffs Run1 vs Run2 ({len(diffs_12)}/55): {diffs_12}")
print(f"Diffs Run1 vs Mutated Run3 ({len(diffs_13)}/55): {diffs_13}")
if not diffs_12 and not diffs_13:
    print("IDEMPOTENCY PASSED: 55/55 IDENTICAL across Run 1, Run 2, and Mutated current_path Run 3!")
for aid in (1, 2, 3, 29, 32, 33, 52, 53, 54, 65, 159):
    print(f"  Sample ID #{aid:3d}: {r1[aid]}")
