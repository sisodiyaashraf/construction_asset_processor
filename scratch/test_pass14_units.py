"""Pass 14 Unit Tests: 1(b/c) Clean-20 False-Positive & Inverse-Star Safety, 1(e) Perturbed Sparkle Recall, 2b Order Independence on #37."""
import json
import sqlite3
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import (
    WatermarkDetectionEngine,
    MAX_INVERSE_STAR_UNMASKED_NCC,
    MAX_INVERSE_STAR_MASKED_NCC,
    MIN_SIGNED_POST_UNMASKED_NCC,
    MIN_SIGNED_POST_MASKED_NCC,
)
from core.transparency_engine import (
    detect_checkerboard_background,
    remove_checkerboard_rgba,
    assess_checkerboard_edge_safety,
)

eng = WatermarkDetectionEngine()
tpl = eng._sparkle_tpl
alpha_tpl = eng._sparkle_alpha
th0, tw0 = tpl.shape

conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
rows_161 = {
    r["id"]: dict(r)
    for r in conn.execute("SELECT * FROM assets WHERE id <= 161 AND parent_asset_id IS NULL").fetchall()
}
conn.close()

CLEAN_BR_16 = [1, 10, 11, 13, 15, 24, 46, 55, 88, 89, 95, 97, 108, 123, 124, 145]
CLEAN_EXTRA_4 = [(32, "Bottom-Left"), (120, "Top-Right"), (133, "Top-Left"), (136, "Bottom-Left")]


def get_canon_box(w: int, h: int, cname: str):
    mx, my = 166 - tw0, 166 - th0
    if cname == "Bottom-Right":
        return w - 166, h - 166
    if cname == "Bottom-Left":
        return mx, h - 166
    if cname == "Top-Right":
        return w - 166, my
    if cname == "Top-Left":
        return mx, my
    raise ValueError(cname)


def check_guard(sc: dict) -> bool:
    return (
        sc["inverse_star_u_post"] > MAX_INVERSE_STAR_UNMASKED_NCC
        or sc["inverse_star_m_post"] > MAX_INVERSE_STAR_MASKED_NCC
        or sc["signed_u_post"] < MIN_SIGNED_POST_UNMASKED_NCC
        or sc["signed_m_post"] < MIN_SIGNED_POST_MASKED_NCC
    )


print("=" * 72)
print("TEST 1 (1B/1C): 20 CLEAN CORNERS - FIXED(k=1) vs PRODUCTION adaptive_fit=True")
print("=" * 72)
clean20 = [(aid, "Bottom-Right") for aid in CLEAN_BR_16] + CLEAN_EXTRA_4
rows_fixed, rows_adapt = [], []

for aid, cname in clean20:
    img = cv2.imread(rows_161[aid]["original_path"])
    h, w = img.shape[:2]
    bx, by = get_canon_box(w, h, cname)

    # Variant A: fixed k=1.0 (uncalibrated removal simulation)
    cf, _, _ = eng.reverse_alpha_with_ring_cleanup(img, bx, by, tw0, th0, run_ring_cleanup=True, adaptive_fit=False)
    df = np.abs(cf[by:by+th0, bx:bx+tw0].astype(np.float32) - img[by:by+th0, bx:bx+tw0].astype(np.float32))
    sf = eng.compute_signed_sparkle_scores(img, cf, bx, by, tw0, th0)
    rev_f = check_guard(sf)
    rows_fixed.append((aid, cname, float(np.max(df)), float(np.mean(df)), sf, rev_f))

    # Variant B: production adaptive_fit=True
    ca, _, fit_diag = eng.reverse_alpha_with_ring_cleanup(img, bx, by, tw0, th0, run_ring_cleanup=True, adaptive_fit=True)
    da = np.abs(ca[by:by+th0, bx:bx+tw0].astype(np.float32) - img[by:by+th0, bx:bx+tw0].astype(np.float32))
    sa = eng.compute_signed_sparkle_scores(img, ca, bx, by, tw0, th0)
    rev_a = check_guard(sa)
    rows_adapt.append((
        aid, cname, float(np.max(da)), float(np.mean(da)), sa, rev_a, fit_diag,
        img[by:by+th0, bx:bx+tw0], ca[by:by+th0, bx:bx+tw0],
    ))
    print(
        f"  #{aid:3d} ({cname:12s}) | FIXED max={np.max(df):5.1f} mean={np.mean(df):5.2f} inv_u={sf['inverse_star_u_post']:+.4f} inv_m={sf['inverse_star_m_post']:+.4f} rev={str(rev_f):5s}"
        f" || ADAPT k={fit_diag['k_est']:.2f} max={np.max(da):5.1f} mean={np.mean(da):5.2f} inv_u={sa['inverse_star_u_post']:+.4f} inv_m={sa['inverse_star_m_post']:+.4f} u_post={sa['signed_u_post']:+.4f} m_post={sa['signed_m_post']:+.4f} rev={str(rev_a):5s}"
    )

