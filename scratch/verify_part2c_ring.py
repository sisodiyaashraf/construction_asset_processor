import json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, ENGINE_VERSION

print("WatermarkDetectionEngine version:", ENGINE_VERSION)
eng = WatermarkDetectionEngine()
out_dir = Path("reports/validation/pass11_sparkle")
out_dir.mkdir(parents=True, exist_ok=True)

for aid in (18, 21, 51, 126):
    a = db.get_asset(aid)
    p = Path(a["original_path"])
    img = cv2.imread(str(p), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    cands, _, _, _ = eng.detect_watermarks(p, include_generic=False)
    c = cands[0]
    bx, by, bw, bh = int(c["x"]), int(c["y"]), int(c["width"]), int(c["height"])
    sc_bef = float(c["ncc_score"])
    out_img, ok, ti = eng.reverse_alpha_with_ring_cleanup(img, bx, by, bw, bh, run_ring_cleanup=True)
    sc_aft = eng.score_sparkle_box(out_img, bx, by, bw, bh, c["corner"])
    red_pct = (sc_bef - max(0.0, sc_aft)) / max(1e-6, sc_bef) * 100.0
    allowed = ti["allowed_mask_full"]
    cx, cy = bx + bw // 2, by + bh // 2
    x1, y1 = max(0, cx - 60), max(0, cy - 60)
    x2, y2 = min(w, x1 + 120), min(h, y1 + 120)
    diff_all = np.abs(out_img.astype(np.int16) - img.astype(np.int16))
    outside_beyond_ring = int(np.max(diff_all[~allowed])) if np.any(~allowed) else 0
    outside_120_beyond_ring = int(np.max(diff_all[y1:y2, x1:x2][~allowed[y1:y2, x1:x2]])) if np.any(~allowed[y1:y2, x1:x2]) else 0
    print(f"ID {aid:3d} ({w}x{h}) box=({bx},{by},{bw}x{bh}) prio={c['position_prior']}: "
          f"NCC {sc_bef:.4f} -> {sc_aft:.4f} (-{red_pct:.1f}%) | "
          f"ring_px={ti['ring_triggered_px']} trace_p95: {ti['ring_trace_p95_before']}->{ti['ring_trace_p95_after']} "
          f"visible_trace={ti['visible_trace']} | max_diff_beyond_allowed_all={outside_beyond_ring}, in120={outside_120_beyond_ring}")

    # Save 6x before/after crop of 120x120 ROI
    cb = img[y1:y2, x1:x2]
    ca = out_img[y1:y2, x1:x2]
    da = np.clip(diff_all[y1:y2, x1:x2] * 4, 0, 255).astype(np.uint8)
    cb6 = cv2.resize(cb, (cb.shape[1]*6, cb.shape[0]*6), interpolation=cv2.INTER_NEAREST)
    ca6 = cv2.resize(ca, (ca.shape[1]*6, ca.shape[0]*6), interpolation=cv2.INTER_NEAREST)
    da6 = cv2.resize(da, (da.shape[1]*6, da.shape[0]*6), interpolation=cv2.INTER_NEAREST)
    sep = np.zeros((cb6.shape[0], 6, 3), dtype=np.uint8); sep[:, :] = [0, 165, 255]
    cv2.imwrite(str(out_dir / f"id_{aid}_pass11_6x_before_after_diff.png"), np.hstack([cb6, sep, ca6, sep, da6]))
