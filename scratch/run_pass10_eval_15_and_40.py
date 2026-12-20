import hashlib
import json
import os
import sys
import time
from pathlib import Path
import numpy as np

sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.pipeline_engine import PipelineEngine, PipelineProfile

TARGET_15 = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]
DEV_40 = [11, 12, 13, 15, 18, 20, 21, 23, 24, 31, 32, 33, 37, 46, 47, 64, 68, 69, 76, 86, 87, 88, 89, 95, 97, 108, 116, 120, 122, 123, 124, 126, 133, 135, 136, 137, 141, 144, 145, 152]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while c := f.read(65536):
            h.update(c)
    return h.hexdigest()


def run_eval(name: str, ids, prev_json_path: str):
    engine = PipelineEngine(profile=PipelineProfile.get_preset("Balanced"))

    with db.get_connection() as conn:
        id_list = ",".join(map(str, ids))
        conn.execute(f"UPDATE assets SET current_path = original_path WHERE id IN ({id_list})")
        conn.execute(f"DELETE FROM pipeline_checkpoints WHERE asset_id IN ({id_list})")
        conn.execute(f"DELETE FROM assets WHERE parent_asset_id IN ({id_list})")
        conn.execute(f"DELETE FROM extracted_assets WHERE source_asset_id IN ({id_list})")

    prev_by_id = {}
    if Path(prev_json_path).exists():
        for r in json.loads(Path(prev_json_path).read_text(encoding="utf-8")):
            prev_by_id[r["asset_id"]] = r

    results = []
    verdicts = {}
    total_actions = 0
    method_totals = {"reverse_alpha": 0, "telea_fallback": 0, "telea_generic": 0, "reverted": 0}

    print(f"\n==================================================================")
    print(f"RUNNING PASS 10 EVALUATION: {name} ({len(ids)} IMAGES)")
    print(f"==================================================================")

    for aid in ids:
        asset = db.get_asset(aid)
        res = engine.run_asset(asset, force=True)
        txt_m = res.get("step_results", {}).get("text_cleanup", {})
        wm_m = res.get("step_results", {}).get("watermark_cleanup", {})
        wm_meta = wm_m.get("metadata", {})
        for mk, mv in wm_meta.get("removal_methods_counts", {}).items():
            method_totals[mk] = method_totals.get(mk, 0) + int(mv)

        v = res.get("verdict")
        verdicts[v] = verdicts.get(v, 0) + 1

        with db.get_connection() as conn:
            crows = conn.execute("SELECT filter_verdict FROM assets WHERE parent_asset_id = ?", (aid,)).fetchall()
        c_ready = sum(1 for r in crows if r["filter_verdict"] == "GAME_READY")
        c_rev = sum(1 for r in crows if r["filter_verdict"] == "NEEDS_REVIEW")
        c_rej = sum(1 for r in crows if r["filter_verdict"] in ("REJECTED", "NEEDS_REGENERATE"))

        if v == "SPLIT_COMPLETE":
            actions = c_rev + c_rej
        elif v == "GAME_READY":
            actions = 0
        else:
            actions = 1 + c_rev + c_rej
        total_actions += actions

        inp_t = len(txt_m.get("metadata", {}).get("regions", [])) if txt_m.get("output_path") else 0
        inp_w = len(wm_meta.get("candidates_inpainted", [])) if wm_m.get("output_path") else 0
        prev_v = prev_by_id.get(aid, {}).get("verdict", "N/A")
        changed_tag = f" [WAS P9={prev_v}]" if (prev_v != "N/A" and prev_v != v) else ""
        t_sec = res.get("timings", {}).get("total_sec", 0.0)
        reason = "; ".join(res.get("warnings", []))[:65] if res.get("warnings") else (res.get("active_risk_flags") or ["-"])[0]
        if v in ("GAME_READY", "SPLIT_COMPLETE"):
            reason = "-"

        wm_cands = wm_meta.get("candidates_inpainted") or wm_meta.get("candidates_attempted") or []
        wm_info = ""
        if wm_cands:
            c0 = wm_cands[0]
            wm_info = f" | WM={c0.get('score_before',0):.3f}->{c0.get('score_after',0):.3f}({c0.get('removal_method','?')},out={wm_meta.get('max_diff_outside',0)})"

        print(
            f"ID {aid:3d} | {v:15s}{changed_tag} | t={t_sec:5.2f}s | Conf={res.get('confidence',0):4.1f}% | "
            f"Inp(T={inp_t},W={inp_w}) | Child(R={c_ready},Rev={c_rev},Rej={c_rej}) | Act={actions}{wm_info} | {reason}"
        )

        res["children_counts"] = {"ready": c_ready, "review": c_rev, "rejected": c_rej}
        res["review_actions_needed"] = actions
        res["prev_verdict_pass9"] = prev_v
        results.append(res)

    print(f"\n--- {name} SUMMARY ---")
    for vk, vc in sorted(verdicts.items()):
        print(f"  {vk:16s}: {vc:2d} ({vc/len(results)*100:5.1f}%)")
    rev_rate = sum(vc for vk, vc in verdicts.items() if vk not in ("GAME_READY", "SPLIT_COMPLETE")) / len(results) * 100.0
    print(f"  Review Rate     : {rev_rate:.1f}%")
    print(f"  Review Actions  : {total_actions}")
    print(f"  Watermark Removal Methods: {method_totals}")
    diffs = [(r["asset_id"], r["filename"], r["prev_verdict_pass9"], r["verdict"]) for r in results if r["prev_verdict_pass9"] != "N/A" and r["prev_verdict_pass9"] != r["verdict"]]
    print(f"  Diff vs Pass 9 ({len(diffs)} changed): {diffs}")
    return results