print(f"\nFIXED reverts: {sum(1 for r in rows_fixed if r[5])}/20 | ADAPT reverts: {sum(1 for r in rows_adapt if r[5])}/20")

# Save 6x crops of 5 worst under production adaptive_fit=True
worst5 = sorted(rows_adapt, key=lambda r: (max(r[4]["inverse_star_u_post"], r[4]["inverse_star_m_post"]), r[3]), reverse=True)[:5]
vis_rows = []
for aid, cname, maxd, meand, sa, rev_a, fit_diag, pre_p, post_p in worst5:
    b6 = cv2.resize(pre_p, (tw0 * 6, th0 * 6), interpolation=cv2.INTER_NEAREST)
    a6 = cv2.resize(post_p, (tw0 * 6, th0 * 6), interpolation=cv2.INTER_NEAREST)
    d6 = cv2.resize(
        np.clip(np.abs(pre_p.astype(np.int16) - post_p.astype(np.int16)) * 6, 0, 255).astype(np.uint8),
        (tw0 * 6, th0 * 6),
        interpolation=cv2.INTER_NEAREST,
    )
    strip = np.hstack([b6, a6, d6])
    cv2.putText(
        strip,
        f"Adapt #{aid} {cname} k={fit_diag['k_est']:.2f} max={maxd:.0f} mean={meand:.2f} inv_u={sa['inverse_star_u_post']:+.3f} inv_m={sa['inverse_star_m_post']:+.3f} rev={rev_a}",
        (8, 28),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.58,
        (0, 255, 255),
        2,
    )
    vis_rows.append(strip)
out_fp = ROOT / "reports/validation/pass14_sparkle_safety/fp_20_worst5_adaptive_6x.png"
cv2.imwrite(str(out_fp), np.vstack(vis_rows))
print(f"Saved adaptive worst-5 6x strip -> {out_fp}")


print("\n" + "=" * 72)
print("TEST 2 (1E): INDEPENDENT RECALL TEST (10 NON-WHITE CLEAN CORNERS x 10/20/30/40%, BLUR + +-15% + 1-2px SHIFT)")
print("=" * 72)
CLEAN10_SMOOTH = [
    (120, 0), (133, -1), (32, 1), (136, 1), (137, 0),
    (135, -1), (126, 1), (122, 0), (116, 0), (31, 0),
]
SEED_23 = {83, 92, 93, 110, 129, 140, 148}
assert not (SEED_23 & {aid for aid, _ in CLEAN10_SMOOTH}), "Seed 23 overlap!"

rng = np.random.default_rng(1401)
alpha_norm = np.clip(alpha_tpl / float(max(1e-6, np.max(alpha_tpl))), 0.0, 1.0)
blurred_alpha = cv2.GaussianBlur(alpha_norm, (3, 3), 0.9)
shift_choices = [(-2, -1), (-1, 2), (1, -2), (2, 1), (-1, -1), (1, 2), (-2, 1), (2, -1), (1, 1), (-1, 1)]

