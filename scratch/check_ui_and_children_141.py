import json
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
r = json.load(open(ROOT / "reports/validation/pass13_results_15.json")) + json.load(open(ROOT / "reports/validation/pass13_results_40_dev.json"))
print("=== ALL ASSETS WITH ui_signals inside_ocr >= 1 OR category == ui ===")
for x in r:
    m = x["step_results"]["classification"]["metadata"]
    ui = m.get("ui_signals", {})
    if ui.get("inside_ocr", 0) >= 1 or m.get("category") == "ui":
        print(f"  #{x['asset_id']:3d} cat={m.get('category'):12s} comp={m.get('composition_type'):16s} cb={int(bool(m.get('is_checkerboard_background')))} ui={ui}")

print("\n=== #141 & #37 SPLITTER STEP METADATA ===")
for aid in (37, 141):
    x = [z for z in r if z["asset_id"] == aid][0]
    sm = x["step_results"]["splitter"]["metadata"]
    print(f"  #{aid}: keys={list(sm.keys())} comps={sm.get('components_count')} disc={sm.get('discarded_fragments')} method={sm.get('detection_method')}")
