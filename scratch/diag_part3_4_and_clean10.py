"""Fast diagnostic for:
1) Part 2: where bright/off-tone checkerboard removals sit on #3, #20, #23, #37, #86, #141
2) Part 3: child cutouts on 9 sheets (#3, #20, #23, #37, #86, #141, #26, #27, #65)
3) Part 4: exact OCR-in-foreground UI signals across ALL DEV55
4) Clean non-white corner availability in DEV55 for 10-image 10/20/30/40% recall test
"""
import json
import sqlite3
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import WatermarkDetectionEngine
from core.transparency_engine import detect_checkerboard_background, remove_checkerboard_rgba
from core.collection_splitter_engine import CollectionSplitterEngine
from core.text_engine import TextDetectionEngine
from core.processors.splitter_processor import SplitterProcessor

CHECKERBOARD_IDS = [3, 20, 23, 37, 86, 141]
COLLECTION_IDS = [26, 27, 65]
CLEAN_BR_IDS = [1, 10, 11, 13, 15, 24, 46, 55, 88, 89, 95, 97, 108, 123, 124, 145]

with open(ROOT / "reports" / "validation" / "pass12_results_15.json", "r", encoding="utf-8") as f:
    r15 = json.load(f)
with open(ROOT / "reports" / "validation" / "pass12_results_40_dev.json", "r", encoding="utf-8") as f:
    r40 = json.load(f)
DEV55 = {int(x["asset_id"]): x for x in (r15 + r40)}
DEV55_IDS = list(DEV55.keys())

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM assets").fetchall()}
conn.close()

print("=== PART 2B: CHECKERBOARD BRIGHT/LIGHT INCURSION ON #3, #20, #23, #37, #86, #141 ===")
edge_dir = ROOT / "reports" / "validation" / "pass13_checkerboard_edges"
for aid in CHECKERBOARD_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    is_cb, hits, tones = detect_checkerboard_background(img)
    rgba, bg_mask = remove_checkerboard_rgba(img, tones=tones)
    t0, t1 = min(tones[0]), max(tones[0])
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sat = np.max(img, axis=2).astype(np.float32) - np.min(img, axis=2).astype(np.float32)
    fg_fill = (rgba[:, :, 3] > 127).astype(np.uint8)
    non_br = np.ones((h, w), dtype=bool)
    non_br[h - 200:, w - 200:] = False

    # Note: where are pixels in bg_mask with gray > t1 + 10 or in bright metallic objects?
    # Look for bg_mask pixels within 5px of fg_fill that ALSO have low local gradient / solid light region OR > t1 + 10:
    dil5 = cv2.dilate(fg_fill, np.ones((11, 11), np.uint8), iterations=1) > 0
    near_fg_bg = (~(fg_fill > 0)) & dil5 & non_br
    # Check light object erosion: bright/metallic neutral foreground that got connected to bg_mask
    # Specifically pixels in near_fg_bg whose gray > t1 + 10 OR > 230
    bright_leak = near_fg_bg & (gray > max(t1 + 10.0, 220.0)) & (sat < 26.0)
    # Count connected components of bright_leak with area >= 25px (to ignore 1px anti-aliased fringe)
    nb, lb, sb, _ = cv2.connectedComponentsWithStats(bright_leak.astype(np.uint8), connectivity=8)
    big_bright_blobs = [(int(sb[i, 0]), int(sb[i, 1]), int(sb[i, 2]), int(sb[i, 3]), int(sb[i, 4])) for i in range(1, nb) if sb[i, 4] >= 25]
    # Also check off_tone_interior: pixels in bg_mask anywhere (outside BR) whose gray differs >12 from BOTH t0 and t1 AND > 3px from dark/light transition (i.e. NOT 1-2px AA edge!)
    min_tdist = np.minimum(np.abs(gray - t0), np.abs(gray - t1))
    # Distance from checkerboard transition: erode off-tone mask by 1px (3x3) so single-pixel AA lines disappear!
    off_tone_12 = ((~(fg_fill > 0)) & non_br & (min_tdist > 12.0)).astype(np.uint8)
    solid_off_tone = cv2.erode(off_tone_12, np.ones((3, 3), np.uint8)) > 0
    near_solid_off = solid_off_tone & dil5
    print(f"  #{aid:3d} tones=({t0:.0f},{t1:.0f}): bright_leak_px={int(bright_leak.sum()):5d} blobs>=25px={len(big_bright_blobs)} {big_bright_blobs[:3]} | solid_off_tone_near_fg={int(near_solid_off.sum()):5d}")

