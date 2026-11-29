import json

with open("reports/validation/pipeline_run_results.json") as f:
    items = json.load(f)

for it in items:
    aid = it["id"]
    fn = it["filename"]
    vd = it["verdict"]
    cf = it["confidence"]
    inp = it["inpaint_count"]
    warns = it.get("warnings", [])
    print(f"Asset #{aid:3d} ({fn[:30]}): Verdict={vd}, Conf={cf:.1f}%, Inpaints={inp}")
    if warns:
        for w in warns:
            print(f"    - {w}")
    else:
        print("    - (No warnings)")
