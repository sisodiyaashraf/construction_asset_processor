import json
from pathlib import Path

for label, path in [
    ("PASS 7 (15 targets file: pipeline_run_results_pass5.json)", "reports/validation/pipeline_run_results_pass5.json"),
    ("PASS 7 (40 dev file: pipeline_run_holdout_pass5.json)", "reports/validation/pipeline_run_holdout_pass5.json"),
]:
    p = Path(path)
    if not p.exists():
        print("MISSING", path)
        continue
    data = json.loads(p.read_text(encoding="utf-8"))
    verdicts = {}
    for r in data:
        v = r.get("verdict")
        verdicts[v] = verdicts.get(v, 0) + 1
    rev_rate = sum(val for k, val in verdicts.items() if k not in ("GAME_READY", "SPLIT_COMPLETE")) / len(data) * 100.0
    print(f"=== {label} (n={len(data)}) ===")
    for k, val in sorted(verdicts.items()):
        print(f"  {k}: {val} ({val/len(data)*100:.1f}%)")
    print(f"  Review Rate: {rev_rate:.1f}%")
