import sys
sys.path.insert(0, ".")
from core.database import db
from core.pipeline_engine import PipelineEngine, PipelineProfile

engine = PipelineEngine(profile=PipelineProfile.get_preset("Balanced"))
for aid in (31, 76, 144):
    asset = db.get_asset(aid)
    res = engine.run_asset(asset, force=True)
    v = res["verdict"]
    val = res["step_results"].get("validate", {})
    print(f"ID {aid}: verdict={v} | conf={res['confidence']} | validate={val.get('recommended_verdict')} | what={val.get('what_changed')} | res_evals={val.get('metadata', {}).get('residual_evaluations')}")
