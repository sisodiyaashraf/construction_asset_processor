"""Quick 8-second diagnostic:
1) Border-aware fg_bin UI signal across DEV55
2) 10/20/30/40% stamped sparkle scores on 10 non-white clean corners (rotated cleanly to BR)
3) Crops of bright_leak blobs on #3, #37, #141
4) Exact SplitterProcessor child + discarded_fragments stats on all 9 sheets
"""
import json
import sqlite3
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import WatermarkDetectionEngine, compute_masked_ncc_map, _build_parametric_astroid_template
from core.transparency_engine import detect_checkerboard_background, remove_checkerboard_rgba
from core.collection_splitter_engine import CollectionSplitterEngine
from core.text_engine import TextDetectionEngine
from core.processors.splitter_processor import SplitterProcessor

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

print("=== 1) STAMPED SPARKLE 10/20/30/40% ON 10 CLEAN NON-WHITE CORNERS (ROTATED TO BR) ===")
eng = WatermarkDetectionEngine()
th0, tw0 = eng._sparkle_tpl.shape
alpha_tpl = eng._sparkle_alpha
alpha_norm = np.clip(alpha_tpl / float(np.max(alpha_tpl)), 0.0, 1.0)
# 10 verified-clean non-white corners from distinct images (exact rotation puts target corner at BR canonical)
CLEAN10_CFG = [
    (46, "BR", None),
    (120, "TR", cv2.ROTATE_90_CLOCKWISE),     # wait: TR -> BR via 90 CW! (wait: non-square aspect changes? Actually BR canonical is offset from (w-166, h-166) regardless of WxH, OR vertical flip maps TR -> BR keeping WxH identical!)
    (133, "TL", cv2.ROTATE_180),               # TL -> BR via 180 keeps WxH identical!
    (32,  "BL", 0),                            # horizontal flip maps BL -> BR keeping WxH!
    (136, "BL", 0),
    (137, "TR", 1),                            # vertical flip wait: flipCode=0 is flip vertically (top<->bottom)! TR -> BR with flipCode=0, BL -> BR with flipCode=1!
    (135, "TL", -1),                           # flipCode=-1 is 180 deg! TL -> BR!
    (126, "BL", 1),
    (122, "TR", 0),
    (116, "TR", 0),
]

for op in [0.10, 0.20, 0.30, 0.40]:
    u_vals, m_vals, edges, stds, dls = [], [], [], [], []
    for aid, cname, fl in CLEAN10_CFG:
        img = cv2.imread(rows[aid]["original_path"])
        if fl is not None:
            if cname == "TR":
                fl = 0  # flip top-bottom -> TR becomes BR
            elif cname == "BL":
                fl = 1  # flip left-right -> BL becomes BR
            elif cname == "TL":
                fl = -1 # 180 deg -> TL becomes BR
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
        notches = (~star_full) & (tpl < 0.05)
        u = float(cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)[0, 0])
        m = float(compute_masked_ncc_map(gray, tpl, min_nonwhite_frac=0.08)[0, 0])
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        ee = float(np.mean(np.hypot(gx, gy)[star_full]))
        st = float(np.std(gray))
        dl = float(np.mean(gray[star_core]) - np.mean(gray[notches]))
        u_vals.append(u); m_vals.append(m); edges.append(ee); stds.append(st); dls.append(dl)
    print(f"  opacity={int(op*100)}%: u=[{min(u_vals):.3f}..{max(u_vals):.3f}] m08=[{min(m_vals):.3f}..{max(m_vals):.3f}] std=[{min(stds):.2f}..{max(stds):.2f}] edge=[{min(edges):.2f}..{max(edges):.2f}] dL=[{min(dls):.1f}..{max(dls):.1f}]")

