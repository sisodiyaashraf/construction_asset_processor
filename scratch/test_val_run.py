import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.processors.validation_processor import ValidationProcessor

# Reconstruct working_asset exactly as it was when validate ran:
cp = db.get_pipeline_checkpoint(51)
asset = db.get_asset(51)
working_asset = dict(asset)
working_asset.update(cp)
# What was working_asset["current_path"]?
# And what was working_asset["watermark_candidates_inpainted"]?
step_res = cp.get("step_results", {})
working_asset["watermark_candidates_inpainted"] = step_res.get("watermark_cleanup", {}).get("metadata", {}).get("candidates", [])
# In run_asset():
# working_asset["current_path"] = str(res.output_path)
# Let's see:
print("working_asset current_path:", working_asset.get("current_path"))
print("working_asset original_path:", working_asset.get("original_path"))
print("working_asset pipeline_before_path:", working_asset.get("pipeline_before_path"))

val = ValidationProcessor()
res = val.run(working_asset)
print("Validate result:", res.to_dict())
