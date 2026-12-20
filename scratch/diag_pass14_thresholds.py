"""Targeted check for Pass 14 thresholds before editing production code:
1) Pure-CV UI pre-filter accuracy & speed across DEV55
2) Leftover text/line artifact check across all 150 children of 9 sheets
3) Relative-to-siblings small_items threshold across all 9 sheets & DEV55
4) Independent 1(e) blurred +-15% + 1-2px shifted sparkle test
"""
import json
import sqlite3
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import WatermarkDetectionEngine
from core.transparency_engine import detect_checkerboard_background, remove_checkerboard_rgba
from core.text_engine import TextDetectionEngine

r15 = json.load(open(ROOT / "reports/validation/pass13_results_15.json", encoding="utf-8"))
r40 = json.load(open(ROOT / "reports/validation/pass13_results_40_dev.json", encoding="utf-8"))
P13 = {int(x["asset_id"]): x for x in (r15 + r40)}

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM assets WHERE id <= 161 AND parent_asset_id IS NULL").fetchall()}
conn.close()

print("=== 1) PURE-CV UI PRE-FILTER ON DEV55 ===")
t0 = time.perf_counter()
prefilter_pass = []
for aid in sorted(P13):
    cls_m = P13[aid]["step_results"]["classification"]["metadata"]
    comp = cls_m.get("composition_type")
    is_cb = bool(cls_m.get("is_checkerboard_background"))
    if comp != "multiple_objects" and not is_cb:
        continue
    img = cv2.imread(rows[aid]["original_path"], cv2.IMREAD_UNCHANGED)
    bgr = img[:, :, :3]
    h, w = bgr.shape[:2]
    if is_cb:
        rgba, _ = remove_checkerboard_rgba(bgr)
        fg = (rgba[:, :, 3] > 127).astype(np.uint8)
    else:
        b_s = np.concatenate([bgr[:6,:].reshape(-1,3), bgr[-6:,:].reshape(-1,3), bgr[:,:6].reshape(-1,3), bgr[:,-6:].reshape(-1,3)])
        med_bg = np.median(b_s, axis=0)
        fg = (np.linalg.norm(bgr.astype(np.float32) - med_bg.astype(np.float32), axis=2) > 24.0).astype(np.uint8)
    fg_frac = float(np.mean(fg))
    if fg_frac >= 0.85 or fg_frac <= 0.05:
        continue
    # Pure CV UI container check: dark/slate/neutral low-chroma UI pixels (S < 65, V in 25..155) fraction of FG >= 0.25
    # AND >= 2 compact solid panels (fill >= 0.72, solidity >= 0.85, area >= 0.008 * img)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    slate = (fg > 0) & (hsv[:, :, 1] < 65) & (hsv[:, :, 2] >= 25) & (hsv[:, :, 2] <= 155)
    slate_fg_frac = float(np.sum(slate)) / max(1.0, float(np.sum(fg)))
    cnts, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    solid_panels = 0
    for c in cnts:
        area = cv2.contourArea(c)
        if area < 0.008 * h * w:
            continue
        x, y, cw, ch = cv2.boundingRect(c)
        sol = area / max(1.0, cv2.contourArea(cv2.convexHull(c)))
        fill = area / max(1.0, cw * ch)
        if fill >= 0.72 and sol >= 0.85:
            solid_panels += 1
    needs_ocr = (slate_fg_frac >= 0.22 and solid_panels >= 2)
    if needs_ocr or aid in (37, 86, 29, 89, 3, 141):
        print(f"  #{aid:3d} cat={cls_m.get('category'):6s} slate_fg={slate_fg_frac:.3f} solid_panels={solid_panels:2d} -> run_ui_ocr={needs_ocr}")
    if needs_ocr:
        prefilter_pass.append(aid)
print(f"CV UI prefilter selected {len(prefilter_pass)} assets: {prefilter_pass} in {time.perf_counter()-t0:.2f}s")

