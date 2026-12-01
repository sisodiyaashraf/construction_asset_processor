import shutil
import sys
import tempfile
from pathlib import Path
import cv2
import numpy as np

sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template
from core.processors.watermark_processor import WatermarkProcessor


def run_161_calibrated_sweep():
    eng = WatermarkDetectionEngine()
    out_dir = Path("reports/validation/pass9_sparkle")
    tiles_dir = out_dir / "sweep_tiles"
    if tiles_dir.exists():
        shutil.rmtree(tiles_dir)
    tiles_dir.mkdir(parents=True, exist_ok=True)

    with db.get_connection() as conn:
        rows = conn.execute(
            "SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id"
        ).fetchall()

    hits = []
    for r in rows:
        img = cv2.imread(r["original_path"], cv2.IMREAD_COLOR)
        if img is None:
            continue
        cands, _ = eng.detect_gemini_sparkles(img)
        for c in cands:
            x, y, w, h = c["x"], c["y"], c["width"], c["height"]
            patch = img[y : y + h, x : x + w]
            up = cv2.resize(patch, (w * 4, h * 4), interpolation=cv2.INTER_NEAREST)
            crop_p = tiles_dir / f"id_{r['id']}_{c['corner'].replace('-', '_')}.png"
            cv2.imwrite(str(crop_p), up)
            hits.append({
                "asset_id": r["id"],
                "filename": r["filename"],
                "corner": c["corner"],
                "ncc_score": c["ncc_score"],
                "box_x": x,
                "box_y": y,
                "box_w": w,
                "box_h": h,
                "candidate_type": c["candidate_type"],
                "crop_path": str(crop_p),
                "patch": patch,
                "diag": c.get("structure_diag", {}),
                "review_status": c.get("review_status", "unverified"),
            })

    hits.sort(key=lambda d: d["ncc_score"], reverse=True)
    # Build 4x contact sheet of calibrated sweep
    cols = 6
    tw = 108 * 4
    th = 108 * 4 + 62
    n_rows = max(1, (len(hits) + cols - 1) // cols)
    sheet = np.full((n_rows * th, cols * tw, 3), 24, dtype=np.uint8)
    for i, h_rec in enumerate(hits):
        rr, cc = divmod(i, cols)
        y0, x0 = rr * th, cc * tw
        up = cv2.resize(h_rec["patch"], (tw, 108 * 4), interpolation=cv2.INTER_NEAREST)
        sheet[y0 : y0 + 108 * 4, x0 : x0 + tw] = up
        c_abbr = {"Top-Left": "TL", "Top-Right": "TR", "Bottom-Left": "BL", "Bottom-Right": "BR"}.get(h_rec["corner"], h_rec["corner"])
        d = h_rec["diag"]
        cv2.putText(sheet, f"#{i+1} ID:{h_rec['asset_id']} [{c_abbr}] NCC={h_rec['ncc_score']:.4f}", (x0 + 6, y0 + 108 * 4 + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.putText(sheet, f"UNVERIFIED std={d.get('std',0):.1f} dL={d.get('dL_all',0):+.1f} e={d.get('edge',0):.1f}", (x0 + 6, y0 + 108 * 4 + 52), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 210, 90), 2)
        cv2.rectangle(sheet, (x0, y0), (x0 + tw - 1, y0 + th - 1), (70, 70, 70), 2)

    cs_path = out_dir / "contact_sheet_calibrated_4x.png"
    cv2.imwrite(str(cs_path), sheet)

    enq = db.enqueue_unverified_sparkle_candidates(hits)
    prec = db.get_sparkle_precision_stats()
    print(f"=== 1c/1d CALIBRATED 161 SWEEP ===")
    print(f"Total hits with v3.1.0 structure+contrast gates: {len(hits)} (down from 92 in Pass 8)")
    print(f"Flat/white hits (std<2.0): {sum(1 for x in hits if x['diag'].get('std', 99) < 2.0)}")
    print(f"Non-BR hits: {[(x['asset_id'], x['corner'], x['ncc_score']) for x in hits if x['corner'] != 'Bottom-Right']}")
    print(f"Enqueued into Candidate Review Queue (labeled_by='system', notes='unverified...'): {enq}")
    print(f"Sparkle precision against human labels: {prec}")
    print(f"Saved contact sheet: {cs_path}")


def run_1f_synthetic_with_controls():
    eng = WatermarkDetectionEngine()
    wp = WatermarkProcessor()
    tpl = load_sparkle_template()  # 108x108 in [0,1]

    # Realistic textured dirt & sky backgrounds from asset #153 (read-only slices)
    bg_a = cv2.imread("excavater/other images/Gemini_Generated_Image_tbvtkxtbvtkxtbvt.png")
    dirt_tile = bg_a[900:1300, 300:700].copy() if bg_a is not None else np.full((400, 400, 3), 90, dtype=np.uint8)
    sky_tile = np.full((400, 400, 3), (235, 215, 195), dtype=np.uint8)  # realistic bright sky blue-gray
    flat_white = np.full((400, 400, 3), 255, dtype=np.uint8)
    flat_dark = np.full((400, 400, 3), 65, dtype=np.uint8)
    machine_tile = flat_white.copy()
    cv2.rectangle(machine_tile, (200, 200), (400, 400), (40, 145, 235), -1)  # yellow/orange boom block in BR
    cv2.line(machine_tile, (200, 200), (400, 200), (25, 25, 25), 5)

    def stamp_sparkle(base_bgr, alpha):
        out = base_bgr.astype(np.float32)
        if alpha > 0:
            x0, y0 = out.shape[1] - 108 - 40, out.shape[0] - 108 - 40
            w3 = np.repeat(tpl[:, :, None], 3, axis=2) * float(alpha)
            out[y0 : y0 + 108, x0 : x0 + 108] = np.clip(out[y0 : y0 + 108, x0 : x0 + 108] * (1.0 - w3) + 255.0 * w3, 0, 255)
        return out.astype(np.uint8)

    print("\n=== 1f. SYNTHETIC SPARKLE SUITE WITH BLANK CONTROLS & CONTRAST ===")
    print("Scenario        | Opacity | MaxNCC | dL_all | Edge  | Detected | Inpainted | Verdict")
    print("-" * 82)
    with tempfile.TemporaryDirectory() as tmpdir:
        scenarios = [
            ("blank_white_ctl", flat_white, [0.0]),
            ("blank_dark_ctl", flat_dark, [0.0]),
            ("blank_dirt_ctl", dirt_tile, [0.0]),
            ("flat_dark", flat_dark, [0.10, 0.20, 0.35, 0.60]),
            ("dirt", dirt_tile, [0.10, 0.20, 0.35, 0.60]),
            ("sky", sky_tile, [0.10, 0.20, 0.35, 0.60]),
            ("machine", machine_tile, [0.20, 0.35, 0.60]),
        ]
        for sname, base, ops in scenarios:
            for op in ops:
                img = stamp_sparkle(base, op)
                tmp_p = Path(tmpdir) / f"{sname}_{int(op*100)}.png"
                cv2.imwrite(str(tmp_p), img)
                cands, meta = eng.detect_gemini_sparkles(img)
                best_ncc = meta["corner_max_scores"].get("Bottom-Right", 0.0)
                if cands:
                    dL_v = cands[0].get("structure_diag", {}).get("dL_all", 0.0)
                    ed_v = cands[0].get("structure_diag", {}).get("edge", 0.0)
                else:
                    # Measure patch diag at stamp location for transparency
                    x0, y0 = img.shape[1] - 148, img.shape[0] - 148
                    _, _, diag = eng.evaluate_patch_gates(img[y0:y0+108, x0:x0+108], "Bottom-Right")
                    dL_v = diag.get("dL_all", 0.0)
                    ed_v = diag.get("edge", 0.0)
                res = wp.run({"id": 999999, "filename": tmp_p.name, "original_path": str(tmp_p), "current_path": str(tmp_p), "main_category": "other"})
                inpainted = bool(res.output_path and Path(res.output_path).exists())
                if res.output_path and Path(res.output_path).exists():
                    try:
                        Path(res.output_path).unlink()
                    except Exception:
                        pass
                print(f"{sname:15s} | {int(op*100):5d}%  | {best_ncc:6.4f} | {dL_v:+6.1f} | {ed_v:5.1f} | {str(bool(cands)):8s} | {str(inpainted):9s} | {res.recommended_verdict}")


if __name__ == "__main__":
    run_161_calibrated_sweep()
    run_1f_synthetic_with_controls()