summary_1e = {}
for op_pct in (10, 20, 30, 40):
    op_base = op_pct / 100.0
    det_cnt = 0
    rem_cnt = 0
    miss_cnt = 0
    rev_cnt = 0
    inv_u_list, inv_m_list, max_d_list, mean_d_list = [], [], [], []
    per_img_logs = []
    for i, (aid, fl) in enumerate(CLEAN10_SMOOTH):
        clean_img = cv2.flip(cv2.imread(rows_161[aid]["original_path"]), fl)
        h, w = clean_img.shape[:2]
        cx0, cy0 = w - 166, h - 166
        dx, dy = shift_choices[(i + op_pct) % len(shift_choices)]
        scale = float(rng.uniform(0.85, 1.15))
        a_pert = np.clip(blurred_alpha * op_base * scale, 0.0, 0.98)

        stamped = clean_img.copy()
        sx, sy = cx0 + dx, cy0 + dy
        roi = stamped[sy:sy+th0, sx:sx+tw0].astype(np.float32)
        a3 = a_pert[:, :, None]
        roi_st = roi * (1.0 - a3) + 255.0 * a3
        stamped[sy:sy+th0, sx:sx+tw0] = np.clip(roi_st, 0, 255).astype(np.uint8)

        hits, _ = eng.detect_gemini_sparkles(stamped)
        if not hits:
            miss_cnt += 1
            per_img_logs.append(f"#{aid}:MISS(no_hit)")
            continue
        det_cnt += 1
        h0 = max(hits, key=lambda x: x["ncc_score"])
        hx, hy, hw, hh = int(h0["x"]), int(h0["y"]), int(h0["width"]), int(h0["height"])
        cleaned, did_rev, fit_d = eng.reverse_alpha_with_ring_cleanup(
            stamped, hx, hy, hw, hh, run_ring_cleanup=True, adaptive_fit=True
        )
        sc = eng.compute_signed_sparkle_scores(stamped, cleaned, hx, hy, hw, hh)
        reverted = check_guard(sc)
        if reverted:
            rev_cnt += 1
            miss_cnt += 1
            per_img_logs.append(f"#{aid}:REVERT(u={sc['signed_u_post']:+.3f},m={sc['signed_m_post']:+.3f},iu={sc['inverse_star_u_post']:+.3f},im={sc['inverse_star_m_post']:+.3f})")
        else:
            rem_cnt += 1
            rem_diff = np.abs(cleaned[sy:sy+th0, sx:sx+tw0].astype(np.float32) - clean_img[sy:sy+th0, sx:sx+tw0].astype(np.float32))
            max_d_list.append(float(np.max(rem_diff)))
            mean_d_list.append(float(np.mean(rem_diff)))
            inv_u_list.append(sc["inverse_star_u_post"])
            inv_m_list.append(sc["inverse_star_m_post"])
            per_img_logs.append(f"#{aid}:OK(sc={h0['ncc_score']:.3f}->m={sc['signed_m_post']:+.3f},iu={sc['inverse_star_u_post']:+.3f})")

    summary_1e[str(op_pct)] = {
        "n": len(CLEAN10_SMOOTH),
        "detected": det_cnt,
        "removed": rem_cnt,
        "reverted": rev_cnt,
        "missed": miss_cnt,
        "max_inv_u": round(max(inv_u_list) if inv_u_list else 0.0, 4),
        "max_inv_m": round(max(inv_m_list) if inv_m_list else 0.0, 4),
        "mean_rem_diff_vs_clean": round(float(np.mean(mean_d_list)) if mean_d_list else 0.0, 2),
        "max_rem_diff_vs_clean": round(max(max_d_list) if max_d_list else 0.0, 2),
    }
    print(f"  {op_pct:2d}% opacity: detected={det_cnt}/10 removed={rem_cnt}/10 reverted={rev_cnt}/10 missed={miss_cnt}/10 | max_inv_u={summary_1e[str(op_pct)]['max_inv_u']:+.4f} max_inv_m={summary_1e[str(op_pct)]['max_inv_m']:+.4f} | mean_err={summary_1e[str(op_pct)]['mean_rem_diff_vs_clean']:.2f} max_err={summary_1e[str(op_pct)]['max_rem_diff_vs_clean']:.1f}")
    if miss_cnt or rev_cnt:
        print("    details:", ", ".join(per_img_logs))


