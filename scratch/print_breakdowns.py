import json

with open("reports/validation/pipeline_run_results.json") as f:
    data = json.load(f)

for item in data:
    b = item["confidence_breakdown"]
    b_str = ", ".join(f"{k}: {v}" for k, v in b.items())
    print(f"ID {item['id']:3d} | {item['verdict']:<16} | conf: {item['confidence']:4.1f}% | breakdown: {{{b_str}}}")
