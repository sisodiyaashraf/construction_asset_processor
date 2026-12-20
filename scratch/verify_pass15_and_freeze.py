"""Print exact Pass 15 verification details (#52/#53, diffs vs P13 & P14, 39 sparkle bounds, 161 sparkle hits) and save config_snapshot_pre_eval_v9.json."""
import json
from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

s15 = json.load(open(ROOT / "reports/validation/pass15_summary.json", encoding="utf-8"))
r15 = json.load(open(ROOT / "reports/validation/pass15_results_15.json", encoding="utf-8"))
r40 = json.load(open(ROOT / "reports/validation/pass15_results_40_dev.json", encoding="utf-8"))
P15 = {int(x["asset_id"]): x for x in (r15 + r40)}

print("=== 1C: #52 AND #53 IN PASS 15 ===")
for pid in (52, 53):
    pr = P15[pid]
    ch = pr["step_results"]["splitter"]["metadata"]["child_assets"]
    print(f"Parent #{pid}: verdict={pr['verdict']} conf={pr['confidence']} flags={pr['active_risk_flags']} children={len(ch)}")
    for c in ch:
        print(f"  item#{c['index']:2d}: verdict={c['verdict']:10s} conf={c['confidence']:5.2f} tier={c['severity_tier']:8s} grp={c['review_group']:14s} flags={c['flags']}")

print("\n=== 3A: PASS 15 BLOCKING LEFTOVER ARTIFACT & ALPHA HOLE CHILDREN ===")
for aid in sorted(P15):
    for c in P15[aid]["step_results"].get("splitter", {}).get("metadata", {}).get("child_assets", []):
        if c["severity_tier"] == "blocking":
            print(f"  P#{aid:3d} item#{c['index']:2d} conf={c['confidence']:5.2f} grp={c['review_group']:18s} reasons={c['reasons']}")

print("\n=== 5C: ALL 39 DEV55 SPARKLE REMOVALS (k_est, shift, bounds) ===")
for row in s15["sparkle_dev55"]:
    b = "BOUND!" if row["at_bound"] else "ok"
    print(f"  #{row['asset_id']:3d}: k={row['k_est']:.3f} shift={row['shift']} sig={row['sigma']} sc={row['score_before']}->{row['score_after']} meth={row['removal_method']} {b}")

print("\n=== 5D: ALL 161 SPARKLE HITS (N=" + str(len(s15["sparkle_161_hits"])) + ") ===")
for h in s15["sparkle_161_hits"]:
    st = h.get("star_shape") or {}
    print(f"  #{h['asset_id']:3d} {'DEV' if h['in_dev55'] else 'NON'} sc={h['score']:.4f} route={h['route']:18s} rem={str(h['would_be_removed']):5s} cos4={st.get('cos4')} sym4={st.get('sym4_frac')} c90={st.get('hp_c90')} hp_sn={st.get('hp_sn')} dL={st.get('dL_all')}")

print("\n=== DIFFS VS PASS 13 (N=" + str(len(s15["diffs_vs_pass13"])) + ") ===")
for d in s15["diffs_vs_pass13"]:
    print(" ", d)

print("\n=== DIFFS VS PASS 14 (N=" + str(len(s15["diffs_vs_pass14"])) + ") ===")
for d in s15["diffs_vs_pass14"]:
    print(" ", d)

# Save config_snapshot_pre_eval_v9.json
v8 = json.load(open(ROOT / "reports/validation/config_snapshot_pre_eval_v8.json", encoding="utf-8"))
v9 = json.loads(json.dumps(v8))
from core.processors.splitter_processor import SPLITTER_VERSION
from core.watermark_engine import (
    ENGINE_VERSION,
    LOW_SCORE_GATE_CEILING,
    LOW_SCORE_MIN_COS4,
    LOW_SCORE_MIN_SYM4_FRAC,
    LOW_SCORE_MIN_HP_C90,
    LOW_SCORE_MIN_HP_SN,
    LOW_SCORE_MIN_DL_ALL,
)
v9["timestamp"] = datetime.now().astimezone().isoformat()
v9["tag_target"] = "pre-eval-v9"
v9["git"]["base_commit_before_tag"] = "ff76dd2"
v9["pipeline_configuration"]["splitter_version"] = SPLITTER_VERSION
v9["pipeline_configuration"]["watermark_engine_version"] = ENGINE_VERSION
v9["processor_thresholds"]["watermark_processor"]["low_score_star_symmetry_gate"] = {
    "score_ceiling": LOW_SCORE_GATE_CEILING,
    "min_cos4": LOW_SCORE_MIN_COS4,
    "min_sym4_frac": LOW_SCORE_MIN_SYM4_FRAC,
    "min_hp_c90": LOW_SCORE_MIN_HP_C90,
    "min_hp_sn": LOW_SCORE_MIN_HP_SN,
    "min_dL_all": LOW_SCORE_MIN_DL_ALL,
    "fail_action": "flag_and_queue_no_removal",
}
v9["processor_thresholds"]["watermark_processor"]["adaptive_fit_masked_align_margin"] = 0.015
v9["processor_thresholds"]["splitter"]["separate_parent_and_child_verdicts"] = True
v9["processor_thresholds"]["splitter"]["child_blocking_min_confidence"] = 70.0
v9["processor_thresholds"]["splitter"]["child_advisory_low_conf_band"] = [70.0, 85.0]
v9["processor_thresholds"]["splitter"]["dropped_region_blocking_min_area_ratio"] = 0.03
v9["processor_thresholds"]["splitter"]["alpha_holes_min_px_sat20"] = 120
v9["processor_thresholds"]["splitter"]["child_ocr_plausibility_enforced"] = True
v9["processor_thresholds"]["splitter"]["child_ocr_prefilter_batched_sha256_cached"] = True
v9["processor_thresholds"]["splitter"]["fast_white_cutout_border_floodfill"] = True
v9["processor_thresholds"]["background_removal"]["grabcut_proxy_max_dim"] = 512

out_v9 = ROOT / "reports/validation/config_snapshot_pre_eval_v9.json"
out_v9.write_text(json.dumps(v9, indent=2), encoding="utf-8")
print(f"\nSaved {out_v9}")
