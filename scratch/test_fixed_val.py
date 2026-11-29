import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.processors.validation_processor import ValidationProcessor

for aid in (51, 55):
    print("=" * 60)
    print(f"TESTING VAL RUN FOR ASSET {aid}")
    cp = db.get_pipeline_checkpoint(aid)
    asset = db.get_asset(aid)
    working_asset = dict(asset)
    working_asset.update(cp)
    working_asset.pop("processed_path", None)
    step_res = cp.get("step_results", {})
    
    if aid == 51:
        working_asset["watermark_candidates_inpainted"] = step_res.get("watermark_cleanup", {}).get("metadata", {}).get("candidates", [])
        working_asset["wm_inpaint_path"] = step_res.get("watermark_cleanup", {}).get("output_path")
    elif aid == 55:
        working_asset["text_regions_inpainted"] = step_res.get("text_cleanup", {}).get("metadata", {}).get("regions", [])
        working_asset["text_inpaint_path"] = step_res.get("text_cleanup", {}).get("output_path")

    val = ValidationProcessor()
    res = val.run(working_asset)
    print("Verdict:", res.recommended_verdict)
    print("Warnings:", res.warnings)
    print("Residual evaluations:", res.metadata.get("residual_evaluations"))
