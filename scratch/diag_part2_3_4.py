"""Fast targeted Pass 13 diagnostics for Sparkle gate tuning, Part 2 checkerboard edges, Part 3 children, Part 4 UI signals."""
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

CLEAN_BR_IDS = [1, 10, 11, 13, 15, 24, 46, 55, 88, 89, 95, 97, 108, 123, 124, 145]
MISSED_SPARKLE_IDS = [2, 3, 12, 37, 54, 141]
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

def refined_gate(patch_bgr, min_edge=3.0, min_nw_canon=0.08):
    gray = cv2.cvtColor(patch_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    ph, pw = gray.shape
    tpl_r = cv2.resize(eng._sparkle_tpl, (pw, ph), interpolation=cv2.INTER_AREA)
    yy, xx = np.mgrid[0:ph, 0:pw]
    star_core = tpl_r > 0.55
    star_full = tpl_r > 0.25
    notches = (~star_full) & (tpl_r < 0.05) & (np.abs(xx - pw / 2.0) < pw * 0.39) & (np.abs(yy - ph / 2.0) < ph * 0.39)
    patch_std = float(np.std(gray))
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    edge_energy = float(np.mean(np.hypot(gx, gy)[star_full]))
    core_vals = gray[star_core]
    notch_vals = gray[notches]
    dL_all = float(np.mean(core_vals) - np.mean(notch_vals))
    nw_c = core_vals < 248.0
    nw_n = notch_vals < 248.0
    dL_nw = float(np.mean(core_vals[nw_c]) - np.mean(notch_vals[nw_n])) if (np.any(nw_c) and np.any(nw_n)) else dL_all
    dark_core = float(np.mean(core_vals < 65.0))
    nw_core_frac = float(np.mean(nw_c))
    u_ncc = float(cv2.matchTemplate(gray, tpl_r, cv2.TM_CCOEFF_NORMED)[0, 0])
    if patch_std < 4.0:
        return False, 0.0, "low_std"
    if edge_energy < 4.0 and not (patch_std >= 12.0 and dL_all >= 12.0 and edge_energy >= min_edge):
        return False, 0.0, "flat_corner"
    if dL_all < 6.0 and dL_nw < 25.0:
        return False, 0.0, "no_pos_contrast"
    if dark_core > 0.12:
        return False, 0.0, "dark_ink"
    allow_clip = (
        (u_ncc >= 0.02 and nw_core_frac >= 0.15 and dL_nw >= 45.0 and dark_core <= 0.05)
        or (nw_core_frac >= 0.40 and dL_nw >= 45.0 and dark_core <= 0.05 and u_ncc >= -0.10)
    )
    if u_ncc < 0.05 and not allow_clip:
        return False, 0.0, "neg_u_ncc"
    m_ncc = float(compute_masked_ncc_map(gray, tpl_r, min_nonwhite_frac=min_nw_canon)[0, 0])
    if nw_core_frac < 0.14 and u_ncc < 0.22:
        return False, 0.0, "tiny_sliver"
    # Fix: when clipped silver/white corner (#12) passes u_ncc>=0.22 with low nw_core, m_ncc (at 252.5) must NOT be negative!
    nw252 = gray < 252.5
    if float(np.mean(nw252)) >= 0.08 and float(np.std(gray[nw252])) > 1e-4:
        g0 = gray[nw252] - np.mean(gray[nw252])
        t0 = tpl_r[nw252] - np.mean(tpl_r[nw252])
        m252 = float(np.sum(g0 * t0) / (np.linalg.norm(g0) * np.linalg.norm(t0) + 1e-8))
    else:
        m252 = m_ncc
    if edge_energy < 4.0 and m252 < 0.15:
        return False, 0.0, "low_m252_subtle"
    if nw_core_frac < 0.14:
        score = min(u_ncc, m252) if m252 > 0 else 0.0
        if score <= 0.0:
            return False, 0.0, "tiny_sliver_neg_m252"
    elif edge_energy < 4.0 and m_ncc < 0.10:
        score = m252
    else:
        score = m_ncc
    return True, round(score, 4), "pass"

print("=== 1B REFINED GATE DISTRIBUTIONS ===")
def summarize(vals, label):
    a = np.asarray(vals, dtype=np.float64)
    print(f"  {label} (N={len(a)}): min={a.min():.4f}, med={np.median(a):.4f}, P95={np.percentile(a, 95):.4f}, P99={np.percentile(a, 99):.4f}, max={a.max():.4f}")

clean_scores = []
for aid in CLEAN_BR_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    ok, sc, r = refined_gate(img[cy:cy+th0, cx:cx+tw0])
    clean_scores.append(sc if ok else 0.0)
summarize(clean_scores, "Refined gate 16 Clean BR (exact)")

nonbr_scores = []
nonbr_pos = []
for aid in DEV55_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    mx, my = 166 - tw0, 166 - th0
    for cname, (px, py) in [("TL", (mx, my)), ("TR", (w - 166, my)), ("BL", (mx, h - 166))]:
        ok, sc, r = refined_gate(img[py:py+th0, px:px+tw0])
        nonbr_scores.append(sc if ok else 0.0)
        if ok and sc > 0.10:
            nonbr_pos.append((sc, aid, cname, r))
summarize(nonbr_scores, "Refined gate 165 Non-BR")
for sc, aid, cname, r in sorted(nonbr_pos, reverse=True)[:8]:
    print(f"  non-BR>0.10: #{aid} {cname} sc={sc:.4f}")

print("Missed 6 refined scores:")
for aid in MISSED_SPARKLE_IDS:
    img = cv2.imread(rows[aid]["original_path"])
    h, w = img.shape[:2]
    cx, cy = w - 166, h - 166
    ok, sc, r = refined_gate(img[cy:cy+th0, cx:cx+tw0])
    # also +-6px max
    rx1, ry1 = max(0, cx - 6), max(0, cy - 6)
    rx2, ry2 = min(w, cx + tw0 + 6), min(h, cy + th0 + 6)
    best_sc, best_xy = (sc if ok else 0.0), (cx, cy)
    for yy in range(ry1, ry2 - th0 + 1, 2):
        for xx in range(rx1, rx2 - tw0 + 1, 2):
            ok2, sc2, _ = refined_gate(img[yy:yy+th0, xx:xx+tw0])
            if ok2 and sc2 > best_sc:
                best_sc, best_xy = sc2, (xx, yy)
    print(f"  #{aid}: exact=({ok}, {sc:.4f}, {r}) best+-6=({best_sc:.4f} at {best_xy})")

# Also check 10 clean non-white corner locations (clean TL of textured assets + #46 BR) for 10/20/30/40% opacity response
print("\n=== 1D PRE-DIAG ON 10 NON-WHITE CLEAN CORNERS ===")
STAMP10_NONWHITE = [(46, "BR"), (32, "TL"), (33, "TL"), (64, "TL"), (23, "TL"), (86, "TL"), (20, "TL"), (21, "TL"), (54, "TL"), (37, "TL")]
alpha_tpl = eng._sparkle_alpha if eng._sparkle_alpha is not None else _build_parametric_astroid_template(108)
alpha_norm = np.clip(alpha_tpl / float(np.max(alpha_tpl)), 0.0, 1.0)
for op in [0.10, 0.20, 0.30, 0.40]:
    scs = []
    fails = []
    for aid, cname in STAMP10_NONWHITE:
        img = cv2.imread(rows[aid]["original_path"]).copy()
        h, w = img.shape[:2]
        px, py = (w - 166, h - 166) if cname == "BR" else (166 - tw0, 166 - th0)
        a = (alpha_norm * op)[..., None]
        roi = img[py:py+th0, px:px+tw0].astype(np.float32)
        stamped = np.clip(roi * (1.0 - a) + 255.0 * a, 0, 255).astype(np.uint8)
        ok, sc, r = refined_gate(stamped)
        scs.append(sc if ok else 0.0)
        if not ok or sc < 0.20:
            fails.append((aid, cname, ok, sc, r))
    print(f"  opacity={int(op*100)}%: min={min(scs):.4f} med={np.median(scs):.4f} max={max(scs):.4f} low={fails}")

print("\n=== PART 2: CHECKERBOARD OBJECT-EDGE INCURSION (EXCLUDING BR SPARKLE BOX) ===")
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
    k3 = np.ones((7, 7), np.uint8)
    border_removed = (~(fg_fill > 0)) & (cv2.dilate(fg_fill, k3, iterations=1) > 0)
    # Exclude BR sparkle box (200x200) so sparkle doesn't confuse object-edge measurement
    non_br_mask = np.ones((h, w), dtype=bool)
    non_br_mask[h-200:, w-200:] = False
    off_tone_10 = border_removed & non_br_mask & (np.minimum(np.abs(gray - t0), np.abs(gray - t1)) > 10.0)
    bright_off_10 = off_tone_10 & (gray > t1 + 10.0)
    mid_bridge_10 = off_tone_10 & (gray > t0 + 10.0) & (gray < t1 - 10.0)
    dark_off_10 = off_tone_10 & (gray < t0 - 10.0)
    print(f"  #{aid:3d} (tones {t0:.0f},{t1:.0f}): border_rem={int((border_removed & non_br_mask).sum()):6d} off_tone>10={int(off_tone_10.sum()):5d} (bright>{t1+10:.0f}={int(bright_off_10.sum()):5d}, mid={int(mid_bridge_10.sum()):5d}, dark={int(dark_off_10.sum()):5d})")

    # Save 3x crop on actual densest light/metallic OBJECT edge (outside BR 200x200)
    fg_light_edge = (fg_fill > 0) & non_br_mask & (cv2.erode(fg_fill, np.ones((9, 9), np.uint8)) == 0) & (gray > 180) & (sat < 55)
    ws = 140
    if np.any(fg_light_edge):
        integral = cv2.integral(fg_light_edge.astype(np.uint8))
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
        mov[off_tone_10[cy:cy+ws, cx:cx+ws]] = (255, 0, 255)  # magenta = off-tone>10 removed near border
        panel = np.hstack([cv2.resize(b, (ws*3, ws*3), interpolation=cv2.INTER_NEAREST),
                           cv2.resize(comp, (ws*3, ws*3), interpolation=cv2.INTER_NEAREST),
                           cv2.resize(mov, (ws*3, ws*3), interpolation=cv2.INTER_NEAREST)])
        cv2.putText(panel, f"ID #{aid} OBJ light/metallic edge (green=fg border, magenta=off-tone removed)", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
        cv2.imwrite(str(edge_dir / f"obj_id_{aid}_edge_3x.png"), panel)

print("\n=== PART 3 & 4: CHECKERBOARD+COLLECTION CHILDREN & DEV55 UI SIGNALS ===")
txt_eng = TextDetectionEngine()
sp_proc = SplitterProcessor()

# Inspect UI signals across ALL DEV55 images using DB & clean images (using Pass 12 current_path outputs or checkerboard removal)
for aid in DEV55_IDS:
    p = rows[aid]["original_path"]
    # Also check cleaned path if exists in pass12 results
    cur_p = DEV55[aid].get("current_path") or p
    img = cv2.imread(cur_p if Path(cur_p).exists() else p)
    h, w = img.shape[:2]
    is_cb, hits, tones = detect_checkerboard_background(img)
    if img.shape[2] == 4:
        fg_bin = (img[:, :, 3] > 127).astype(np.uint8)
    elif is_cb:
        work_img, _ = remove_checkerboard_rgba(img, tones=tones)
        fg_bin = (work_img[:, :, 3] > 127).astype(np.uint8)
    else:
        gray_w = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        fg_bin = (gray_w < 244).astype(np.uint8)

    # Connected components / regions count
    # Also compute OCR text boxes inside dark/panel or opaque rectangular widgets
    res_ocr = txt_eng.detect_text(p)
    boxes = res_ocr[0]
    inside_ocr = 0
    short_inside = 0
    ui_panel_boxes = 0
    hsv = cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2HSV)
    dark_or_metal = ((hsv[:, :, 1] < 65) & (hsv[:, :, 2] >= 25) & (hsv[:, :, 2] <= 190)).astype(np.uint8)
    for b in boxes:
        bx, by, bw, bh = int(b.get("x", 0)), int(b.get("y", 0)), int(b.get("width", 0)), int(b.get("height", 0))
        if bw <= 0 or bh <= 0:
            continue
        pad = 12
        x1, y1 = max(0, bx - pad), max(0, by - pad)
        x2, y2 = min(w, bx + bw + pad), min(h, by + bh + pad)
        ring = fg_bin[y1:y2, x1:x2].copy()
        ring[by - y1:by + bh - y1, bx - x1:bx + bw - x1] = 0
        ring_area = max(1, ring.size - bw * bh)
        surround_fg = float(ring.sum()) / float(ring_area)
        txt = (b.get("text") or b.get("ocr_text") or "").strip()
        if surround_fg >= 0.70:
            inside_ocr += 1
            if len(txt) <= 24:
                short_inside += 1
            ring_dm = dark_or_metal[y1:y2, x1:x2].copy()
            ring_dm[by - y1:by + bh - y1, bx - x1:bx + bw - x1] = 0
            if float(ring_dm.sum()) / float(ring_area) >= 0.50:
                ui_panel_boxes += 1
    if inside_ocr >= 2 or aid in CHECKERBOARD_IDS + COLLECTION_IDS:
        print(f"  #{aid:3d} cat={rows[aid].get('category','?'):16s} comp={rows[aid].get('composition_type','?'):16s} cb={int(is_cb)} ocr={len(boxes):2d} in={inside_ocr:2d} short_in={short_inside:2d} ui_panel_in={ui_panel_boxes:2d} fg_frac={fg_bin.mean():.2f}")
