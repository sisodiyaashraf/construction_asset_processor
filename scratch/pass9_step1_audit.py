import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, ".")
from core.database import db
from core.text_engine import check_ocr_plausibility
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template


def corner_stats(patch_bgr: np.ndarray):
    gray = cv2.cvtColor(patch_bgr[:, :, :3], cv2.COLOR_BGR2GRAY) if len(patch_bgr.shape) >= 3 else patch_bgr
    mean_v = float(np.mean(gray))
    std_v = float(np.std(gray))
    # Count non-background pixels: either non-white (<245) if corner border is bright,
    # or deviating from border median by > 8 gray levels
    corners_px = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]])
    bg_med = float(np.median(corners_px))
    non_bg_diff = int(np.count_nonzero(np.abs(gray.astype(np.float32) - bg_med) > 8.0))
    non_white = int(np.count_nonzero(gray < 245))
    return {
        "mean": round(mean_v, 2),
        "std": round(std_v, 2),
        "bg_median": round(bg_med, 1),
        "non_bg_diff_gt8": non_bg_diff,
        "non_white_lt245": non_white,
        "flat_white_flag": std_v < 2.0,
    }


def main():
    out_sp = Path("reports/validation/pass9_sparkle")
    out_sp.mkdir(parents=True, exist_ok=True)
    out_54 = Path("reports/validation/pass9_asset54")
    out_54.mkdir(parents=True, exist_ok=True)

    eng = WatermarkDetectionEngine()
    tpl = load_sparkle_template()
    star_mask = tpl > 0.35
    ring_mask = (~star_mask) & (cv2.dilate(star_mask.astype(np.uint8), np.ones((15, 15), np.uint8)).astype(bool))

    # 1a: Re-collect the exact 92 calibrated hits from Pass 8 across all 161 originals
    with db.get_connection() as conn:
        orig_rows = conn.execute(
            "SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id"
        ).fetchall()

    hits_92 = []
    for r in orig_rows:
        p = Path(r["original_path"])
        img = cv2.imread(str(p), cv2.IMREAD_COLOR)
        if img is None:
            continue
        cands, _ = eng.detect_gemini_sparkles(img)
        for c in cands:
            x, y, w, h = c["x"], c["y"], c["width"], c["height"]
            patch = img[y : y + h, x : x + w]
            st = corner_stats(patch)
            gray_f = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).astype(np.float32)
            # Measure star vs ring contrast and Sobel gradient inside star footprint
            th, tw = tpl.shape
            sm = cv2.resize(star_mask.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST).astype(bool)
            rm = cv2.resize(ring_mask.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST).astype(bool)
            star_std = float(np.std(gray_f[sm])) if np.any(sm) else 0.0
            star_mean = float(np.mean(gray_f[sm])) if np.any(sm) else 0.0
            ring_mean = float(np.mean(gray_f[rm])) if np.any(rm) else 0.0
            gx = cv2.Sobel(gray_f, cv2.CV_32F, 1, 0, ksize=3)
            gy = cv2.Sobel(gray_f, cv2.CV_32F, 0, 1, ksize=3)
            grad = np.hypot(gx, gy)
            edge_energy = float(np.mean(grad[sm])) if np.any(sm) else 0.0
            hits_92.append({
                "id": r["id"],
                "filename": r["filename"],
                "corner": c["corner"],
                "score": float(c["ncc_score"]),
                "box": (x, y, w, h),
                "patch": patch,
                "stats": st,
                "star_std": round(star_std, 2),
                "star_ring_delta": round(star_mean - ring_mean, 2),
                "edge_energy": round(edge_energy, 2),
            })

    hits_92.sort(key=lambda d: d["score"], reverse=True)
    flat_cnt = sum(1 for h in hits_92 if h["stats"]["flat_white_flag"])
    print(f"=== 1a. PASS 8 92-HIT SWEEP AUDIT (Total={len(hits_92)}, flat/std<2.0={flat_cnt}) ===")
    for idx, h in enumerate(hits_92, start=1):
        st = h["stats"]
        fw = "FLAT/WHITE" if st["flat_white_flag"] else "STRUCTURED"
        print(
            f"  #{idx:2d} | ID {h['id']:3d} | {h['corner']:12s} | NCC={h['score']:.4f} | "
            f"std={st['std']:5.2f} mean={st['mean']:6.2f} non_bg={st['non_bg_diff_gt8']:5d} "
            f"star_std={h['star_std']:5.2f} dL={h['star_ring_delta']:+6.2f} edge={h['edge_energy']:5.2f} | {fw}"
        )

    # Build 4x enlarged contact sheet of all 92 hits
    cols = 6
    tile_w = 108 * 4  # 432
    tile_h = 108 * 4 + 62
    rows = (len(hits_92) + cols - 1) // cols
    sheet = np.full((rows * tile_h, cols * tile_w, 3), 24, dtype=np.uint8)
    for i, h in enumerate(hits_92):
        rr, cc = divmod(i, cols)
        y0, x0 = rr * tile_h, cc * tile_w
        up = cv2.resize(h["patch"], (tile_w, 108 * 4), interpolation=cv2.INTER_NEAREST)
        sheet[y0 : y0 + 108 * 4, x0 : x0 + tile_w] = up
        c_abbr = {"Top-Left": "TL", "Top-Right": "TR", "Bottom-Left": "BL", "Bottom-Right": "BR"}.get(h["corner"], h["corner"])
        flag_str = "FLAT(std<2)" if h["stats"]["flat_white_flag"] else f"std={h['stats']['std']:.1f}"
        lbl1 = f"#{i+1} ID:{h['id']} [{c_abbr}] NCC={h['score']:.4f}"
        lbl2 = f"{flag_str} dL={h['star_ring_delta']:+.1f} e={h['edge_energy']:.1f}"
        color = (80, 130, 255) if h["stats"]["flat_white_flag"] else (80, 240, 120)
        cv2.putText(sheet, lbl1, (x0 + 6, y0 + 108 * 4 + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.putText(sheet, lbl2, (x0 + 6, y0 + 108 * 4 + 52), cv2.FONT_HERSHEY_SIMPLEX, 0.62, color, 2)
        cv2.rectangle(sheet, (x0, y0), (x0 + tile_w - 1, y0 + tile_h - 1), (70, 70, 70), 2)
    cs_path = out_sp / "contact_sheet_92_hits_4x.png"
    cv2.imwrite(str(cs_path), sheet)
    print(f"Saved 4x contact sheet: {cs_path}")

    # 1b: Specific inspection for #29, #52, #53, #159, #135, #153
    print("\n=== 1b. SPECIFIC CORNER PIXEL STATS & 4X CROPS (#29, #52, #53, #159, #135, #153) ===")
    for aid in (29, 52, 53, 159, 135, 153):
        a = db.get_asset(aid)
        img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
        ih, iw = img.shape[:2]
        # Default bottom-right 108x108 matching hit box if hit, else pure BR (w-166:w-58, h-166:h-58) or last 160x160
        cands, scores = eng.detect_gemini_sparkles(img)
        if cands:
            c = cands[0]
            x, y, w, h = c["x"], c["y"], c["width"], c["height"]
            ncc_v = c["ncc_score"]
        else:
            x, y, w, h = max(0, iw - 166), max(0, ih - 166), 108, 108
            ncc_v = eng.score_sparkle_box(img, x, y, w, h)
        patch = img[y : y + h, x : x + w]
        st = corner_stats(patch)
        gray_f = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).astype(np.float32)
        sm = cv2.resize(star_mask.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST).astype(bool)
        rm = cv2.resize(ring_mask.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST).astype(bool)
        star_std = float(np.std(gray_f[sm]))
        dL = float(np.mean(gray_f[sm]) - np.mean(gray_f[rm]))
        gx = cv2.Sobel(gray_f, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray_f, cv2.CV_32F, 0, 1, ksize=3)
        edge_e = float(np.mean(np.hypot(gx, gy)[sm]))
        # Also save 4x corner crop of last 220x220 bottom-right region so blank corners vs watermarked are crystal clear
        br_roi = img[max(0, ih - 220) : ih, max(0, iw - 220) : iw].copy()
        br_4x = cv2.resize(patch, (w * 4, h * 4), interpolation=cv2.INTER_NEAREST)
        crop_p = out_sp / f"corner_4x_id{aid}.png"
        cv2.imwrite(str(crop_p), br_4x)
        print(
            f"  ID {aid:3d} ({a['filename']}) box=({x},{y},{w},{h}) NCC={ncc_v:.4f} | "
            f"mean={st['mean']} std={st['std']} non_bg(>8 from bg)={st['non_bg_diff_gt8']} non_white(<245)={st['non_white_lt245']} | "
            f"star_std={star_std:.2f} dL={dL:+.2f} edge={edge_e:.2f} | crop={crop_p}"
        )

    # 1e: Before/after crops for #18, #21, #69, #88, #89 (plus #51, #65)
    print("\n=== 1e. REVERTED SPARKLES (#18, #21, #69, #88, #89) + (#51, #65) ===")
    r15 = json.loads(Path("reports/validation/pass8_results_15.json").read_text(encoding="utf-8"))
    r40 = json.loads(Path("reports/validation/pass8_results_40_dev.json").read_text(encoding="utf-8"))
    by_id = {r["asset_id"]: r for r in r15 + r40}
    from core.processors.watermark_processor import WatermarkProcessor
    wp = WatermarkProcessor()
    for aid in (18, 21, 69, 88, 89, 51, 65):
        a = db.get_asset(aid)
        orig = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
        cands, scores = eng.detect_gemini_sparkles(orig)
        res = by_id[aid]
        wm_step = res["step_results"].get("watermark_cleanup", {})
        print(f"  ID {aid:3d}: verdict={res['verdict']} | corner_scores={scores} | wm_what={wm_step.get('what_changed')}")
        for ci, c in enumerate(cands, start=1):
            bx, by, bw, bh = c["x"], c["y"], c["width"], c["height"]
            before_patch = orig[by : by + bh, bx : bx + bw]
            mask = eng.get_sparkle_inpaint_mask(orig.shape[:2], bx, by, bw, bh, dilate_px=3)
            inpainted = cv2.inpaint(orig, mask, inpaintRadius=5, flags=cv2.INPAINT_TELEA)
            after_patch = inpainted[by : by + bh, bx : bx + bw]
            s_after = eng.score_sparkle_box(inpainted, bx, by, bw, bh)
            red = (c["ncc_score"] - max(0.0, s_after)) / max(1e-5, c["ncc_score"]) * 100.0
            pair = np.hstack([
                cv2.resize(before_patch, (bw * 3, bh * 3), interpolation=cv2.INTER_NEAREST),
                cv2.resize(after_patch, (bw * 3, bh * 3), interpolation=cv2.INTER_NEAREST),
            ])
            cv2.putText(pair, f"ID {aid} BEFORE {c['ncc_score']:.3f}", (8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            cv2.putText(pair, f"TELEA AFTER {s_after:.3f} (-{red:.1f}%)", (bw * 3 + 8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 200, 255), 2)
            p_out = out_sp / f"reverted_id{aid}_cand{ci}_before_after.png"
            cv2.imwrite(str(p_out), pair)
            print(f"    cand #{ci}: box=({bx},{by},{bw},{bh}) corner={c['corner']} NCC {c['ncc_score']:.4f}->{s_after:.4f} (-{red:.1f}%) | st={corner_stats(before_patch)} | saved={p_out}")

    # 2: #54 audit + ALL text inpaints across Pass 8 (15 + 40)
    print("\n=== 2. #54 TEXT INPAINT AUDIT + ALL 55 IMAGES TEXT INPAINT PLAUSIBILITY ===")
    r54 = by_id[54]
    a54 = db.get_asset(54)
    orig54 = cv2.imread(a54["original_path"], cv2.IMREAD_UNCHANGED)
    tc54 = r54["step_results"].get("text_cleanup", {})
    clean54_path = tc54.get("output_path")
    clean54 = cv2.imread(clean54_path, cv2.IMREAD_UNCHANGED) if clean54_path else None
    print(f"Asset #54 output_path={clean54_path} | what={tc54.get('what_changed')}")
    regs54 = tc54.get("metadata", {}).get("regions", [])
    print(f"Asset #54 recorded regions count={len(regs54)}")
    for idx, reg in enumerate(regs54, start=1):
        bx, by, bw, bh = reg["box_x"], reg["box_y"], reg["box_w"], reg["box_h"]
        txt = reg.get("raw_ocr_text") or reg.get("recognized_text", "")
        conf = float(reg.get("confidence", 0.0))
        ok_p, reason_p = check_ocr_plausibility(txt, conf, bw, bh, near_machine_edge=bool(reg.get("_on_edge", False)))
        pad = 16
        y1, x1 = max(0, by - pad), max(0, bx - pad)
        y2, x2 = min(orig54.shape[0], by + bh + pad), min(orig54.shape[1], bx + bw + pad)
        b_crop = orig54[y1:y2, x1:x2]
        a_crop = clean54[y1:y2, x1:x2] if clean54 is not None else b_crop
        pair = np.vstack([b_crop[:, :, :3], a_crop[:, :, :3]])
        cp = out_54 / f"asset54_inpaint_{idx}.png"
        cv2.imwrite(str(cp), pair)
        # Compute outside-mask diff on full image excluding this box? Better: build exact union mask vs exclude inside box
        roi_var_before = float(np.var(cv2.cvtColor(orig54[by:by+bh, bx:bx+bw, :3], cv2.COLOR_BGR2GRAY)))
        roi_var_after = float(np.var(cv2.cvtColor(clean54[by:by+bh, bx:bx+bw, :3], cv2.COLOR_BGR2GRAY))) if clean54 is not None else roi_var_before
        print(f"  Region #{idx}: box=({bx},{by},{bw}x{bh}) text={txt!r} conf={conf:.4f} plausible={ok_p}({reason_p}) var={roi_var_before:.1f}->{roi_var_after:.1f} crop={cp}")
    if clean54 is not None:
        mask_union = np.zeros(orig54.shape[:2], dtype=bool)
        for reg in regs54:
            bx, by, bw, bh = reg["box_x"], reg["box_y"], reg["box_w"], reg["box_h"]
            mask_union[max(0, by-8):min(orig54.shape[0], by+bh+8), max(0, bx-8):min(orig54.shape[1], bx+bw+8)] = True
        outside_diff = int(np.count_nonzero(np.any(orig54[:, :, :3] != clean54[:, :, :3], axis=2) & (~mask_union)))
        print(f"Asset #54 outside-mask changed pixels (8px pad margin): {outside_diff}")

    print("\nChecking ALL text inpaints across 15 targets + 40 dev images:")
    bad_inpaints = []
    total_inpaints = 0
    for aid in sorted(by_id.keys()):
        r = by_id[aid]
        tc = r["step_results"].get("text_cleanup", {})
        if not tc.get("output_path"):
            continue
        for reg in tc.get("metadata", {}).get("regions", []):
            total_inpaints += 1
            txt = reg.get("raw_ocr_text") or reg.get("recognized_text", "")
            conf = float(reg.get("confidence", 0.0))
            ok_p, reason_p = check_ocr_plausibility(txt, conf, int(reg["box_w"]), int(reg["box_h"]), near_machine_edge=bool(reg.get("_on_edge", False)))
            if not ok_p:
                bad_inpaints.append((aid, reg, reason_p))
            print(f"  ID {aid:3d}: text={txt!r:45s} conf={conf:.3f} box=({reg['box_x']},{reg['box_y']},{reg['box_w']}x{reg['box_h']}) plausible={ok_p} ({reason_p})")
    print(f"Total text inpaints audited={total_inpaints} | Failed plausibility={len(bad_inpaints)}")

    # 3b: #32, #33, #65 detailed class + verdict signals
    print("\n=== 3b. SIGNALS & DECISION RULES FOR #32, #33, #65 ===")
    for aid in (32, 33, 65):
        r = by_id[aid]
        cls = r["step_results"].get("classification", {})
        wm = r["step_results"].get("watermark_cleanup", {})
        print(f"ID #{aid}: filename={r['filename']} | verdict={r['verdict']} | conf={r['confidence']}%")
        print(f"  classification.what = {cls.get('what_changed')}")
        print(f"  classification.meta = {json.dumps(cls.get('metadata', {}), indent=None)}")
        print(f"  watermark.what      = {wm.get('what_changed')}")


if __name__ == "__main__":
    main()
