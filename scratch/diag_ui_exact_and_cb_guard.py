"""Quick 5s diagnostic for:
- Per-corner details of 10%-40% synthetic sparkles
- Checkerboard foreground-closing light/metallic bay metric + obj_id_86_edge_3x.png
- True border-aware UI interior OCR metric across ALL DEV55
"""
import json
import sqlite3
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import WatermarkDetectionEngine, compute_masked_ncc_map
from core.transparency_engine import detect_checkerboard_background, remove_checkerboard_rgba
from core.text_engine import TextDetectionEngine

CHECKERBOARD_IDS = [3, 20, 23, 37, 86, 141]
COLLECTION_IDS = [26, 27, 65]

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

eng = WatermarkDetectionEngine()
th0, tw0 = eng._sparkle_tpl.shape
alpha_tpl = eng._sparkle_alpha
alpha_norm = np.clip(alpha_tpl / float(np.max(alpha_tpl)), 0.0, 1.0)

CLEAN10_CFG = [
    (46, "BR", None),
    (120, "TR", 0),
    (133, "TL", -1),
    (32, "BL", 1),
    (136, "BL", 1),
    (137, "TR", 0),
    (135, "TL", -1),
    (126, "BL", 1),
    (122, "TR", 0),
    (116, "TR", 0),
]

print("=== 1) PER-CORNER 10% AND 20% SYNTHETIC STAMP DIAGNOSTICS ===")
for op in [0.10, 0.20]:
    print(f"-- opacity={int(op*100)}% --")
    for aid, cname, fl in CLEAN10_CFG:
        img = cv2.imread(rows[aid]["original_path"])
        if fl is not None:
            img = cv2.flip(img, fl)
        h, w = img.shape[:2]
        cx, cy = w - 166, h - 166
        a = (alpha_norm * op)[..., None]
        roi = img[cy:cy+th0, cx:cx+tw0].astype(np.float32)
        stamped = np.clip(roi * (1.0 - a) + 255.0 * a, 0, 255).astype(np.uint8)
        gray = cv2.cvtColor(stamped, cv2.COLOR_BGR2GRAY).astype(np.float32)
        tpl = eng._sparkle_tpl
        star_core = tpl > 0.55
        star_full = tpl > 0.25
        notches = (~star_full) & (tpl < 0.05) & (np.abs(np.mgrid[0:th0, 0:tw0][1] - tw0/2) < tw0*0.39) & (np.abs(np.mgrid[0:th0, 0:tw0][0] - th0/2) < th0*0.39)
        u = float(cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)[0, 0])
        m08 = float(compute_masked_ncc_map(gray, tpl, min_nonwhite_frac=0.08)[0, 0])
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        ee = float(np.mean(np.hypot(gx, gy)[star_full]))
        st = float(np.std(gray))
        dl = float(np.mean(gray[star_core]) - np.mean(gray[notches]))
        nwf = float(np.mean(gray[star_core] < 248.0))
        print(f"  #{aid:3d} ({cname}->BR): mean={roi.mean():5.1f} u={u:6.3f} m08={m08:6.3f} std={st:5.2f} edge={ee:6.2f} dL={dl:5.2f} nwf={nwf:.2f}")

