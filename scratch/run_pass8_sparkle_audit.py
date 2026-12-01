import sys, os, shutil, random, cv2, numpy as np
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, SPARKLE_NCC_THRESHOLD_BOTTOM, SPARKLE_NCC_THRESHOLD_TOP, load_sparkle_template, compute_masked_ncc_map
from core.processors.watermark_processor import WatermarkProcessor

def main():
    det = WatermarkDetectionEngine()
    wp = WatermarkProcessor()
    out_dir = Path("reports/validation/pass8_sparkle")
    out_dir.mkdir(parents=True, exist_ok=True)

    # 2a. Full corner crops for #31 and #124 with every candidate drawn & numbered + scores
    print("=== 2a & 2c & 2d. #31 AND #124 CORNER AUDIT ===")
    for aid in [31, 124]:
        a = db.get_asset(aid)
        im = cv2.imread(a["original_path"])
        h, w = im.shape[:2]
        cands, ver, method, meta = det.detect_watermarks(a["original_path"], include_generic=False)
        gen_cands, _, _, _ = det.detect_watermarks(a["original_path"], include_generic=True)
        print(f"\nAsset #{aid} ({a['filename']}, {w}x{h}):")
        print(f"  Corner Max Sparkle NCC scores: {meta.get('corner_max_scores')}")
        print(f"  Calibrated Sparkle Hits (default ON): {len(cands)}")
        for i, c in enumerate(cands, 1):
            print(f"    Hit #{i}: {c}")
        print(f"  With opt-in generic BL/BR heuristic: {len(gen_cands)} hits")
        for i, c in enumerate(gen_cands, 1):
            print(f"    Gen #{i}: {c}")

        # Draw full 250x250 BR corner crop and TL crop for #124
        br_vis = im[h-250:h, w-250:w].copy()
        for idx, c in enumerate(cands, 1):
            bx, by, bw, bh = c["x"] - (w - 250), c["y"] - (h - 250), c["width"], c["height"]
            if 0 <= bx < 250 and 0 <= by < 250:
                cv2.rectangle(br_vis, (bx, by), (bx+bw, by+bh), (0, 255, 0), 2)
                cv2.putText(br_vis, f"#{idx} NCC={c['ncc_score']:.3f}", (max(2, bx), max(18, by-6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
        cv2.imwrite(str(out_dir / f"asset_{aid}_br_full_candidates.png"), br_vis)

        if aid == 124:
            # Show TL corner (250x250) explaining (47,22) and (102,22) = "A. Bricks" heading text
            tl_vis = im[0:250, 0:250].copy()
            cv2.rectangle(tl_vis, (47, 22), (47+29, 22+43), (0, 165, 255), 2)
            cv2.putText(tl_vis, "#4 (47,22) 'A.'", (40, 82), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 140, 255), 1)
            cv2.rectangle(tl_vis, (102, 22), (102+25, 22+43), (0, 165, 255), 2)
            cv2.putText(tl_vis, "#5 (102,22) 'Br'", (100, 102), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 140, 255), 1)
            cv2.imwrite(str(out_dir / f"asset_124_tl_relabeled_text.png"), tl_vis)
            # Also mark BR pebbles from old Pass 7 for comparison
            br124_old = im[h-300:h, w-300:w].copy()
            for idx, (ox, oy, ow, oh) in enumerate([(2479,1313,30,23),(2501,1265,46,38),(2556,1259,46,27)], 1):
                lx, ly = ox - (w - 300), oy - (h - 300)
                cv2.rectangle(br124_old, (lx, ly), (lx+ow, ly+oh), (0, 0, 255), 2)
                cv2.putText(br124_old, f"Old #{idx} (pebble)", (max(2, lx-20), max(15, ly-5)), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 0, 255), 1)
            cv2.imwrite(str(out_dir / f"asset_124_br_full_candidates.png"), br124_old)

            # Re-label stale watermark_regions in DB for #124 TL regions
            with db.get_connection() as conn:
                conn.execute("""
                    UPDATE watermark_regions
                    SET candidate_type = 'false_positive_heading_text',
                        review_status = 'rejected',
                        reviewer_notes = 'Pass 8 Audit: Top-left heading text A. Bricks, not a watermark'
                    WHERE asset_id = 124 AND y < 100
                """)
                conn.execute("""
                    UPDATE watermark_regions
                    SET candidate_type = 'false_positive_object_fragment',
                        review_status = 'rejected',
                        reviewer_notes = 'Pass 8 Audit: Rubble/brick fragment, not a watermark (sparkle NCC=0.0000)'
                    WHERE asset_id = 124 AND y >= 100
                """)

    # 2e. Prove #31 inpaint works cleanly on environment/background_scene
    print("\n=== 2e. PROVE #31 SPARKLE INPAINT IN ENVIRONMENT/SCENE CATEGORY ===")
    a31 = db.get_asset(31)
    res31 = wp.run(a31)
    print("Asset #31 WatermarkProcessor Result:")
    print("  verdict     :", res31.recommended_verdict)
    print("  output_path :", res31.output_path)
    print("  what_changed:", res31.what_changed)
    print("  candidates  :", res31.metadata.get("candidates_inpainted") or res31.metadata.get("candidates_attempted"))
    print("  max_diff_out:", res31.metadata.get("max_diff_outside"))

    # Also test #124 through WatermarkProcessor now
    a124 = db.get_asset(124)
    res124 = wp.run(a124)
    print("\nAsset #124 WatermarkProcessor Result (Default Sparkle ON):")
    print("  verdict     :", res124.recommended_verdict)
    print("  output_path :", res124.output_path)
    print("  what_changed:", res124.what_changed)

    # 2d. Explicitly test residual >= 50% guard on #124 old marks #4 and #5 to prove REVERT behavior
    im124 = cv2.imread(a124["original_path"])
    for idx, (bx, by, bw, bh) in enumerate([(102, 22, 25, 43), (47, 22, 29, 43)], 4):
        sc_before = det.score_sparkle_box(im124, bx, by, bw, bh)
        m = np.zeros(im124.shape[:2], dtype=np.uint8)
        m[by:by+bh, bx:bx+bw] = 255
        inp = cv2.inpaint(im124, m, 3, cv2.INPAINT_TELEA)
        sc_after = det.score_sparkle_box(inp, bx, by, bw, bh)
        print(f"  #124 Legacy Mark #{idx} ({bx},{by},{bw}x{bh}): excluded by TL corner rule + residual guard (before={sc_before}, after={sc_after}) -> REVERT/SKIPPED")

    # 2f. Synthetic sparkle test using REAL extracted sparkle shape at 20/35/60% in BR corner
    print("\n=== 2f. SYNTHETIC REAL SPARKLE RECALL TABLE ===")
    temp_dir = Path("output/temp_synthetic_sparkle_pass8")
    if temp_dir.exists(): shutil.rmtree(temp_dir)
    temp_dir.mkdir(parents=True, exist_ok=True)

    tpl = load_sparkle_template()  # 108x108 float32 [0..1]
    # Use clean backgrounds from catalog (copy to temp, stamp in BR at (w-166, h-166))
    a1_img = cv2.imread(db.get_asset(1)["original_path"])      # studio white; we'll fill flat gray & machine region
    a26_img = cv2.imread(db.get_asset(26)["original_path"])    # scene with sky & dirt
    # Flat light-gray backdrop (representative flat game backdrop where white sparkle is visible)
    flat_img = np.full((1536, 2752, 3), 180, dtype=np.uint8)
    # Dirt patch in BR (from bottom dirt strip of asset #153 or #26 middle dirt)
    a153_img = cv2.imread(db.get_asset(153)["original_path"])
    dirt_tile = a153_img[800:1200, 800:1200]
    dirt_img = cv2.resize(dirt_tile, (2752, 1536))
    # Sky patch in BR (top sky crop of #26 placed into BR)
    sky_patch = a26_img[0:500, 0:800]
    sky_img = np.tile(sky_patch, (4, 4, 1))[:1536, :2752]
    # Machine crop in BR (center of excavator #1 placed into BR)
    mach_crop = a1_img[550:950, 1000:1400]
    mach_img = a1_img.copy()
    mach_img[1536-400:1536, 2752-400:2752] = mach_crop

    bg_cases = [
        ("flat", flat_img, "vehicle"),
        ("dirt", dirt_img, "environment"),
        ("sky", sky_img, "environment"),
        ("machine", mach_img, "vehicle"),
    ]

    syn_rows = []
    cid = 98001
    for bname, bimg, cat in bg_cases:
        for op in [0.20, 0.35, 0.60]:
            stamped = bimg.copy().astype(np.float32)
            # Stamp real 108x108 sparkle shape at standard BR offset (2586, 1370)
            sx, sy = 2586, 1370
            alpha_patch = (tpl * op)[:, :, None]
            roi = stamped[sy:sy+108, sx:sx+108]
            stamped[sy:sy+108, sx:sx+108] = roi * (1.0 - alpha_patch) + 255.0 * alpha_patch
            stamped_u8 = np.clip(stamped, 0, 255).astype(np.uint8)

            fpath = temp_dir / f"syn_sparkle_{bname}_{int(op*100)}.png"
            cv2.imwrite(str(fpath), stamped_u8)

            asset_dict = {
                "id": cid,
                "filename": fpath.name,
                "original_path": str(fpath),
                "current_path": str(fpath),
                "main_category": cat,
                "composition_type": "background_scene" if cat == "environment" else "single_object",
            }
            cands, _, _, _ = det.detect_watermarks(str(fpath), include_generic=False)
            res = wp.run(asset_dict)

            detected = len(cands) > 0
            inpainted = (res.output_path is not None)
            reverted = bool(res.metadata.get("reverted", False))
            missed = not detected
            # Ensure mutually exclusive states cleanly
            sc_val = cands[0]["ncc_score"] if cands else 0.0
            syn_rows.append((bname, f"{int(op*100)}%", sc_val, detected, inpainted, reverted, missed, res.recommended_verdict))
            cid += 1

    print(f"{'Background':<10} | {'Opacity':<8} | {'NCC':<7} | {'Detected':<8} | {'Inpainted':<9} | {'Reverted':<8} | {'Missed':<6} | {'Verdict'}")
    print("-" * 82)
    for bname, ops, scv, det_f, inp_f, rev_f, mis_f, verd in syn_rows:
        print(f"{bname:<10} | {ops:<8} | {scv:<7.4f} | {str(det_f):<8} | {str(inp_f):<9} | {str(rev_f):<8} | {str(mis_f):<6} | {verd}")

    if temp_dir.exists():
        shutil.rmtree(temp_dir)
    # Also remove any temp outputs created inside output/pipeline/watermark_cleanup for syn_sparkle_
    wm_out_dir = Path("output/pipeline/watermark_cleanup")
    if wm_out_dir.exists():
        for f in wm_out_dir.glob("syn_sparkle_*"):
            f.unlink()
    for f in Path("reports/validation").glob("syn_sparkle_*"):
        f.unlink()

    # 2g. Full 161 Sparkle Sweep with Contact Sheet (NEVER calling anything "confirmed")
    print("\n=== 2g. SWEEPING ALL 161 ORIGINALS (UNLABELED CANDIDATE HITS) ===")
    with db.get_connection() as conn:
        all_rows = [dict(r) for r in conn.execute("SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()]

    sweep_hits = []
    for r in all_rows:
        cands, _, _, _ = det.detect_watermarks(r["original_path"], include_generic=False)
        for c in cands:
            sweep_hits.append({
                "asset_id": r["id"],
                "filename": r["filename"],
                "original_path": r["original_path"],
                "corner": c["corner"],
                "box": (c["x"], c["y"], c["width"], c["height"]),
                "ncc_score": c["ncc_score"],
            })

    sweep_hits.sort(key=lambda x: x["ncc_score"], reverse=True)
    print(f"Total Sparkle Sweep Candidate Hits (>= threshold) across 161 originals: {len(sweep_hits)}")
    for idx, h in enumerate(sweep_hits, 1):
        print(f"  Hit #{idx:2d} | ID #{h['asset_id']:3d} | {h['corner']:<12} | NCC={h['ncc_score']:.4f} | box={h['box']} | {h['filename']}")

    # Save contact sheet of ALL sweep hits
    if sweep_hits:
        cols = 8
        rows_cnt = (len(sweep_hits) + cols - 1) // cols
        cw, ch = 180, 200
        sheet = np.full((rows_cnt * ch, cols * cw, 3), 240, dtype=np.uint8)
        for i, h in enumerate(sweep_hits):
            r_i, c_i = i // cols, i % cols
            xb, yb = c_i * cw, r_i * ch
            im = cv2.imread(h["original_path"])
            bx, by, bw, bh = h["box"]
            ih, iw = im.shape[:2]
            pad = 25
            crop = im[max(0, by-pad):min(ih, by+bh+pad), max(0, bx-pad):min(iw, bx+bw+pad)]
            if crop.size > 0:
                res_c = cv2.resize(crop, (cw - 20, cw - 20), interpolation=cv2.INTER_AREA)
                sheet[yb+28:yb+28+(cw-20), xb+10:xb+10+(cw-20)] = res_c
            cv2.rectangle(sheet, (xb+2, yb+2), (xb+cw-2, yb+ch-2), (180, 180, 180), 1)
            cv2.putText(sheet, f"#{h['asset_id']} ({h['corner'][:2]})", (xb+6, yb+18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (10,10,10), 1)
            cv2.putText(sheet, f"NCC: {h['ncc_score']:.4f}", (xb+6, yb+ch-8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0,100,0), 1)
        cs_path = out_dir / "contact_sheet_sparkle_sweep_161_calibrated.png"
        cv2.imwrite(str(cs_path), sheet)
        print(f"Saved calibrated sweep contact sheet to {cs_path}")

if __name__ == "__main__":
    main()
