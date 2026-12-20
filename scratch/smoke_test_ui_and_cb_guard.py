"""Fast smoke test on #37 and #86 using real PipelineEngine(Balanced) before full cold DEV55 run."""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.pipeline_engine import PipelineEngine, PipelineProfile

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
targets = [dict(conn.execute("SELECT * FROM assets WHERE id = ?", (aid,)).fetchone()) for aid in (37, 86)]
conn.close()

pe = PipelineEngine(PipelineProfile.get_preset("Balanced"))
for a in targets:
    res = pe.run_asset(a, force=True)
    sr = res["step_results"]
    cls_m = sr.get("classification", {}).get("metadata", {})
    wm_m = sr.get("watermark_cleanup", {}).get("metadata", {})
    bg_m = sr.get("background_removal", {}).get("metadata", {})
    txt_m = sr.get("text_cleanup", {}).get("metadata", {})
    sp_m = sr.get("splitter", {}).get("metadata", {})
    print(f"=== ASSET #{a['id']} ({a['filename']}) ===")
    print(f"  verdict={res['verdict']} conf={res['confidence']} q={res['quality_score']} flags={res['active_risk_flags']}")
    print(f"  CLS: cat={cls_m.get('category')} comp={cls_m.get('composition_type')} ui={cls_m.get('ui_signals')}")
    print(f"  WM:  removed={wm_m.get('removed_count')} rec={sr.get('watermark_cleanup', {}).get('recommended_verdict')} methods={wm_m.get('method_counts')}")
    print(f"  BG:  rec={sr.get('background_removal', {}).get('recommended_verdict')} leak={bg_m.get('enclosed_light_leak_px')} near={bg_m.get('near_border_light_changed_px')} holes={bg_m.get('interior_holes_px')} path={bg_m.get('transparent_path')}")
    print(f"  TXT: rec={sr.get('text_cleanup', {}).get('recommended_verdict')} count={txt_m.get('text_regions_count')} ui_logged={len(txt_m.get('ui_logged_text', []))}")
    print(f"  SP:  rec={sr.get('splitter', {}).get('recommended_verdict')} comps={sp_m.get('components_count')} disc={sp_m.get('discarded_fragments')}")
