import sys, os, json, hashlib
from pathlib import Path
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

def summarize_run(name, ids, prev_json_path):
    engine = PipelineEngine(profile=PipelineProfile.get_preset("Balanced"))

    # Reset current_path to original_path and clear checkpoints/children ONLY for this run's IDs
    with db.get_connection() as conn:
        id_list = ",".join(map(str, ids))
        conn.execute(f"UPDATE assets SET current_path = original_path WHERE id IN ({id_list})")
        conn.execute(f"DELETE FROM pipeline_checkpoints WHERE asset_id IN ({id_list})")
        conn.execute(f"DELETE FROM assets WHERE parent_asset_id IN ({id_list})")
        conn.execute(f"DELETE FROM extracted_assets WHERE source_asset_id IN ({id_list})")

    prev_by_id = {}
    if Path(prev_json_path).exists():
        prev_data = json.load(open(prev_json_path, encoding="utf-8"))
        prev_by_id = {r["asset_id"]: r for r in prev_data}

    results = []
    verdicts = {}
    total_review_actions = 0

    print(f"\n==================================================================")
    print(f"RUNNING PASS 8 EVALUATION: {name} ({len(ids)} IMAGES)")
    print(f"==================================================================")

    for aid in ids:
        asset = db.get_asset(aid)
        res = engine.run_asset(asset, force=True)
        cls_m = res.get("step_results", {}).get("classification", {}).get("metadata", {})
        txt_m = res.get("step_results", {}).get("text_cleanup", {})
        wm_m = res.get("step_results", {}).get("watermark_cleanup", {})
        sp_m = res.get("step_results", {}).get("splitter", {}).get("metadata", {})

        v = res.get("verdict")
        verdicts[v] = verdicts.get(v, 0) + 1

        # Count children verdicts from DB
        with db.get_connection() as conn:
            crows = conn.execute("SELECT filter_verdict FROM assets WHERE parent_asset_id = ?", (aid,)).fetchall()
        c_ready = sum(1 for r in crows if r["filter_verdict"] == "GAME_READY")
        c_rev = sum(1 for r in crows if r["filter_verdict"] == "NEEDS_REVIEW")
        c_rej = sum(1 for r in crows if r["filter_verdict"] in ("REJECTED", "NEEDS_REGENERATE"))

        # Review actions needed rule (Req 5):
        # - SPLIT_COMPLETE parent counts only its non-ready children
        # - Any other non-GAME_READY parent counts 1 (+ any non-ready children)
        if v == "SPLIT_COMPLETE":
            actions = c_rev + c_rej
        elif v == "GAME_READY":
            actions = 0
        else:
            actions = 1 + c_rev + c_rej
        total_review_actions += actions

        inp_text = len(txt_m.get("metadata", {}).get("regions", [])) if txt_m.get("output_path") else 0
        inp_wm = len(wm_m.get("metadata", {}).get("candidates_inpainted", [])) if wm_m.get("output_path") else 0
        reason = "; ".join(res.get("warnings", []))[:70] if res.get("warnings") else (res.get("active_risk_flags") or ["None"])[0]
        if v in ("GAME_READY", "SPLIT_COMPLETE"):
            reason = "-"

        prev_v = prev_by_id.get(aid, {}).get("verdict", "N/A")
        changed_tag = f" [WAS {prev_v}]" if (prev_v != "N/A" and prev_v != v) else ""

        print(
            f"ID {aid:3d} | {asset['filename'][:30]:30s} | {cls_m.get('main_category','?')}/{cls_m.get('composition_type','?')[:10]:10s} | "
            f"{v:14s}{changed_tag} | QS={res.get('quality_score',0):4.1f} | Conf={res.get('confidence',0):4.1f}% | "
            f"Inp(T={inp_text},W={inp_wm}) | Child(R={c_ready},Rev={c_rev},Rej={c_rej}) | Act={actions} | {reason}"
        )

        res["children_counts"] = {"ready": c_ready, "review": c_rev, "rejected": c_rej}
        res["review_actions_needed"] = actions
        res["prev_verdict_pass7"] = prev_v
        results.append(res)

    print(f"\n--- {name} SUMMARY ---")
    for vk, vc in sorted(verdicts.items()):
        print(f"  {vk:16s}: {vc:2d} ({vc/len(results)*100:5.1f}%)")
    rev_rate = sum(vc for vk, vc in verdicts.items() if vk not in ("GAME_READY", "SPLIT_COMPLETE")) / len(results) * 100.0
    print(f"  Review Rate     : {rev_rate:.1f}%")
    print(f"  Total Review Actions Needed (SPLIT_COMPLETE counts only non-ready children): {total_review_actions}")

    diffs = [(r["asset_id"], r["prev_verdict_pass7"], r["verdict"]) for r in results if r["prev_verdict_pass7"] != "N/A" and r["prev_verdict_pass7"] != r["verdict"]]
    print(f"  Diff vs Pass 7 ({len(diffs)} changed): {diffs}")
    return results

def main():
    r15 = summarize_run("15 TARGET IMAGES", TARGET_15, "reports/validation/pipeline_run_results_pass5.json")
    Path("reports/validation/pass8_results_15.json").write_text(json.dumps(r15, indent=2), encoding="utf-8")

    r40 = summarize_run("40 DEV IMAGES (Pass 5 Holdout)", DEV_40, "reports/validation/pipeline_run_holdout_pass5.json")
    Path("reports/validation/pass8_results_40_dev.json").write_text(json.dumps(r40, indent=2), encoding="utf-8")

    # Verify all 161 originals SHA-256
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