print("\n=== 2) CHECKERBOARD BAY/ENCLOSED LIGHT EROSION METRIC + #86 EDGE CROP ===")
edge_dir = ROOT / "reports" / "validation" / "pass13_checkerboard_edges"
for aid in CHECKERBOARD_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    is_cb, hits, tones = detect_checkerboard_background(img)
    rgba, _ = remove_checkerboard_rgba(img, tones=tones)
    t0, t1 = min(tones[0]), max(tones[0])
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sat = np.max(img, axis=2).astype(np.float32) - np.min(img, axis=2).astype(np.float32)
    fg_fill = (rgba[:, :, 3] > 127).astype(np.uint8)
    non_br = np.ones((h, w), dtype=bool)
    non_br[h - 200:, w - 200:] = False

    # Enclosed foreground bays created when checkerboard removal eats into light/metallic rims:
    # Close fg_fill by 21x21 -> pixels in bg inside closed fg hull that are light/metallic neutral (gray > t1 - 5 or > 175)
    closed = cv2.morphologyEx(fg_fill, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8)) > 0
    bay = closed & (~(fg_fill > 0)) & non_br
    light_bay = bay & (gray > max(t1 - 5.0, 175.0)) & (sat < 35.0)
    bright_bay = bay & (gray > t1 + 10.0) & (sat < 35.0)
    # Also connected blobs of light_bay >= 40px
    nb, lb, sb, _ = cv2.connectedComponentsWithStats(light_bay.astype(np.uint8), connectivity=8)
    bay_blobs = [(int(sb[i, 4]), int(sb[i, 0]), int(sb[i, 1])) for i in range(1, nb) if sb[i, 4] >= 40]
    nb2, lb2, sb2, _ = cv2.connectedComponentsWithStats(bright_bay.astype(np.uint8), connectivity=8)
    bright_bay_blobs = [(int(sb2[i, 4]), int(sb2[i, 0]), int(sb2[i, 1])) for i in range(1, nb2) if sb2[i, 4] >= 40]
    print(f"  #{aid:3d} (tones {t0:.0f},{t1:.0f}): bay_all={int(bay.sum()):5d} light_bay={int(light_bay.sum()):5d} (blobs>=40:{bay_blobs[:3]}) bright_bay={int(bright_bay.sum()):5d} (blobs>=40:{bright_bay_blobs[:3]})")

    if aid == 86:
        # Save 3x edge crop on #86 light/metallic border (max edge gradient & gray > 130)
        fg_edge = (fg_fill > 0) & non_br & (cv2.erode(fg_fill, np.ones((9, 9), np.uint8)) == 0) & (gray > 120)
        ws = 140
        integral = cv2.integral(fg_edge.astype(np.uint8))
        best_cnt, best_xy = -1, (0, 0)
        for yy in range(0, h - ws - 200, 20):
            for xx in range(0, w - ws, 20):
                cnt = int(integral[yy+ws, xx+ws] - integral[yy, xx+ws] - integral[yy+ws, xx] + integral[yy, xx])
                if cnt > best_cnt:
                    best_cnt = cnt
                    best_xy = (xx, yy)
        cx, cy = best_xy
        b = img[cy:cy+ws, cx:cx+ws]
        a_sub = rgba[cy:cy+ws, cx:cx+ws]
        af = a_sub[:, :, 3:4].astype(np.float32) / 255.0
        comp = np.clip(a_sub[:, :, :3].astype(np.float32) * af + 30.0 * (1.0 - af), 0, 255).astype(np.uint8)
        mov = b.copy()
        eb = cv2.morphologyEx(fg_fill[cy:cy+ws, cx:cx+ws], cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
        mov[eb] = (0, 255, 0)
        panel = np.hstack([cv2.resize(b, (ws*3, ws*3), interpolation=cv2.INTER_NEAREST),
                           cv2.resize(comp, (ws*3, ws*3), interpolation=cv2.INTER_NEAREST),
                           cv2.resize(mov, (ws*3, ws*3), interpolation=cv2.INTER_NEAREST)])
        cv2.putText(panel, f"ID #86 OBJ edge (green=fg border, tones={t0:.0f},{t1:.0f})", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
        cv2.imwrite(str(edge_dir / "obj_id_86_edge_3x.png"), panel)

print("\n=== 3) REAL FOREGROUND UI SIGNAL ACROSS ALL DEV55 ===")
txt_eng = TextDetectionEngine()
for aid in DEV55_IDS:
    p = rows[aid]["original_path"]
    cur_p = DEV55[aid].get("current_path") or p
    img = cv2.imread(cur_p if Path(cur_p).exists() else p, cv2.IMREAD_UNCHANGED)
    h, w = img.shape[:2]
    bgr = img[:, :, :3]
    has_real_alpha = (img.shape[2] == 4) and (float(np.mean(img[:, :, 3] < 127)) > 0.05)
    if has_real_alpha:
        fg_bin = (img[:, :, 3] > 127).astype(np.uint8)
    else:
        b_samples = np.concatenate([bgr[:6, :].reshape(-1, 3), bgr[-6:, :].reshape(-1, 3), bgr[:, :6].reshape(-1, 3), bgr[:, -6:].reshape(-1, 3)], axis=0)
        med_bg = np.median(b_samples, axis=0)
        dist = np.linalg.norm(bgr.astype(np.float32) - med_bg.astype(np.float32), axis=2)
        fg_bin = (dist > 24.0).astype(np.uint8)
    boxes, _, _, _ = txt_eng.detect_text(p)
    in_cnt, short_in, out_cnt, ui_panel_in = 0, 0, 0, 0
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
            in_cnt += 1
            if len(txt) <= 22:
                short_in += 1
            patch = bgr[y1:y2, x1:x2]
            if float(np.std(patch)) < 75.0:
                ui_panel_in += 1
        else:
            out_cnt += 1
    if in_cnt >= 2 or aid in CHECKERBOARD_IDS + COLLECTION_IDS:
        print(f"  #{aid:3d} {rows[aid].get('category','?'):16s} {rows[aid].get('composition_type','?'):16s} real_alpha={int(has_real_alpha)} fg={fg_bin.mean():.2f} ocr={len(boxes):2d} in={in_cnt:2d} short_in={short_in:2d} out={out_cnt:2d}")
