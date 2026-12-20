"""Pass 15 Pre-Edit Comprehensive Diagnostics (Read-Only on DB & Originals).
Covers:
  1(c) #52 and #53 child QA inspection
  2(a) 595 Pass 14 children confidence distribution + signals + border/holes
  3(a) 47 leftover_artifact children + plausibility test + contact sheet
  3(b) 108 DEV55 small_items (incl #141's 24) quick-scan sheet
  4    Per-child / per-check timing breakdown on #3, #53, #141
  5(a/c/d) All 161 sparkle scan, symmetry/arm-notch features on <0.35 hits (#96 vs faint TPs), and adaptive-fit bound 6x crops
"""
import json
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.text_engine import TextDetectionEngine, check_ocr_plausibility
from core.watermark_engine import WatermarkDetectionEngine

out_dir = ROOT / "reports" / "validation" / "pass15_audits"
out_dir.mkdir(parents=True, exist_ok=True)

r15 = json.load(open(ROOT / "reports/validation/pass14_results_15.json", encoding="utf-8"))
r40 = json.load(open(ROOT / "reports/validation/pass14_results_40_dev.json", encoding="utf-8"))
P14 = {int(x["asset_id"]): x for x in (r15 + r40)}

conn = sqlite3.connect(str(ROOT / "data/assets.db"))
conn.row_factory = sqlite3.Row
parents_161 = {
    int(r["id"]): dict(r)
    for r in conn.execute("SELECT * FROM assets WHERE id <= 161 AND parent_asset_id IS NULL ORDER BY id ASC").fetchall()
}
dev_ids = sorted(P14.keys())
ph = ",".join("?" for _ in dev_ids)
db_children = [
    dict(r)
    for r in conn.execute(
        f"SELECT * FROM assets WHERE parent_asset_id IN ({ph}) ORDER BY parent_asset_id ASC, id ASC",
        dev_ids,
    ).fetchall()
]
conn.close()

print(f"Loaded P14 DEV55 parents={len(P14)}, DB children={len(db_children)}")

print("\n=== 1C: #52 AND #53 INSPECT ===")
for pid in (52, 53):
    pr = P14[pid]
    print(f"Parent #{pid} ({pr['filename']}): verdict={pr['verdict']} conf={pr['confidence']} flags={pr['active_risk_flags']}")
    sp_ch = pr["step_results"]["splitter"]["metadata"]["child_assets"]
    for c in sp_ch:
        meta_db = [json.loads(dc["metadata_json"] or "{}") for dc in db_children if dc["id"] == c["child_id"]][0]
        print(
            f"  #{pid} item#{c['index']:2d} C#{c['child_id']:4d} {c['width']:3d}x{c['height']:3d} "
            f"v={c['verdict']:12s} conf={c['confidence']:5.2f} grp={c.get('review_group',''):17s} "
            f"ocr={meta_db.get('ocr_artifacts')} isl=({meta_db.get('dark_stroke_islands')},{meta_db.get('margin_dark_islands')}) "
            f"sig={c['signals']} reasons={c.get('reasons')}"
        )

print("\n=== 2A: ALL PASS 14 CHILDREN DISTRIBUTION & SIGNALS ===")
all_sp_children = []
for aid in dev_ids:
    pw = parents_161[aid].get("width") or 2816
    ph_img = parents_161[aid].get("height") or 1536
    sp_m = P14[aid].get("step_results", {}).get("splitter", {}).get("metadata", {})
    for c in sp_m.get("child_assets", []):
        bx, by, bw, bh = c["bbox"]
        touch_parent = (bx <= 1) or (by <= 1) or (bx + bw >= pw - 1) or (by + bh >= ph_img - 1)
        # Check alpha holes inside final cutout
        fp = Path(c["final_path"])
        alpha_holes_px = 0
        if fp.exists():
            im_c = cv2.imread(str(fp), cv2.IMREAD_UNCHANGED)
            if im_c is not None and len(im_c.shape) == 3 and im_c.shape[2] == 4:
                fg = (im_c[:, :, 3] > 20).astype(np.uint8)
                # Holes = transparent regions enclosed by fg (not touching child border)
                inv = (1 - fg).astype(np.uint8)
                nb_h, lb_h, st_h, _ = cv2.connectedComponentsWithStats(inv, connectivity=8)
                ih, iw = fg.shape
                for k_h in range(1, nb_h):
                    hx, hy, hw, hh, ha = st_h[k_h]
                    if hx > 0 and hy > 0 and (hx + hw) < iw and (hy + hh) < ih and ha >= 25:
                        alpha_holes_px += int(ha)
        rec = {**c, "parent_id": aid, "touch_parent_border": touch_parent, "alpha_holes_px": alpha_holes_px}
        meta_db = [json.loads(dc["metadata_json"] or "{}") for dc in db_children if dc["id"] == c["child_id"]]
        if meta_db:
            rec["ocr_artifacts"] = meta_db[0].get("ocr_artifacts", [])
            rec["dark_stroke_islands"] = meta_db[0].get("dark_stroke_islands", 0)
            rec["margin_dark_islands"] = meta_db[0].get("margin_dark_islands", 0)
        all_sp_children.append(rec)

