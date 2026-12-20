"""Pass 14 Final Verification:
1) Print full signed sparkle table, possibly_missed_objects, P#3 children, #141 small_items, DEV15 & DEV55 diffs vs Pass 13
2) Check DB human labels + run scripts/evaluate_detector_metrics.py
3) Test headless CandidateReviewQueueWidget loaders (108 sparkles, non-ready children, small_items, text_inpaints, scene_text_flags)
4) Save exact reports/validation/config_snapshot_pre_eval_v8.json
"""
import json
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

s14 = json.load(open(ROOT / "reports/validation/pass14_summary.json", encoding="utf-8"))
r15 = json.load(open(ROOT / "reports/validation/pass14_results_15.json", encoding="utf-8"))
r40 = json.load(open(ROOT / "reports/validation/pass14_results_40_dev.json", encoding="utf-8"))
p13_15 = json.load(open(ROOT / "reports/validation/pass13_results_15.json", encoding="utf-8"))
p13_40 = json.load(open(ROOT / "reports/validation/pass13_results_40_dev.json", encoding="utf-8"))
p13_map = {int(x["asset_id"]): x for x in (p13_15 + p13_40)}

p13_wm_cands = sum(len(x.get("step_results",{}).get("watermark_cleanup",{}).get("metadata",{}).get("candidates",[])) for x in (p13_15 + p13_40))
print("=" * 72)
print(f"SPARKLE SIGNED SCORES ON DEV55 (N={len(s14['sparkle_signed_dev55'])}; Pass 13 had {p13_wm_cands})")
print("=" * 72)
all_p14_map = {int(x["asset_id"]): x for x in (r15 + r40)}
for r in s14["sparkle_signed_dev55"]:
    aid = r["asset_id"]
    cand = all_p14_map[aid]["step_results"]["watermark_cleanup"]["metadata"]["candidates"][0]
    tag = "*NEW7*" if r["is_new7"] else "      "
    print(
        f"  {tag} #{aid:3d} ({r['gate_route']:18s}) "
        f"u={r['signed_u_pre']:+.4f}->{r['signed_u_post']:+.4f} "
        f"m={r['signed_m_pre']:+.4f}->{r['signed_m_post']:+.4f} "
        f"inv_u={r['inverse_star_u_post']:+.4f} inv_m={r['inverse_star_m_post']:+.4f} "
        f"k={cand.get('k_est')} shift={cand.get('shift')} sig={cand.get('sigma')} rev={r['reverted']} meth={cand.get('removal_method')}"
    )

print("\n" + "=" * 72)
print("POSSIBLY MISSED OBJECTS (SPLITTER DROPS >= 0.5% PARENT AREA)")
print("=" * 72)
for m in s14["child_audit"]["possibly_missed_objects"]:
    print(f"  Parent #{m['parent_id']:3d} ({m['filename']}) count={m['count']}:")
    for it in m["items"]:
        print(f"    bbox={it['bbox']} area={it['area_ratio']*100:.2f}% aspect={it['aspect']} fill={it['fill_ratio']} reason={it['drop_reason']} crop={it.get('crop_path')}")

print("\n" + "=" * 72)
print("P#3 ALL CHILDREN IN PASS 14")
print("=" * 72)
for c in s14["child_audit"]["pass13_9_sheets"]["p3_children"]:
    print(f"  item #{c['index']:2d}: verdict={c['verdict']:12s} conf={c['confidence']:5.2f} group={str(c['review_group']):18s} reason={c.get('artifact_reason')} crop={c.get('artifact_crop')}")

print("\n#141 small_items:", len(s14["child_audit"]["pass13_9_sheets"]["id141_small_items"]), s14["child_audit"]["pass13_9_sheets"]["id141_small_items"])
# Check #141 child details
r141 = [x for x in (r15 + r40) if int(x["asset_id"]) == 141][0]
ch141 = r141["step_results"]["splitter"]["metadata"]["child_assets"]
print(f"#141 total children={len(ch141)} (was {p13_map[141]['children_counts']}) verdicts={dict(Counter(c['verdict'] for c in ch141))} groups={dict(Counter(c.get('review_group') or 'none' for c in ch141))}")

print("\n" + "=" * 72)
print(f"ALL DIFFS PASS 13 -> PASS 14 (N={len(s14['diffs_vs_pass13'])})")
print("=" * 72)
for d in s14["diffs_vs_pass13"]:
    aid = d["asset_id"]
    cur = [x for x in (r15 + r40) if int(x["asset_id"]) == aid][0]
    cls_cur = cur["step_results"].get("classification", {}).get("metadata", {})
    cls_old = p13_map[aid]["step_results"].get("classification", {}).get("metadata", {})
    print(
        f"  #{aid:3d}: {d['pass13_verdict']:14s} -> {d['pass14_verdict']:14s} "
        f"| flags {d['pass13_flags']} -> {d['pass14_flags']} "
        f"| ch {d['pass13_children']} -> {d['pass14_children']}"
    )