print("\n=== 2) CHILD ARTIFACT (OCR + DETACHED THIN DARK STROKE) ACROSS 150 CHILDREN OF 9 SHEETS ===")
txt_eng = TextDetectionEngine()
artifact_hits = []
for aid in [3, 20, 23, 37, 86, 141, 26, 27, 65]:
    cat = P13[aid]["step_results"]["classification"]["metadata"].get("category", "other")
    for c in P13[aid]["step_results"]["splitter"]["metadata"]["child_assets"]:
        cp = c["final_path"]
        img = cv2.imread(cp, cv2.IMREAD_UNCHANGED)
        if img is None:
            continue
        alpha = img[:, :, 3] if img.shape[2] == 4 else np.full(img.shape[:2], 255, dtype=np.uint8)
        fg = (alpha > 20).astype(np.uint8)
        nb, lb, sb, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
        main_a = max((int(sb[i, 4]) for i in range(1, nb)), default=1)
        # Detached small dark-stroke islands: area in [15..0.06*main_a] with low brightness (gray_mean < 120)
        gray = cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY)
        dark_islands = 0
        for i in range(1, nb):
            area = int(sb[i, 4])
            if 15 <= area < 0.06 * main_a:
                vals = gray[lb == i]
                if vals.size > 0 and float(np.mean(vals)) < 120.0:
                    dark_islands += 1
        # Only run OCR on non-UI cutouts with >= 1 detached dark island or low smoothness (<70) to stay fast & general
        ocr_boxes = []
        if cat != "ui" and (dark_islands >= 2 or c.get("signals", {}).get("mask_smoothness", 100) < 70):
            bxs, _, _, _ = txt_eng.detect_text(cp)
            ocr_boxes = [b.get("recognized_text", "") for b in bxs]
        if ocr_boxes or dark_islands >= 5:
            artifact_hits.append((aid, c["index"], c["child_id"], ocr_boxes, dark_islands, c["confidence"]))
            print(f"  ART P#{aid:3d} item #{c['index']:2d} (C#{c['child_id']}): ocr={ocr_boxes} dark_islands={dark_islands} conf={c['confidence']}")

print("\n=== 3) RELATIVE SMALL-ITEM RATIO ACROSS 9 SHEETS ===")
for aid in [3, 20, 23, 37, 86, 141, 26, 27, 65]:
    ca = P13[aid]["step_results"]["splitter"]["metadata"]["child_assets"]
    areas = [c["width"] * c["height"] for c in ca]
    p75 = float(np.percentile(areas, 75))
    med = float(np.median(areas))
    small_p75 = [c["index"] for c in ca if (c["width"] * c["height"]) / max(1.0, p75) < 0.45 and (c["width"] * c["height"]) / (2816 * 1536) < 0.008]
    small_area_only = [c["index"] for c in ca if (c["width"] * c["height"]) / (2816 * 1536) < 0.008]
    print(f"  P#{aid:3d}: N={len(ca):2d} med={med:7.0f} p75={p75:7.0f} | <0.8%parent={len(small_area_only):2d} | <0.45*p75 & <0.8%={len(small_p75):2d}")

print("\n=== 4) 1(E) INDEPENDENT RECALL TEST (BLURRED ALPHA +-15% + 1-2PX SHIFT) ===")
eng = WatermarkDetectionEngine()
th0, tw0 = eng._sparkle_tpl.shape
alpha_raw = eng._sparkle_alpha.astype(np.float32)
alpha_blur = cv2.GaussianBlur(alpha_raw, (5, 5), 1.2)
alpha_norm = np.clip(alpha_blur / float(np.max(alpha_blur)), 0.0, 1.0)
CLEAN10_SMOOTH = [
    (120, 0), (133, -1), (32, 1), (136, 1), (137, 0),
    (135, -1), (126, 1), (122, 0), (116, 0), (31, 0),
]
for op in [0.10, 0.20, 0.30, 0.40]:
    det, rem, mis = 0, 0, 0
    inv_scores = []
    for i, (aid, fl) in enumerate(CLEAN10_SMOOTH):
        base = cv2.flip(cv2.imread(rows[aid]["original_path"]), fl)
        h, w = base.shape[:2]
        scale = 0.85 if (i % 2 == 0) else 1.15
        dx = 1 if (i % 3 == 0) else (-2 if i % 3 == 1 else 2)
        dy = -1 if (i % 2 == 0) else 2
        cx, cy = w - 166 + dx, h - 166 + dy
        a = np.clip(alpha_norm * op * scale, 0.0, 0.95)[..., None]
        roi = base[cy:cy+th0, cx:cx+tw0].astype(np.float32)
        base[cy:cy+th0, cx:cx+tw0] = np.clip(roi * (1.0 - a) + 255.0 * a, 0, 255).astype(np.uint8)
        hits, _ = eng.detect_gemini_sparkles(base)
        br = [x for x in hits if x["corner"] == "Bottom-Right"]
        if not br:
            mis += 1
        else:
            det += 1
            h0 = max(br, key=lambda x: x["ncc_score"])
            bx, by, bw, bh = int(h0["x"]), int(h0["y"]), int(h0["width"]), int(h0["height"])
            cl, did, _ = eng.reverse_alpha_with_ring_cleanup(base, bx, by, bw, bh, run_ring_cleanup=True)
            cg = cv2.cvtColor(cl[by:by+bh, bx:bx+bw], cv2.COLOR_BGR2GRAY).astype(np.float32)
            inv_u = float(cv2.matchTemplate(cg, -eng._sparkle_tpl, cv2.TM_CCOEFF_NORMED)[0, 0])
            inv_scores.append(inv_u)
            if did and inv_u <= 0.35:
                rem += 1
    print(f"  opacity={int(op*100):2d}%: det={det}/10 rem={rem}/10 mis={mis}/10 max_inv_u={max(inv_scores) if inv_scores else 0:+.4f}")