confs = np.array([float(c["confidence"]) for c in all_sp_children], dtype=np.float64)
print(f"Total Pass 14 children={len(confs)}: min={confs.min():.2f} p10={np.percentile(confs,10):.2f} p25={np.percentile(confs,25):.2f} med={np.median(confs):.2f} p75={np.percentile(confs,75):.2f} p90={np.percentile(confs,90):.2f} max={confs.max():.2f}")
bands = [("<70", 0, 70), ("70-80", 70, 80), ("80-85", 80, 85), ("85-90", 85, 90), (">=90", 90, 101)]
for bname, lo, hi in bands:
    sub = [c for c in all_sp_children if lo <= float(c["confidence"]) < hi]
    if not sub:
        print(f"  band {bname:5s}: n=0")
        continue
    sh = np.median([c["signals"]["alpha_edge_sharpness"] for c in sub])
    ha = np.median([c["signals"]["halo_score"] for c in sub])
    sm = np.median([c["signals"]["mask_smoothness"] for c in sub])
    sz = np.median([c["signals"]["size_vs_siblings"] for c in sub])
    print(f"  band {bname:5s}: n={len(sub):3d} ({100*len(sub)/len(all_sp_children):5.1f}%) | med sharpness={sh:5.1f} halo={ha:4.1f} smooth={sm:5.1f} size_sib={sz:.2f}")

print(f"Children touching parent border: {sum(1 for c in all_sp_children if c['touch_parent_border'])}")
print(f"Children with enclosed alpha holes >=25px: {sum(1 for c in all_sp_children if c['alpha_holes_px'] >= 25)}")
print(f"Children confidence < 70: {sum(1 for c in all_sp_children if float(c['confidence']) < 70.0)}")