print("\n=== 2) BRIGHT LEAK BLOB CROPS FOR #3, #37, #141 ===")
edge_dir = ROOT / "reports" / "validation" / "pass13_checkerboard_edges"
for aid in [3, 37, 141]:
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
    dil5 = cv2.dilate(fg_fill, np.ones((11, 11), np.uint8), iterations=1) > 0
    near_fg_bg = (~(fg_fill > 0)) & dil5 & non_br
    bright_leak = near_fg_bg & (gray > max(t1 + 10.0, 220.0)) & (sat < 26.0)
    nb, lb, sb, _ = cv2.connectedComponentsWithStats(bright_leak.astype(np.uint8), connectivity=8)
    blobs = sorted([(int(sb[i, 4]), int(sb[i, 0]), int(sb[i, 1]), int(sb[i, 2]), int(sb[i, 3])) for i in range(1, nb) if sb[i, 4] >= 25], reverse=True)
    if blobs:
        area, bx, by, bw, bh = blobs[0]
        cx = max(0, min(w - 140, bx + bw // 2 - 70))
        cy = max(0, min(h - 140, by + bh // 2 - 70))
        ws = 140
        b = img[cy:cy+ws, cx:cx+ws]
        a_sub = rgba[cy:cy+ws, cx:cx+ws]
        af = a_sub[:, :, 3:4].astype(np.float32) / 255.0
        comp = np.clip(a_sub[:, :, :3].astype(np.float32) * af + 30.0 * (1.0 - af), 0, 255).astype(np.uint8)
        mov = b.copy()
        mov[bright_leak[cy:cy+ws, cx:cx+ws]] = (255, 0, 255)
        panel = np.hstack([cv2.resize(b, (ws*3, ws*3), interpolation=cv2.INTER_NEAREST),
                           cv2.resize(comp, (ws*3, ws*3), interpolation=cv2.INTER_NEAREST),
                           cv2.resize(mov, (ws*3, ws*3), interpolation=cv2.INTER_NEAREST)])
        cv2.putText(panel, f"ID #{aid} max bright_leak blob ({area}px @{bx},{by})", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
        cv2.imwrite(str(edge_dir / f"leak_id_{aid}_3x.png"), panel)
        print(f"  #{aid}: top 5 bright_leak blobs={blobs[:5]}")

print("\n=== 3) SPLITTER PROCESSOR CHILDREN & DISCARDED ON 9 SHEETS ===")
sp_proc = SplitterProcessor()
for aid in CHECKERBOARD_IDS + COLLECTION_IDS:
    cur_p = DEV55[aid].get("current_path") or rows[aid]["original_path"]
    if not Path(cur_p).exists():
        cur_p = rows[aid]["original_path"]
    asset_obj = dict(rows[aid])
    asset_obj["current_path"] = cur_p
    asset_obj["composition_type"] = "multiple_objects"
    # Read-only analyze without writing DB/crops if possible, or check analyze_composition + splitter_processor filters
    splitter = CollectionSplitterEngine()
    comp_type, regs, expl, method = splitter.analyze_composition(cur_p)
    img_c = cv2.imread(cur_p, cv2.IMREAD_UNCHANGED)
    h, w = img_c.shape[:2]
    # Check SplitterProcessor thresholds: min_area = 0.008 * img_area, min_side = 28px
    kept = []
    disc = []
    for r in regs:
        rw, rh = r["width"], r["height"]
        ar = (rw * rh) / (w * h)
        if rw < 28 or rh < 28 or ar < 0.008:
            disc.append((r["x"], r["y"], rw, rh, round(ar, 4)))
        else:
            kept.append((r["x"], r["y"], rw, rh, round(ar, 4)))
    bt = sum(1 for x, y, rw, rh, _ in kept if x <= 2 or y <= 2 or (x + rw) >= w - 2 or (y + rh) >= h - 2)
    print(f"  #{aid:3d}: kept={len(kept)} discarded={len(disc)} border_touch={bt} min_kept_area={min(k[4] for k in kept) if kept else 0:.4f} disc_list={disc[:4]}")

print("\n=== 4) BORDER-AWARE UI SIGNAL ACROSS DEV55 ===")
txt_eng = TextDetectionEngine()
for aid in DEV55_IDS:
    p = rows[aid]["original_path"]
    cur_p = DEV55[aid].get("current_path") or p
    img = cv2.imread(cur_p if Path(cur_p).exists() else p, cv2.IMREAD_UNCHANGED)
    h, w = img.shape[:2]
    bgr = img[:, :, :3]
    if img.shape[2] == 4:
        fg_bin = (img[:, :, 3] > 127).astype(np.uint8)
        bg_is_alpha = True
    else:
        bg_is_alpha = False
        # Median border pixel color -> Euclidean distance > 24 = foreground
        b_samples = np.concatenate([bgr[:6, :].reshape(-1, 3), bgr[-6:, :].reshape(-1, 3), bgr[:, :6].reshape(-1, 3), bgr[:, -6:].reshape(-1, 3)], axis=0)
        med_bg = np.median(b_samples, axis=0)
        dist = np.linalg.norm(bgr.astype(np.float32) - med_bg.astype(np.float32), axis=2)
        fg_bin = (dist > 24.0).astype(np.uint8)
    boxes, _, _, _ = txt_eng.detect_text(p)
    in_cnt, short_in, out_cnt, ui_style_in = 0, 0, 0, 0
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
            # Check low-variance rectangular panel interior behind/around text:
            patch = bgr[y1:y2, x1:x2]
            if float(np.std(patch)) < 75.0:
                ui_style_in += 1
        else:
            out_cnt += 1
    if in_cnt >= 3 or aid in CHECKERBOARD_IDS + COLLECTION_IDS:
        print(f"  #{aid:3d} alpha={int(bg_is_alpha)} ocr={len(boxes):2d} in={in_cnt:2d} short_in={short_in:2d} out={out_cnt:2d} fg_frac={fg_bin.mean():.2f}")
