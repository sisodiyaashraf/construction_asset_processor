import sys, os
sys.path.insert(0, os.path.abspath("."))
import json
from core.database import db

for aid in (51, 55):
    cp = db.get_pipeline_checkpoint(aid)
    if cp:
        print("=" * 60)
        print(f"CHECKPOINT {aid}")
        step_res = cp.get("step_results", {})
        for sname in ("text_cleanup", "watermark_cleanup", "validate"):
            if sname in step_res:
                print(f"  {sname}:")
                meta = step_res[sname].get("metadata", {})
                print(f"    meta: {meta}")
                print(f"    out: {step_res[sname].get('output_path')}")