print("\n" + "=" * 72)
print("PART 5: HUMAN LABELS & HEADLESS REVIEW QUEUE VERIFICATION")
print("=" * 72)
conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
gt_human = conn.execute(
    "SELECT candidate_type, COUNT(*) FROM ground_truth WHERE labeled_by = 'human' GROUP BY candidate_type"
).fetchall()
gt_all = conn.execute(
    "SELECT labeled_by, candidate_type, COUNT(*) FROM ground_truth GROUP BY labeled_by, candidate_type"
).fetchall()
conn.close()
print("Human-labeled counts by detector/candidate_type:", gt_human)
print("All ground_truth counts:", gt_all)

ev = subprocess.run(
    [sys.executable, str(ROOT / "scripts/evaluate_detector_metrics.py")],
    capture_output=True,
    text=True,
    cwd=str(ROOT),
)
print("evaluate_detector_metrics.py exit=", ev.returncode)
print(ev.stdout.strip())
if ev.stderr.strip():
    print("stderr:", ev.stderr.strip())

# Headless Qt UI check (offscreen)
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from ui.views.candidate_review_queue import CandidateReviewQueueWidget

app = QApplication.instance() or QApplication([])
w = CandidateReviewQueueWidget()
w.load_unverified_sparkles()
sp_items = list(w._all_candidates)
w.load_non_ready_children()
nr_items = list(w._all_candidates)
w.load_small_items()
sm_items = list(w._all_candidates)
w.load_text_inpaints()
tx_items = list(w._all_candidates)
w.load_scene_text_flags()
sc_items = list(w._all_candidates)

print(f"UI load_unverified_sparkles: {len(sp_items)} (dev_or_nondev pending in ground_truth={sum(1 for _,t,c in gt_all if t=='Gemini Sparkle Mark')})")
print(f"UI load_non_ready_children: {len(nr_items)} (groups={dict(Counter(x.get('review_group') or 'none' for x in nr_items))})")
print(f"UI load_small_items: {len(sm_items)}")
print(f"UI load_text_inpaints: {len(tx_items)}")
print(f"UI load_scene_text_flags: {len(sc_items)}")

# Save config_snapshot_pre_eval_v8.json based on v7 + Pass 14 additions
v7 = json.load(open(ROOT / "reports/validation/config_snapshot_pre_eval_v7.json", encoding="utf-8"))
v8 = json.loads(json.dumps(v7))
from datetime import datetime
from core.processors.classification_processor import CLASSIFIER_VERSION
from core.processors.splitter_processor import SPLITTER_VERSION
from core.watermark_engine import (
    ENGINE_VERSION,
    MAX_INVERSE_STAR_UNMASKED_NCC,
    MAX_INVERSE_STAR_MASKED_NCC,
    MIN_SIGNED_POST_UNMASKED_NCC,
    MIN_SIGNED_POST_MASKED_NCC,
)
v8["timestamp"] = datetime.now().astimezone().isoformat()
v8["tag_target"] = "pre-eval-v8"
v8["git"]["base_commit_before_tag"] = "06fca9a"
v8["pipeline_configuration"]["classifier_version"] = CLASSIFIER_VERSION
v8["pipeline_configuration"]["splitter_version"] = SPLITTER_VERSION
v8["pipeline_configuration"]["watermark_engine_version"] = ENGINE_VERSION
v8["processor_thresholds"]["watermark_processor"]["inverse_star_unmasked_max"] = MAX_INVERSE_STAR_UNMASKED_NCC
v8["processor_thresholds"]["watermark_processor"]["inverse_star_masked_max"] = MAX_INVERSE_STAR_MASKED_NCC
v8["processor_thresholds"]["watermark_processor"]["signed_post_unmasked_min"] = MIN_SIGNED_POST_UNMASKED_NCC
v8["processor_thresholds"]["watermark_processor"]["signed_post_masked_min"] = MIN_SIGNED_POST_MASKED_NCC
v8["processor_thresholds"]["watermark_processor"]["adaptive_reverse_alpha_fit"] = True
v8["processor_thresholds"]["classification"]["ui_prefilter"] = {
    "min_slate_fg_frac": 0.18,
    "min_solid_panels": 5,
    "signal_cache_path": "data/classification_cache.json",
}
v8["processor_thresholds"]["splitter"]["child_min_confidence"] = 85.0
v8["processor_thresholds"]["splitter"]["leftover_artifact_detector"] = True
v8["processor_thresholds"]["splitter"]["small_items_group"] = {
    "max_parent_area_ratio": 0.008,
    "max_sibling_p75_ratio": 0.45,
}
v8["processor_thresholds"]["splitter"]["possibly_missed_object_min_area_ratio"] = 0.005
v8["processor_thresholds"]["background_removal"]["checkerboard_hi_band_offset"] = 14.0

out_v8 = ROOT / "reports/validation/config_snapshot_pre_eval_v8.json"
out_v8.write_text(json.dumps(v8, indent=2), encoding="utf-8")
print(f"\nSaved {out_v8}")
