import json
from pathlib import Path

res_file = Path("reports/validation/pipeline_run_results.json")
if res_file.exists():
    with open(res_file) as f:
        data = json.load(f)
    for item in data:
        if item['id'] in (51, 55):
            print("==========================================")
            print("ASSET", item['id'], item['filename'])
            print("Verdict:", item['verdict'], "Conf:", item['confidence'])
            print("Inpaint count:", item['inpaint_count'])
            print("Current path:", item['current_path'])
            print("Warnings:", item['warnings'])
            print("Prompt fix:", item.get('prompt_fix'))
            for sname, sdata in item['steps'].items():
                print(f"  [{sname}]: changed={sdata.get('changed')}, verdict={sdata.get('verdict')}, what={sdata.get('what_changed')}")
