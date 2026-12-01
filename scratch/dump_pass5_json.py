import json
from pathlib import Path
import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db

data = json.load(open("reports/validation/pipeline_run_results_pass5.json"))
print("=== pipeline_run_results_pass5.json ===")
for r in data:
    cls = r.get("step_results", {}).get("classification", {}).get("metadata", {})
    sp = r.get("step_results", {}).get("splitter", {}).get("metadata", {})
    print(f"ID {r['asset_id']:3d} | {r['filename']:46s} | cat={cls.get('main_category')} | comp={cls.get('composition_type')} | sp_cnt={sp.get('components_count')} | verdict={r['verdict']} | conf={r['confidence']}")
