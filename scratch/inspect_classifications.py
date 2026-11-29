import json

with open("reports/validation/pipeline_run_results.json") as f:
    items = json.load(f)

for it in items:
    aid = it["id"]
    st = it.get("steps", {}).get("classification", {})
    wc = st.get("what_changed", "")
    cf = st.get("confidence", 0.0)
    print(f"Asset #{aid:3d}: Conf={cf:.1f}% | {wc}")
