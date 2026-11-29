import sys, os, json
sys.path.insert(0, os.path.abspath("."))
from pathlib import Path
from core.database import db
from core.pipeline_engine import PipelineEngine, PipelineProfile

TARGET_IDS = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]

def main():
    profile = PipelineProfile.get_preset("Balanced")
    engine = PipelineEngine(profile=profile)
    
    results = []
    verdict_totals = {"GAME_READY": 0, "NEEDS_REVIEW": 0, "NEEDS_REGENERATE": 0, "REJECTED": 0}
    
    print(f"Starting 15-image Auto Pipeline validation pass...")
    print("=" * 80)
    
    with db.get_connection() as conn:
        conn.execute(f"UPDATE assets SET current_path = original_path WHERE id IN ({','.join(str(x) for x in TARGET_IDS)})")

    for aid in TARGET_IDS:
        asset = db.get_asset(aid)
        if not asset:
            print(f"Error: Asset #{aid} not found in database!")
            continue
            
        fname = asset.get("filename", "")
        asset["current_path"] = asset.get("original_path")
        print(f"Processing Asset #{aid} ({fname})...", flush=True)
        
        # Run with force=True for fresh clean pass
        res = engine.run_asset(asset, force=True)
        
        verdict = res.get("verdict", "NEEDS_REVIEW")
        conf = res.get("confidence", 0.0)
        breakdown = res.get("confidence_breakdown", {})
        step_res = res.get("step_results", {})
        warnings = res.get("warnings", [])
        
        # Count inpaint actions performed on this asset
        text_res = step_res.get("text_cleanup", {})
        wm_res = step_res.get("watermark_cleanup", {})
        
        text_regions = text_res.get("metadata", {}).get("regions", [])
        wm_candidates = wm_res.get("metadata", {}).get("candidates", [])
        text_inpaints = len(text_regions) if text_res.get("output_path") else 0
        wm_inpaints = len(wm_candidates) if wm_res.get("output_path") else 0
        total_inpaints = text_inpaints + wm_inpaints
        
        verdict_totals[verdict] = verdict_totals.get(verdict, 0) + 1
        
        # Prepare structured summary record
        item = {
            "id": aid,
            "filename": fname,
            "category": step_res.get("classification", {}).get("metadata", {}).get("main_category") or asset.get("main_category"),
            "composition": step_res.get("classification", {}).get("metadata", {}).get("composition_type") or asset.get("composition_type"),
            "verdict": verdict,
            "confidence": conf,
            "confidence_breakdown": breakdown,
            "inpaint_count": total_inpaints,
            "warnings": warnings,
            "prompt_fix": res.get("prompt_fix", ""),
            "current_path": res.get("current_path", ""),
            "steps": {}
        }
        
        for sname, sdata in step_res.items():
            item["steps"][sname] = {
                "ran": sdata.get("success", True),
                "changed": bool(sdata.get("output_path")),
                "what_changed": sdata.get("what_changed", ""),
                "confidence": sdata.get("confidence", 0.0),
                "verdict": sdata.get("recommended_verdict", "")
            }
            
        results.append(item)
        
        print(f"Asset #{aid} | {fname[:35]} | Verdict: {verdict:<16} | Conf: {conf:4.1f}% | Inpaints: {total_inpaints}", flush=True)
        if warnings:
            print(f"   Warnings: {'; '.join(warnings)}", flush=True)

    # Save to reports/validation/pipeline_run_results.json
    out_file = Path("reports") / "validation" / "pipeline_run_results.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with open(out_file, "w") as f:
        json.dump(results, f, indent=2)
        
    print("=" * 80)
    print("VALIDATION TOTALS BY VERDICT:")
    for v, count in verdict_totals.items():
        print(f"  {v:<18}: {count} / {len(TARGET_IDS)}")
    print(f"\nResults saved to: {out_file}")

if __name__ == "__main__":
    main()
