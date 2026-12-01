import json
data = json.loads(open("reports/validation/pass8_results_40_dev.json", encoding="utf-8").read())
for target_id in (31, 69, 76, 87, 88, 144):
    r = next(x for x in data if x["asset_id"] == target_id)
    print(f"=== ID {target_id}: verdict={r['verdict']} | flags={r['active_risk_flags']} | warnings={r['warnings']} ===")
    for k, sr in r.get("step_results", {}).items():
        print(f"  step={k}: verdict={sr.get('recommended_verdict')} | what={sr.get('what_changed')} | warn={sr.get('warnings')}")
