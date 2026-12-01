"""
Evaluate Detector Precision and Recall strictly from human ground_truth labels (labeled_by = 'human').
Never counts system/pending rows; prints 'not measured' when human labels do not exist.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, ".")
from core.database import db


def compute_metrics_by_detector():
    with db.get_connection() as conn:
        rows = conn.execute(
            """
            SELECT asset_id, candidate_type, user_label, labeled_by, source, notes
            FROM ground_truth
            WHERE labeled_by = 'human'
              AND user_label IN ('real', 'not_real', 'flagged_watermark', 'rejected')
            ORDER BY id ASC
            """
        ).fetchall()

    if not rows:
        return {
            "status": "not measured",
            "human_labeled_count": 0,
            "detectors": {
                "gemini_sparkle": {"status": "not measured", "human_labels": 0, "precision": None, "recall": None},
                "text_inpaint": {"status": "not measured", "human_labels": 0, "precision": None, "recall": None},
                "scene_text": {"status": "not measured", "human_labels": 0, "precision": None, "recall": None},
            },
        }

    # Map candidate_type -> detector bucket
    buckets = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0, "total": 0})
    for r in rows:
        ctype = (r["candidate_type"] or "").lower()
        lbl = (r["user_label"] or "").lower()
        if "sparkle" in ctype or r["source"] == "sparkle_sweep_unverified":
            det = "gemini_sparkle"
        elif "scene_text" in ctype or "protected_flag" in ctype:
            det = "scene_text"
        elif "text" in ctype:
            det = "text_inpaint"
        else:
            det = ctype or "other"

        buckets[det]["total"] += 1
        if lbl in ("real",):
            buckets[det]["tp"] += 1
        elif lbl in ("not_real", "rejected"):
            buckets[det]["fp"] += 1
        elif lbl == "flagged_watermark":
            buckets["gemini_sparkle"]["fn"] += 1

    out = {"status": "measured", "human_labeled_count": len(rows), "detectors": {}}
    for det, c in buckets.items():
        tp, fp, fn = c["tp"], c["fp"], c["fn"]
        prec = round(tp / float(tp + fp), 4) if (tp + fp) > 0 else None
        rec = round(tp / float(tp + fn), 4) if (tp + fn) > 0 else None
        out["detectors"][det] = {
            "status": "measured" if (tp + fp) > 0 else "not measured",
            "human_labels": c["total"],
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": prec if prec is not None else "not measured",
            "recall": rec if rec is not None else "not measured",
        }
    return out


if __name__ == "__main__":
    summary = compute_metrics_by_detector()
    print(json.dumps(summary, indent=2))
