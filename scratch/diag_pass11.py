import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from core.database import db

p9 = {r["asset_id"]: r for r in json.load(open("reports/validation/pass9_results_15.json")) + json.load(open("reports/validation/pass9_results_40_dev.json"))}
p10 = {r["asset_id"]: r for r in json.load(open("reports/validation/pass10_results_15.json")) + json.load(open("reports/validation/pass10_results_40_dev.json"))}

print("=== PART 1: PASS 9 vs PASS 10 FOR 3, 26, 27, 29, 46, 51 ===")
for aid in (3, 26, 27, 29, 46, 51):
    a = db.get_asset(aid)
    print(f"\n--- ID {aid} | {a['filename']} | {a['width']}x{a['height']} ---")
    print("orig_path:", a["original_path"])
    for tag, res in (("P9", p9[aid]), ("P10", p10[aid])):
        sr = res["step_results"]
        cls_m = sr.get("classification", {}).get("metadata", {})
        tc = sr.get("text_cleanup", {})
        tc_m = tc.get("metadata", {})
        wm = sr.get("watermark_cleanup", {})
        wm_m = wm.get("metadata", {})
        sp = sr.get("splitter", {})
        sp_m = sp.get("metadata", {})
        tc_inp_cnt = len(tc_m.get("regions", [])) if tc.get("output_path") else 0
        wm_inp_cnt = len(wm_m.get("candidates_inpainted", [])) if wm.get("output_path") else 0
        sp_cnt = sp_m.get("components_count", 0)
        print(
            f"  {tag}: verdict={res['verdict']} conf={res['confidence']} qual={res['quality_score']}\n"
            f"       cls=({cls_m.get('category')}/{cls_m.get('composition_type')}, ver={cls_m.get('classifier_version')}, "
            f"b_std={cls_m.get('border_std'):.2f}, b_mean={cls_m.get('border_mean'):.1f}, q_unif={cls_m.get('q_uniformity')}, "
            f"comps={cls_m.get('component_count')}, uncertain={cls_m.get('uncertain_classification')}, scores={cls_m.get('scores')})\n"
            f"       steps={list(sr.keys())}\n"
            f"       text_inp={tc_inp_cnt} (flag={tc_m.get('ocr_regions', 0)}, out={tc.get('output_path')})\n"
            f"       wm_inp={wm_inp_cnt} (out={wm.get('output_path')})\n"
            f"       split_cnt={sp_cnt} (disc={sp_m.get('discarded_fragments', 0)}, what={sp.get('what_changed')})"
        )