def summarize_timings(all_results):
    totals = np.array([r.get("timings", {}).get("total_sec", 0.0) for r in all_results], dtype=np.float64)
    grand_total = float(np.sum(totals))
    print("\n==================================================================")
    print(f"7. PASS 10 TIMING SUMMARY ({len(all_results)} IMAGES, WARM OCR CACHE)")
    print("==================================================================")
    print(f"Total time ({len(all_results)} images): {grand_total:.2f} s ({grand_total/60.0:.2f} min)")
    print(f"Per-image median : {np.median(totals):.2f} s")
    print(f"Per-image p90    : {np.percentile(totals, 90):.2f} s")
    print(f"Per-image max    : {np.max(totals):.2f} s")
    print(f"Mean per image   : {np.mean(totals):.2f} s")
    print(f"Extrapolated to 161 images: {(np.mean(totals)*161.0):.1f} s ({(np.mean(totals)*161.0)/60.0:.2f} min)")


def main():
    r15 = run_eval("15 TARGET IMAGES", TARGET_15, "reports/validation/pass9_results_15.json")
    Path("reports/validation/pass10_results_15.json").write_text(json.dumps(r15, indent=2), encoding="utf-8")

    r40 = run_eval("40 DEV IMAGES", DEV_40, "reports/validation/pass9_results_40_dev.json")
    Path("reports/validation/pass10_results_40_dev.json").write_text(json.dumps(r40, indent=2), encoding="utf-8")

    summarize_timings(r15 + r40)

    print("\n=== ALL 161 ORIGINAL SHA-256 INTEGRITY CHECK ===")
    with db.get_connection() as conn:
        orig_rows = conn.execute("SELECT id, filename, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()
    bad = 0
    for r in orig_rows:
        p = Path(r["original_path"])
        if not p.exists() or sha256(p) != r["file_hash"]:
            bad += 1
            print(f"  [FAIL] ID {r['id']} {r['filename']}")
    print(f"Verified unchanged: {len(orig_rows) - bad}/{len(orig_rows)} (Corrupted/Modified: {bad})")


if __name__ == "__main__":
    main()