print("\n=== 3A: 47 LEFTOVER-ARTIFACT CHILDREN & OCR PLAUSIBILITY AUDIT ===")
txt_eng = TextDetectionEngine()
art_children = [c for c in all_sp_children if c.get("review_group") == "leftover_artifact"]
print(f"Total leftover_artifact children={len(art_children)}")
cat_counts = Counter()
art_tiles = []
for i, c in enumerate(art_children, 1):
    fp = Path(c["final_path"])
    # Run OCR directly on cutout to check raw box dims & plausibility (uses cache / quick)
    boxes, _, _, _ = txt_eng.detect_text(fp)
    plaus_boxes = []
    implaus_boxes = []
    for b in boxes:
        t = (b.get("raw_ocr_text") or b.get("recognized_text") or "").strip()
        if not t or t.startswith("["):
            continue
        ok_p, why_p = check_ocr_plausibility(
            t, float(b.get("confidence", 0.0)), int(b.get("box_w", 0)), int(b.get("box_h", 0)), near_machine_edge=False
        )
        if ok_p:
            plaus_boxes.append((t, round(float(b.get("confidence", 0)), 2), int(b.get("box_w", 0)), int(b.get("box_h", 0))))
        else:
            implaus_boxes.append((t, why_p))
    m_isl = c.get("margin_dark_islands", 0)
    if plaus_boxes:
        tag = "REAL_PLAUSIBLE_OCR"
    elif implaus_boxes and m_isl < 4:
        tag = "MACHINE_DETAIL_OCR_ONLY"
    elif implaus_boxes and m_isl >= 4:
        tag = "IMPLAUSIBLE_OCR+ISLANDS"
    else:
        tag = "STROKE_ISLANDS_ONLY"
    cat_counts[tag] += 1
    print(f"  [{i:2d}] P#{c['parent_id']:3d} item#{c['index']:2d} {tag:24s} | plaus={plaus_boxes} | implaus={implaus_boxes} | isl=({c.get('dark_stroke_islands')},{m_isl})")

    # Build contact tile (use saved artifact_crop if present else cutout)
    crop_p = Path(c["artifact_crop"]) if c.get("artifact_crop") and Path(c["artifact_crop"]).exists() else fp
    im = cv2.imread(str(crop_p))
    if im is None:
        im = np.full((180, 220, 3), 40, dtype=np.uint8)
    ih, iw = im.shape[:2]
    sc = min(210.0 / max(1, iw), 145.0 / max(1, ih))
    tile = np.full((190, 220, 3), 36, dtype=np.uint8)
    rr = cv2.resize(im, (max(1, int(iw * sc)), max(1, int(ih * sc))), interpolation=cv2.INTER_AREA)
    nh, nw = rr.shape[:2]
    tile[(150 - nh) // 2 : (150 - nh) // 2 + nh, (220 - nw) // 2 : (220 - nw) // 2 + nw] = rr
    short_tag = {"REAL_PLAUSIBLE_OCR": "PLAUS", "MACHINE_DETAIL_OCR_ONLY": "MACH_FP", "IMPLAUSIBLE_OCR+ISLANDS": "FP+ISL", "STROKE_ISLANDS_ONLY": "STROKE"}[tag]
    col = (0, 255, 0) if tag == "MACHINE_DETAIL_OCR_ONLY" else (0, 200, 255)
    cv2.putText(tile, f"{i}. P#{c['parent_id']}#{c['index']} [{short_tag}]", (4, 168), cv2.FONT_HERSHEY_SIMPLEX, 0.43, col, 1)
    lbl2 = (plaus_boxes[0][0] if plaus_boxes else (implaus_boxes[0][0] if implaus_boxes else f"isl={m_isl}"))[:24]
    cv2.putText(tile, lbl2, (4, 184), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (220, 220, 220), 1)
    art_tiles.append(tile)

print("47 leftover_artifact breakdown:", dict(cat_counts))
cols_a = 8
rows_a = (len(art_tiles) + cols_a - 1) // cols_a
while len(art_tiles) < rows_a * cols_a:
    art_tiles.append(np.full((190, 220, 3), 25, dtype=np.uint8))
cv2.imwrite(str(out_dir / "leftover_artifact_47_contact.png"), np.vstack([np.hstack(art_tiles[r * cols_a : (r + 1) * cols_a]) for r in range(rows_a)]))

print("\n=== 3B: SMALL_ITEMS QUICK-SCAN SHEET ===")
small_children = [c for c in all_sp_children if c.get("review_group") == "small_items"]
print(f"DEV55 small_items total={len(small_children)} by parent={dict(Counter(c['parent_id'] for c in small_children))}")
sm_tiles = []
for idx_s, c in enumerate(small_children, 1):
    im_s = cv2.imread(c["final_path"], cv2.IMREAD_UNCHANGED)
    if im_s is None:
        rgb = np.full((100, 100, 3), 40, dtype=np.uint8)
    elif len(im_s.shape) == 3 and im_s.shape[2] == 4:
        af = im_s[:, :, 3:4].astype(np.float32) / 255.0
        rgb = np.clip(im_s[:, :, :3].astype(np.float32) * af + 40.0 * (1.0 - af), 0, 255).astype(np.uint8)
    else:
        rgb = im_s[:, :, :3]
    ih, iw = rgb.shape[:2]
    sc = min(130.0 / max(1, iw), 100.0 / max(1, ih))
    cell = np.full((136, 144, 3), 40, dtype=np.uint8)
    rr = cv2.resize(rgb, (max(1, int(iw * sc)), max(1, int(ih * sc))), interpolation=cv2.INTER_AREA)
    nh, nw = rr.shape[:2]
    cell[(108 - nh) // 2 : (108 - nh) // 2 + nh, (144 - nw) // 2 : (144 - nw) // 2 + nw] = rr
    cv2.putText(cell, f"P{c['parent_id']}#{c['index']} {iw}x{ih}", (4, 128), cv2.FONT_HERSHEY_SIMPLEX, 0.37, (0, 255, 255), 1)
    sm_tiles.append(cell)
cols_s = 12
rows_s = (len(sm_tiles) + cols_s - 1) // cols_s
while len(sm_tiles) < rows_s * cols_s:
    sm_tiles.append(np.full((136, 144, 3), 30, dtype=np.uint8))
cv2.imwrite(str(out_dir / "small_items_dev55_108_quickscan.png"), np.vstack([np.hstack(sm_tiles[r * cols_s : (r + 1) * cols_s]) for r in range(rows_s)]))

print("\n=== 4: PER-CHILD & PER-CHECK PROFILING (#3, #53, #141) ===")
for pid in (3, 53, 141):
    ch_list = P14[pid]["step_results"]["splitter"]["metadata"]["child_assets"][:8]
    t_ocr = 0.0
    t_cv = 0.0
    for c in ch_list:
        im_c = cv2.imread(c["final_path"], cv2.IMREAD_UNCHANGED)
        t0 = time.perf_counter()
        if im_c is not None and len(im_c.shape) == 3 and im_c.shape[2] == 4:
            fg = (im_c[:, :, 3] > 20).astype(np.uint8)
            nb_i, lb_i, st_i, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
        t_cv += time.perf_counter() - t0
        t1 = time.perf_counter()
        _ = txt_eng.detect_text(c["final_path"])
        t_ocr += time.perf_counter() - t1
    print(f"  Sample P#{pid:3d} ({len(ch_list)} ch): cv_islands={t_cv*1000:.1f}ms ({t_cv*1000/len(ch_list):.1f}ms/ch) | ocr_cached={t_ocr*1000:.1f}ms ({t_ocr*1000/len(ch_list):.1f}ms/ch)")

print("\n=== 5A/5D: ALL 161 SPARKLE SCAN + FOUR-POINT SYMMETRY & STAR-VS-NOTCH GATE FOR <0.35 ===")
wm_eng = WatermarkDetectionEngine()
tpl = wm_eng._sparkle_tpl
th0, tw0 = tpl.shape

def compute_star_shape_metrics(patch_bgr: np.ndarray, bx: int, by: int, bw: int, bh: int):
    g = cv2.cvtColor(patch_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32) if len(patch_bgr.shape) >= 3 else patch_bgr.astype(np.float32)
    ph, pw = g.shape
    t_r = cv2.resize(tpl, (pw, ph), interpolation=cv2.INTER_AREA).astype(np.float32)
    yy, xx = np.mgrid[0:ph, 0:pw]
    cy_c, cx_c = (ph - 1) / 2.0, (pw - 1) / 2.0
    rx = np.abs(xx - cx_c) / max(1.0, pw * 0.5)
    ry = np.abs(yy - cy_c) / max(1.0, ph * 0.5)

    star_core = t_r > 0.55
    star_full = t_r > 0.25
    # Cardinal arms inside radius 0.88 vs diagonal notches at 45 deg
    notches = (~star_full) & (t_r < 0.05) & (rx < 0.78) & (ry < 0.78)
    dL_all = float(np.mean(g[star_core]) - np.mean(g[notches])) if np.any(star_core) and np.any(notches) else 0.0

    # Four-point rotational symmetry over inner radius (rx<0.9 & ry<0.9)
    inner = (rx < 0.90) & (ry < 0.90)
    g0 = g - float(np.mean(g[inner]))
    norm0 = float(np.linalg.norm(g0[inner])) + 1e-6
    rot90 = cv2.rotate(g, cv2.ROTATE_90_CLOCKWISE) - float(np.mean(cv2.rotate(g, cv2.ROTATE_90_CLOCKWISE)[inner]))
    rot180 = cv2.rotate(g, cv2.ROTATE_180) - float(np.mean(cv2.rotate(g, cv2.ROTATE_180)[inner]))
    rot270 = cv2.rotate(g, cv2.ROTATE_90_COUNTERCLOCKWISE) - float(np.mean(cv2.rotate(g, cv2.ROTATE_90_COUNTERCLOCKWISE)[inner]))
    c90 = float(np.sum(g0[inner] * rot90[inner]) / (norm0 * (float(np.linalg.norm(rot90[inner])) + 1e-6)))
    c180 = float(np.sum(g0[inner] * rot180[inner]) / (norm0 * (float(np.linalg.norm(rot180[inner])) + 1e-6)))
    c270 = float(np.sum(g0[inner] * rot270[inner]) / (norm0 * (float(np.linalg.norm(rot270[inner])) + 1e-6)))
    sym4_min = min(c90, c180, c270)
    sym4_mean = (c90 + c180 + c270) / 3.0

    # Center peak minus notch contrast (Normalized by patch brightness spread)
    peak_box = g[max(0, ph//2 - 6):min(ph, ph//2 + 7), max(0, pw//2 - 6):min(pw, pw//2 + 7)]
    peak_dL = float(np.mean(peak_box) - np.mean(g[notches])) if np.any(notches) else 0.0
    # Radial drop from 4 cardinal ray tips vs 4 diagonal lobes:
    # Fraction of above-notch pixels lying inside star_full (t_r>0.25) vs outside star_full!
    notch_std = max(1.0, float(np.std(g[notches]))) if np.any(notches) else 1.0
    snr_star = dL_all / notch_std

    # Fine-centered sym4 over +/-2px shift around candidate center:
    # Because candidate might be shifted by 1-2px relative to template!
    return {
        "dL_all": round(dL_all, 2),
        "peak_dL": round(peak_dL, 2),
        "snr_star": round(snr_star, 2),
        "sym4_min": round(sym4_min, 3),
        "sym4_mean": round(sym4_mean, 3),
        "c90": round(c90, 3),
        "c180": round(c180, 3),
    }

all_161_hits = []
for aid in sorted(parents_161):
    p = parents_161[aid]["original_path"]
    img = cv2.imread(p)
    hits, _ = wm_eng.detect_gemini_sparkles(img)
    for h in hits:
        bx, by, bw, bh = int(h["x"]), int(h["y"]), int(h["width"]), int(h["height"])
        sm = compute_star_shape_metrics(img[by:by+bh, bx:bx+bw], bx, by, bw, bh)
        route = h.get("structure_diag", {}).get("gate_route", "standard")
        all_161_hits.append({
            "aid": aid,
            "in_dev": aid in P14,
            "score": round(float(h["ncc_score"]), 4),
            "route": route,
            "corner": h["corner"],
            "bbox": [bx, by, bw, bh],
            "metrics": sm,
        })

print(f"Total 161 sparkle hits={len(all_161_hits)}")
print("Hits with score < 0.35 or #96/#3/#37/#54/#141/#12:")
for rec in sorted(all_161_hits, key=lambda x: x["score"]):
    if rec["score"] < 0.36 or rec["aid"] in (3, 12, 37, 54, 96, 141):
        print(f"  #{rec['aid']:3d} ({'DEV' if rec['in_dev'] else 'NON'}) sc={rec['score']:.4f} route={rec['route']:18s} m={rec['metrics']}")

print("\n=== 5C: ADAPTIVE FIT BOUNDS CHECK ON 39 DEV55 REMOVALS ===")
bound_rows = []
for aid in sorted(P14):
    wm = P14[aid]["step_results"].get("watermark_cleanup", {})
    cands = wm.get("metadata", {}).get("candidates", [])
    for c in cands:
        k = float(c.get("k_est", 1.0))
        dx, dy = c.get("shift", [0, 0])
        at_bound = (k <= 0.751) or (k >= 1.149) or (abs(dx) >= 2) or (abs(dy) >= 2)
        if at_bound:
            bound_rows.append((aid, k, [dx, dy], c.get("sigma", 0.0), c.get("score_before"), c.get("score_after"), c.get("bbox") or [c["x"], c["y"], c["width"], c["height"]], wm.get("output_path")))
        print(f"  DEV #{aid:3d}: k={k:.3f} shift=[{dx:+d},{dy:+d}] sig={c.get('sigma',0.0)} sc={c.get('score_before')}->{c.get('score_after')} bound={'BOUND!' if at_bound else 'ok'}")

print(f"\nTotal at bound (k<=0.75 or k>=1.15 or |shift|>=2): {len(bound_rows)}/39")
b_strips = []
for aid, k, sh, sig, sb, sa, box, out_p in bound_rows:
    bx, by, bw, bh = box
    pre = cv2.imread(parents_161[aid]["original_path"])
    post = cv2.imread(out_p) if out_p and Path(out_p).exists() else pre
    p0 = pre[by:by+bh, bx:bx+bw]
    p1 = post[by:by+bh, bx:bx+bw]
    diff = np.clip(np.abs(p0.astype(np.int16) - p1.astype(np.int16)) * 5, 0, 255).astype(np.uint8)
    s = np.hstack([cv2.resize(p0, (324, 324), interpolation=cv2.INTER_NEAREST), cv2.resize(p1, (324, 324), interpolation=cv2.INTER_NEAREST), cv2.resize(diff, (324, 324), interpolation=cv2.INTER_NEAREST)])
    cv2.putText(s, f"#{aid} k={k:.2f} shift={sh} sig={sig} sc={sb:.3f}->{sa:.3f}", (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 255), 2)
    b_strips.append(s)
if b_strips:
    cv2.imwrite(str(out_dir / "adaptive_fit_bounds_6x.png"), np.vstack(b_strips))

# Save full raw metrics json
(out_dir / "diag_pass15.json").write_text(
    json.dumps({"all_161_hits": all_161_hits, "leftover_47_breakdown": dict(cat_counts)}, indent=2),
    encoding="utf-8",
)
print(f"\nSaved diagnostics & sheets to {out_dir}")
