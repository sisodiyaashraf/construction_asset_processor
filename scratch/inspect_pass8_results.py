import json
from pathlib import Path
import sys
sys.path.insert(0, ".")
from core.database import db

def dump_summary(label, json_path):
    p = Path(json_path)
    if not p.exists():
        print(f"[MISSING] {json_path}")
        return
    data = json.loads(p.read_text(encoding="utf-8"))
    print(f"\n==================== {label} ({len(data)} assets) ====================")
    verdicts = {}
    actions_total = 0
    changed = []
    for r in data:
        aid = r["asset_id"]
        asset = db.get_asset(aid)
        fname = asset["filename"] if asset else "?"
        cls_m = r.get("step_results", {}).get("classification", {}).get("metadata", {})
        cat = cls_m.get("main_category", "?")
        comp = cls_m.get("composition_type", "?")
        v = r.get("verdict")
        verdicts[v] = verdicts.get(v, 0) + 1
        qs = r.get("quality_score", 0.0)
        conf = r.get("confidence", 0.0)
        flags = r.get("active_risk_flags") or []
        txt_m = r.get("step_results", {}).get("text_cleanup", {})
        wm_m = r.get("step_results", {}).get("watermark_cleanup", {})
        inp_t = len(txt_m.get("metadata", {}).get("regions", [])) if txt_m.get("output_path") else 0
        inp_w = len(wm_m.get("metadata", {}).get("candidates_inpainted", [])) if wm_m.get("output_path") else 0
        cc = r.get("children_counts", {})
        act = r.get("review_actions_needed", 0)
        actions_total += act
        prev_v = r.get("prev_verdict_pass7", "N/A")
        if prev_v != "N/A" and prev_v != v:
            changed.append((aid, fname, prev_v, v))
        reason = "; ".join(r.get("warnings", [])) if r.get("warnings") else (", ".join(flags) if flags else "-")
        if v in ("GAME_READY", "SPLIT_COMPLETE"):
            reason = "-"
        print(
            f"ID={aid:3d} | {fname} | {cat}/{comp} | {v} (P7={prev_v}) | QS={qs:.1f} Conf={conf:.1f}% | "
            f"Flags={flags} | Inp(T={inp_t},W={inp_w}) | Child(R={cc.get('ready',0)},Rev={cc.get('review',0)},Rej={cc.get('rejected',0)}) | "
            f"Act={act} | {reason}"
        )
    print(f"--- VERDICTS ({label}) ---")
    for k, val in sorted(verdicts.items()):
        print(f"  {k}: {val} ({val/len(data)*100:.1f}%)")
    rev_rate = sum(val for k, val in verdicts.items() if k not in ("GAME_READY", "SPLIT_COMPLETE")) / len(data) * 100.0
    print(f"  Review Rate: {rev_rate:.1f}%")
    print(f"  Review Actions Needed: {actions_total}")
    print(f"  Diff vs Pass 7 ({len(changed)}): {changed}")

if __name__ == "__main__":
    dump_summary("15 TARGETS", "reports/validation/pass8_results_15.json")
    dump_summary("40 DEV IMAGES", "reports/validation/pass8_results_40_dev.json")
