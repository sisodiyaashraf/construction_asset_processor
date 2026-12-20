"""Inspect WM trace diffs, child alpha holes vs intentional openings, and cheap OCR prefilter recall."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

p13 = {x["asset_id"]: x for x in json.load(open(ROOT / "reports/validation/pass13_results_15.json")) + json.load(open(ROOT / "reports/validation/pass13_results_40_dev.json"))}
p14 = {x["asset_id"]: x for x in json.load(open(ROOT / "reports/validation/pass14_results_15.json")) + json.load(open(ROOT / "reports/validation/pass14_results_40_dev.json"))}

print("=== WM TRACE DIFF P13 vs P14 ===")
for aid in (2, 29, 65, 69, 76, 159):
    c13 = p13[aid]["step_results"]["watermark_cleanup"]["metadata"]["candidates"][0]
    v13 = p13[aid]["step_results"]["watermark_cleanup"]["recommended_verdict"]
    c14 = p14[aid]["step_results"]["watermark_cleanup"]["metadata"]["candidates"][0]
    v14 = p14[aid]["step_results"]["watermark_cleanup"]["recommended_verdict"]
    print(f"  #{aid:3d}: P13 p95_after={c13.get('ring_trace_p95_after')} v={v13} | P14 p95_after={c14.get('ring_trace_p95_after')} v={v14} k={c14.get('k_est')} sh={c14.get('shift')}")

print("\n=== ALPHA HOLES CHECK ACROSS 595 CHILDREN (WHOLE VS BACKGROUND-COLORED INTERIOR HOLES) ===")
# A true background opening (like cab window or wheel gap) has its original cutout background color (white >235 or checkerboard)
# Whereas an accidental erosion hole inside an asset body (like light steel/paint eroded by bg_removal) can be checked via raw_cutout_path vs final_path!
err_holes = []
legit_openings = []
for aid in sorted(p14):
    for c in p14[aid]["step_results"].get("splitter", {}).get("metadata", {}).get("child_assets", []):
        fp = Path(c["final_path"])
        rp = Path(c["raw_cutout_path"])
        if not fp.exists() or not rp.exists():
            continue
        im_f = cv2.imread(str(fp), cv2.IMREAD_UNCHANGED)
        im_r = cv2.imread(str(rp), cv2.IMREAD_UNCHANGED)
        if im_f is None or im_r is None or len(im_f.shape) < 3 or im_f.shape[2] < 4:
            continue
        if im_r.shape[:2] != im_f.shape[:2]:
            im_r = cv2.resize(im_r, (im_f.shape[1], im_f.shape[0]), interpolation=cv2.INTER_NEAREST)
        fg = (im_f[:, :, 3] > 20).astype(np.uint8)
        inv = (1 - fg).astype(np.uint8)
        nb, lb, st, _ = cv2.connectedComponentsWithStats(inv, connectivity=8)
        ih, iw = fg.shape
        raw_g = cv2.cvtColor(im_r[:, :, :3], cv2.COLOR_BGR2GRAY) if len(im_r.shape) >= 3 else im_r
        bad_hole_px = 0
        for k in range(1, nb):
            x, y, w, h, area = st[k]
            if x > 0 and y > 0 and (x + w) < iw and (y + h) < ih and area >= 30:
                # Was this interior transparent region originally background-like (white >232 or checkerboard) OR was it non-white object body (accidental hole)?
                sub_raw = raw_g[lb == k]
                sub_bgr = im_r[:, :, :3][lb == k]
                mean_r = float(np.mean(sub_raw))
                sat_r = float(np.mean(np.max(sub_bgr, axis=1) - np.min(sub_bgr, axis=1)))
                # If raw pixels are colored (sat > 18) or dark/mid-tone non-checkerboard, bg_removal punched a hole in painted/shaded body!
                # Wait: dark outlines or dark background? Clean studio bg is white >232, cb has ~160..215 gray tiles
                if c["is_white_bg"]:
                    is_eroded = mean_r < 228.0 or sat_r > 18.0
                else:
                    is_eroded = sat_r > 22.0 or mean_r < 120.0
                if is_eroded:
                    bad_hole_px += int(area)
                else:
                    legit_openings.append((aid, c["index"], int(area), round(mean_r, 1)))
        if bad_hole_px >= 60:
            err_holes.append((aid, c["index"], bad_hole_px))

print(f"Children with accidental eroded interior alpha holes (>=60px non-bg interior eroded): {len(err_holes)}")
print("  samples:", err_holes[:20])
print(f"Children with background-colored interior openings (windows/frames): {len(legit_openings)}")
