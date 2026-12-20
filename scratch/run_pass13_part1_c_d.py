"""Execute Pass 13 Part 1(c) on 7 new DEV55 hits and Part 1(d) on 10 clean corners x 4 opacities in a temp folder."""
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import WatermarkDetectionEngine, SPARKLE_NCC_THRESHOLD_CANONICAL

NEW_DEV_IDS = [2, 3, 12, 37, 54, 87, 141]
CLEAN10_SMOOTH = [
    (120, 0), (133, -1), (32, 1), (136, 1), (137, 0),
    (135, -1), (126, 1), (122, 0), (116, 0), (31, 0),
]

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
rows_by_id = {r["id"]: dict(r) for r in conn.execute("SELECT id, filename, original_path FROM assets WHERE id <= 161").fetchall()}
conn.close()

eng = WatermarkDetectionEngine()
rem_dir = ROOT / "reports" / "validation" / "pass13_faint_sparkles"
rem_dir.mkdir(parents=True, exist_ok=True)

print("=== 1C: REVERSE ALPHA REMOVAL ON 7 NEW DEV55 HITS ===")
for aid in NEW_DEV_IDS:
    img = cv2.imread(rows_by_id[aid]["original_path"])
    hits, _ = eng.detect_gemini_sparkles(img)
    h0 = max(hits, key=lambda x: x["ncc_score"])
    bx, by, bw, bh = int(h0["x"]), int(h0["y"]), int(h0["width"]), int(h0["height"])
    sc_before = float(h0["ncc_score"])
    cleaned, did_rev, trace_info = eng.reverse_alpha_with_ring_cleanup(img, bx, by, bw, bh, run_ring_cleanup=True)
    allowed_full = trace_info.get("allowed_mask_full")
    if allowed_full is None:
        allowed_full = eng.get_sparkle_inpaint_mask(img.shape[:2], bx, by, bw, bh, dilate_px=3) > 0
    out_diff = int(np.max(np.abs(cleaned.astype(np.int16) - img.astype(np.int16))[~allowed_full])) if np.any(~allowed_full) else 0
    # Score after via both score_sparkle_box AND canonical eval_patch_gates (and unmasked ncc on #12 route)
    s_box_after = eng.score_sparkle_box(cleaned, bx, by, bw, bh, h0["corner"])
    ok_after, sc_gate_after, diag_after = eng.evaluate_patch_gates(cleaned[by:by+bh, bx:bx+bw], h0["corner"], canonical_br=True)
    eff_after = max(s_box_after, sc_gate_after if ok_after else 0.0)
    drop_pct = ((sc_before - max(0.0, eff_after)) / max(1e-6, sc_before)) * 100.0 if sc_before > 0 else 100.0
    ring_px = int(trace_info.get("ring_triggered_px", 0))
    vis_trace = bool(trace_info.get("visible_trace", False))
    accepted = bool(did_rev and drop_pct >= 50.0 and out_diff == 0)
    method = "reverse_alpha+ring_telea" if ring_px >= 8 else "reverse_alpha"
    if not accepted:
        # Check Telea fallback as WatermarkProcessor does
        cand_m = eng.get_sparkle_inpaint_mask(img.shape[:2], bx, by, bw, bh, dilate_px=2)
        tel_img = cv2.inpaint(img, cand_m, 3, cv2.INPAINT_TELEA)
        s_tel = eng.score_sparkle_box(tel_img, bx, by, bw, bh, h0["corner"])
        drop_tel = ((sc_before - max(0.0, s_tel)) / max(1e-6, sc_before)) * 100.0
        print(f"  #{aid:3d}: rev NOT accepted (drop={drop_pct:.1f}%) -> telea drop={drop_tel:.1f}%")
    print(f"  #{aid:3d} ({h0['corner']}): method={method} pre={sc_before:.4f} post={eff_after:.4f} (box={s_box_after:.4f}, gate={sc_gate_after if ok_after else 0.0:.4f}) drop={drop_pct:.1f}% out_diff={out_diff} ring_px={ring_px} p95_before={trace_info.get('ring_trace_p95_before',0):.1f} p95_after={trace_info.get('ring_trace_p95_after',0):.1f} visible_trace={vis_trace} needs_review={vis_trace or not accepted}")

    # Save 6x before/after comparison crop
    b_roi = img[by:by+bh, bx:bx+bw]
    a_roi = cleaned[by:by+bh, bx:bx+bw]
    d_roi = np.clip(np.abs(b_roi.astype(np.int16) - a_roi.astype(np.int16)) * 6, 0, 255).astype(np.uint8)
    b6 = cv2.resize(b_roi, (bw*6, bh*6), interpolation=cv2.INTER_NEAREST)
    a6 = cv2.resize(a_roi, (bw*6, bh*6), interpolation=cv2.INTER_NEAREST)
    d6 = cv2.resize(d_roi, (bw*6, bh*6), interpolation=cv2.INTER_NEAREST)
    panel = np.hstack([b6, a6, d6])
    cv2.putText(panel, f"ID #{aid} pre={sc_before:.3f} -> post={eff_after:.3f} (drop={drop_pct:.1f}%, trace={vis_trace})", (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 255), 2)
    cv2.imwrite(str(rem_dir / f"id_{aid}_removal_6x.png"), panel)

