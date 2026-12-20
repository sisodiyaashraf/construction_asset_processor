import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import json
import shutil
import sys
from pathlib import Path
import cv2
import numpy as np

sys.path.insert(0, ".")
from PySide6.QtWidgets import QApplication
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine
from core.processors.classification_processor import ClassificationProcessor, CLASSIFIER_VERSION
from core.processors.text_processor import TextProcessor
from ui.views.candidate_review_queue import CandidateReviewQueueWidget

TARGET_15 = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]
DEV_40 = [11, 12, 13, 15, 18, 20, 21, 23, 24, 31, 32, 33, 37, 46, 47, 64, 68, 69, 76, 86, 87, 88, 89, 95, 97, 108, 116, 120, 122, 123, 124, 126, 133, 135, 136, 137, 141, 144, 145, 152]
ALL_55 = TARGET_15 + DEV_40

def main():
    # 1. 2c sweep with v3.2.0 + enqueue unverified
    eng = WatermarkDetectionEngine()
    out_sp = Path("reports/validation/pass10_sparkle")
    tiles_dir = out_sp / "sweep_tiles_v4"
    if tiles_dir.exists():
        shutil.rmtree(tiles_dir)
    tiles_dir.mkdir(parents=True, exist_ok=True)
    with db.get_connection() as conn:
        rows161 = conn.execute("SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()
    hits = []
    for r in rows161:
        im = cv2.imread(r["original_path"], cv2.IMREAD_COLOR)
        if im is None:
            continue
        cands, _ = eng.detect_gemini_sparkles(im)
        for c in cands:
            x, y, w, h = c["x"], c["y"], c["width"], c["height"]
            patch = im[y:y+h, x:x+w]
            up = cv2.resize(patch, (w * 4, h * 4), interpolation=cv2.INTER_NEAREST)
            cp = tiles_dir / f"id_{r['id']}_{c['corner'].replace('-','_')}.png"
            cv2.imwrite(str(cp), up)
            hits.append({
                "asset_id": r["id"], "filename": r["filename"], "corner": c["corner"],
                "ncc_score": c["ncc_score"], "box_x": x, "box_y": y, "box_w": w, "box_h": h,
                "candidate_type": c["candidate_type"], "crop_path": str(cp), "prior": c.get("position_prior"),
            })
    enq = db.enqueue_unverified_sparkle_candidates(hits)
    print(f"=== 2c. v3.2.0 161 SWEEP: {len(hits)} hits (canonical={sum(1 for h in hits if h['prior']=='canonical_br')}), enqueued={enq} (all unverified/system) ===")

    # 2. 4b & 4c: signal-only classifier (#32, #33 + 55x3 idempotency)
    clf = ClassificationProcessor()
    print(f"\n=== 4b. SIGNAL-ONLY CLASSIFICATION FOR #32 AND #33 (CLASSIFIER_VERSION={CLASSIFIER_VERSION}) ===")
    for aid in (32, 33, 26, 27, 29, 3, 54, 65):
        a = dict(db.get_asset(aid))
        res = clf.run(a)
        m = res.metadata
        print(f"  ID #{aid:3d}: cat={m['main_category']:11s} comp={m['composition_type']:16s} conf={res.confidence:4.1f}% uncertain={m['uncertain_classification']} scores={m['scores']}")

    runs = []
    for lbl, mut in [("R1_clean", False), ("R2_clean", False), ("R3_mutated_current", True)]:
        d = {}
        for aid in ALL_55:
            a = dict(db.get_asset(aid))
            if mut:
                a["current_path"] = "reports/validation/pass8_splitter/asset_52_boxes_16_numbered.png"
            else:
                a["current_path"] = a["original_path"]
            r = clf.run(a)
            d[aid] = (r.metadata["main_category"], r.metadata["composition_type"], r.confidence, r.metadata["uncertain_classification"], r.metadata["classifier_version"])
        runs.append(d)
    d12 = [aid for aid in ALL_55 if runs[0][aid] != runs[1][aid]]
    d13 = [aid for aid in ALL_55 if runs[0][aid] != runs[2][aid]]
    print(f"\n=== 4c. 55-IMAGE x 3-RUN IDEMPOTENCY (v{CLASSIFIER_VERSION}) ===")
    print(f"Diffs R1 vs R2: {d12} ({len(d12)}/55) | Diffs R1 vs Mutated R3: {d13} ({len(d13)}/55)")

    # 3. Req 5: Scene text policy comparison (#3, #26, #27, #29, #37, #86, #120, #141)
    tp = TextProcessor()
    print("\n=== 5. SCENE TEXT POLICY COMPARISON ('needs_review' default vs 'log_only') ===")
    for aid in (3, 26, 27, 29, 37, 86, 120, 141):
        a = dict(db.get_asset(aid))
        # Classify first using pure signals
        c_res = clf.run(a)
        a["main_category"] = c_res.metadata["main_category"]
        a["composition_type"] = c_res.metadata["composition_type"]
        a["current_path"] = a["original_path"]
        res_nr = tp.run(a, settings={"scene_text_policy": "needs_review"})
        res_lo = tp.run(a, settings={"scene_text_policy": "log_only"})
        print(
            f"  ID #{aid:3d} ({a['main_category']}/{a['composition_type']}): "
            f"[needs_review] -> {res_nr.recommended_verdict:12s} | "
            f"[log_only] -> {res_lo.recommended_verdict:12s} | msg={res_lo.what_changed}"
        )

    # 4. Req 6: UI 3-queue loader smoke test
    app = QApplication.instance() or QApplication(sys.argv)
    w = CandidateReviewQueueWidget()
    w.load_unverified_sparkles()
    c_sp = len(w.candidates)
    w.load_text_inpaints()
    c_tx = len(w.candidates)
    w.load_scene_text_flags()
    c_sc = len(w.candidates)
    print(f"\n=== 6. CANDIDATE REVIEW QUEUE ALL-3-QUEUES LOAD ===")
    print(f"Unverified Sparkles: {c_sp} tiles | Text Inpaints: {c_tx} tiles | Scene Text Tiles: {c_sc} tiles")
    w.close()


if __name__ == "__main__":
    main()