print("\n" + "=" * 72)
print("TEST 3 (2B-ORDER): #37 CHECKERBOARD + SPARKLE ORDER INDEPENDENCE")
print("=" * 72)
img37 = cv2.imread(rows_161[37]["original_path"], cv2.IMREAD_UNCHANGED)
bgr37 = img37[:, :, :3]
is_cb_raw, cb_hits_raw, cb_tones_raw = detect_checkerboard_background(bgr37)

# Order A: sparkle first -> checkerboard
hits37_a, _ = eng.detect_gemini_sparkles(bgr37)
if hits37_a:
    h0 = hits37_a[0]
    cleaned_a, _, _ = eng.reverse_alpha_with_ring_cleanup(bgr37, h0["x"], h0["y"], h0["width"], h0["height"], run_ring_cleanup=True, adaptive_fit=True)
    sc_a = eng.compute_signed_sparkle_scores(bgr37, cleaned_a, h0["x"], h0["y"], h0["width"], h0["height"])
else:
    cleaned_a = bgr37.copy()
    sc_a = {}
is_cb_a, cb_hits_a, cb_tones_a = detect_checkerboard_background(cleaned_a)
rgba_a, bg_mask_a = remove_checkerboard_rgba(cleaned_a)
guard_diag_a = assess_checkerboard_edge_safety(cleaned_a, rgba_a, tones=cb_tones_a)
guard_a = bool(guard_diag_a.get("unsafe", guard_diag_a.get("guard_triggered", False)))
leak_bezel_a = int(np.sum(rgba_a[1100:1500, 2300:2750, 3] == 0))

# Order B: checkerboard first -> sparkle on RGB then keep alpha
rgba_b0, bg_mask_b = remove_checkerboard_rgba(bgr37)
guard_diag_b = assess_checkerboard_edge_safety(bgr37, rgba_b0, tones=cb_tones_raw)
guard_b = bool(guard_diag_b.get("unsafe", guard_diag_b.get("guard_triggered", False)))
leak_bezel_b = int(np.sum(rgba_b0[1100:1500, 2300:2750, 3] == 0))
hits37_b, _ = eng.detect_gemini_sparkles(rgba_b0[:, :, :3])

print(f"  Order A (sparkle -> cb): sparkle_hit={len(hits37_a)} score={hits37_a[0]['ncc_score'] if hits37_a else 0:.4f} post_m={sc_a.get('signed_m_post', 0):+.4f} inv_u={sc_a.get('inverse_star_u_post', 0):+.4f} | is_cb={is_cb_a} cb_bg_px={int(np.sum(bg_mask_a > 0))} guard_unsafe={guard_a} bezel_trans_px={leak_bezel_a} guard_diag={guard_diag_a}")
print(f"  Order B (cb -> sparkle): is_cb={is_cb_raw} cb_bg_px={int(np.sum(bg_mask_b > 0))} guard_unsafe={guard_b} bezel_trans_px={leak_bezel_b} guard_diag={guard_diag_b} | post_cb_sparkle_hit={len(hits37_b)}")
print(f"  Order-independent match: guard_a==guard_b ({guard_a == guard_b}), bezel_diff={abs(leak_bezel_a - leak_bezel_b)}")