print("\n=== 1D: STAMPED SPARKLE RECALL SUITE (10 CLEAN CORNERS x 10/20/30/40%) ===")
alpha_tpl = eng._sparkle_alpha
alpha_norm = np.clip(alpha_tpl / float(np.max(alpha_tpl)), 0.0, 1.0)
th0, tw0 = eng._sparkle_tpl.shape
tmp_dir = Path(tempfile.mkdtemp(prefix="pass13_sparkle_recall_"))
try:
    for op in [0.10, 0.20, 0.30, 0.40]:
        detected = 0
        removed = 0
        missed = 0
        fails = []
        for idx, (aid, fl) in enumerate(CLEAN10_SMOOTH):
            temp_id = f"tmp_sp_{int(op*100)}_{idx}"
            base = cv2.flip(cv2.imread(rows_by_id[aid]["original_path"]), fl)
            h, w = base.shape[:2]
            cx, cy = w - 166, h - 166
            a = (alpha_norm * op)[..., None]
            roi = base[cy:cy+th0, cx:cx+tw0].astype(np.float32)
            base[cy:cy+th0, cx:cx+tw0] = np.clip(roi * (1.0 - a) + 255.0 * a, 0, 255).astype(np.uint8)
            tmp_path = tmp_dir / f"{temp_id}.png"
            cv2.imwrite(str(tmp_path), base)
            loaded = cv2.imread(str(tmp_path))
            hits, _ = eng.detect_gemini_sparkles(loaded)
            br_hits = [h_it for h_it in hits if h_it["corner"] == "Bottom-Right"]
            if not br_hits:
                missed += 1
                fails.append((temp_id, aid, "not_detected"))
            else:
                detected += 1
                h0 = max(br_hits, key=lambda x: x["ncc_score"])
                bx, by, bw, bh = int(h0["x"]), int(h0["y"]), int(h0["width"]), int(h0["height"])
                sc_b = float(h0["ncc_score"])
                cleaned, did_rev, tr = eng.reverse_alpha_with_ring_cleanup(loaded, bx, by, bh=bh, bw=bw, run_ring_cleanup=True)
                s_a = eng.score_sparkle_box(cleaned, bx, by, bw, bh, "Bottom-Right")
                ok_g, sc_g, _ = eng.evaluate_patch_gates(cleaned[by:by+bh, bx:bx+bw], "Bottom-Right", canonical_br=True)
                eff_a = max(s_a, sc_g if ok_g else 0.0)
                red = ((sc_b - max(0.0, eff_a)) / max(1e-6, sc_b))
                am = tr.get("allowed_mask_full")
                od = int(np.max(np.abs(cleaned.astype(np.int16) - loaded.astype(np.int16))[~am])) if am is not None and np.any(~am) else 0
                if did_rev and red >= 0.50 and od == 0:
                    removed += 1
                else:
                    fails.append((temp_id, aid, f"rem_fail(red={red:.2f},od={od})"))
        print(f"  opacity={int(op*100):2d}%: detected={detected}/10 removed={removed}/10 missed={missed}/10 fails={fails}")
finally:
    shutil.rmtree(tmp_dir, ignore_errors=True)
    print(f"Cleaned up temp dir: exists={tmp_dir.exists()}")
