import json

with open("reports/validation/pipeline_run_results.json") as f:
    items = json.load(f)

print(f"{'ID':<4} | {'Filename':<42} | {'Verdict':<15} | {'Conf':<6} | {'Inpaints':<8} | {'Warnings'}")
print("-" * 115)
for it in items:
    aid = it['id']
    fn = it['filename'][:40]
    vd = it['verdict']
    cf = f"{it['confidence']:.1f}%"
    inp = it['inpaint_count']
    warns = "; ".join(it.get('warnings', []))
    print(f"{aid:<4} | {fn:<42} | {vd:<15} | {cf:<6} | {inp:<8} | {warns[:35]}")