print("\n=== PART 3: CHILDREN OF 9 SHEETS (SPLITTER ON CLEANED NON-CB IMAGES) ===")
splitter = CollectionSplitterEngine()
sp_proc = SplitterProcessor()
for aid in CHECKERBOARD_IDS + COLLECTION_IDS:
    cur_p = DEV55[aid].get("current_path") or rows[aid]["original_path"]
    if not Path(cur_p).exists():
        cur_p = rows[aid]["original_path"]
    comp_type, regs, expl, method = splitter.analyze_composition(cur_p)
    res_sp = sp_proc.process({"id": aid, "current_path": cur_p, "original_path": rows[aid]["original_path"], "composition_type": "multiple_objects", "category": rows[aid].get("category") or "other"}) if hasattr(sp_proc, "process") else None
    h, w = cv2.imread(cur_p).shape[:2]
    areas = sorted([r.get("area_ratio", r["width"] * r["height"] / (w * h)) for r in regs])
    border_touch = sum(1 for r in regs if r["x"] <= 2 or r["y"] <= 2 or (r["x"] + r["width"]) >= (w - 2) or (r["y"] + r["height"]) >= (h - 2))
    tiny = [r for r in regs if (r["width"] * r["height"]) / (w * h) < 0.008]
    print(f"  #{aid:3d} ({Path(cur_p).name}): comp={comp_type} regions={len(regs)} border_touch={border_touch} tiny(<0.8%)={len(tiny)} min_area={min(areas) if areas else 0:.4f} max_area={max(areas) if areas else 0:.4f} method={method}")

print("\n=== PART 4: UI SIGNALS ACROSS ALL 55 DEV ASSETS ===")
txt_eng = TextDetectionEngine()
for aid in DEV55_IDS:
    p = rows[aid]["original_path"]
    cur_p = DEV55[aid].get("current_path") or p
    img = cv2.imread(cur_p if Path(cur_p).exists() else p, cv2.IMREAD_UNCHANGED)
    h, w = img.shape[:2]
    is_cb, hits, tones = detect_checkerboard_background(img[:, :, :3])
    if img.shape[2] == 4:
        fg_bin = (img[:, :, 3] > 127).astype(np.uint8)
    elif is_cb:
        work_img, _ = remove_checkerboard_rgba(img[:, :, :3], tones=tones)
        fg_bin = (work_img[:, :, 3] > 127).astype(np.uint8)
    else:
        gray_w = cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY)
        fg_bin = (gray_w < 244).astype(np.uint8)

    boxes, glyph_only, _, _ = txt_eng.detect_text(p)
    inside_ocr = 0
    short_inside = 0
    ui_panel_in = 0
    hsv = cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2HSV)
    # Dark or neutral/muted UI button/panel color (S<70, V in 25..210)
    panel_px = ((hsv[:, :, 1] < 70) & (hsv[:, :, 2] >= 25) & (hsv[:, :, 2] <= 215)).astype(np.uint8)
    for b in boxes:
        bx, by, bw, bh = int(b.get("box_x", 0)), int(b.get("box_y", 0)), int(b.get("box_w", 0)), int(b.get("box_h", 0))
        if bw <= 0 or bh <= 0:
            continue
        pad = 14
        x1, y1 = max(0, bx - pad), max(0, by - pad)
        x2, y2 = min(w, bx + bw + pad), min(h, by + bh + pad)
        ring = fg_bin[y1:y2, x1:x2].copy()
        ring[by - y1:by + bh - y1, bx - x1:bx + bw - x1] = 0
        ring_area = max(1, ring.size - bw * bh)
        surround_fg = float(ring.sum()) / float(ring_area)
        txt = (b.get("recognized_text") or "").strip()
        if surround_fg >= 0.75:
            inside_ocr += 1
            if len(txt) <= 24:
                short_inside += 1
            ring_p = panel_px[y1:y2, x1:x2].copy()
            ring_p[by - y1:by + bh - y1, bx - x1:bx + bw - x1] = 0
            if float(ring_p.sum()) / float(ring_area) >= 0.45:
                ui_panel_in += 1
    if inside_ocr >= 1 or aid in CHECKERBOARD_IDS + COLLECTION_IDS:
        print(f"  #{aid:3d} {rows[aid].get('category','?'):16s} cur_cb={int(is_cb)} orig_cb={int(aid in CHECKERBOARD_IDS)} ocr={len(boxes):2d} in={inside_ocr:2d} short_in={short_inside:2d} ui_panel_in={ui_panel_in:2d} fg_frac={fg_bin.mean():.2f}")

print("\n=== CLEAN UNIFORM/SMOOTH NON-WHITE CORNERS AVAILABLE IN DEV55 FOR 1D TEST ===")
eng = WatermarkDetectionEngine()
th0, tw0 = eng._sparkle_tpl.shape
alpha_tpl = eng._sparkle_alpha
alpha_norm = np.clip(alpha_tpl / float(np.max(alpha_tpl)), 0.0, 1.0)
cands = []
for aid in DEV55_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    mx, my = 166 - tw0, 166 - th0
    corners = [("BR", w - 166, h - 166)] if aid in CLEAN_BR_IDS else [("TL", mx, my), ("TR", w - 166, my), ("BL", mx, h - 166)]
    for cname, px, py in corners:
        roi = gray[py:py+th0, px:px+tw0]
        m = float(roi.mean())
        s = float(roi.std())
        if m < 235.0:
            cands.append((s, m, aid, cname))
for s, m, aid, c in sorted(cands)[:20]:
    print(f"  clean nonwhite corner: #{aid:3d} {c:2s} std={s:5.2f} mean={m:5.1f}")
