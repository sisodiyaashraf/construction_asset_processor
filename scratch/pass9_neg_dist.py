import sys
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import load_sparkle_template, compute_masked_ncc_map

tpl = load_sparkle_template()
h_t, w_t = tpl.shape
star_core = tpl > 0.55
star_full = tpl > 0.25
yy, xx = np.mgrid[0:h_t, 0:w_t]
notches = (~star_full) & (tpl < 0.05) & (np.abs(xx - 54) < 42) & (np.abs(yy - 54) < 42)


def measure_structured_score(patch_bgr: np.ndarray, allow_masked: bool = True):
    gray = cv2.cvtColor(patch_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    ph, pw = gray.shape
    sc = cv2.resize(star_core.astype(np.uint8), (pw, ph), interpolation=cv2.INTER_NEAREST).astype(bool)
    nc = cv2.resize(notches.astype(np.uint8), (pw, ph), interpolation=cv2.INTER_NEAREST).astype(bool)
    sf = cv2.resize(star_full.astype(np.uint8), (pw, ph), interpolation=cv2.INTER_NEAREST).astype(bool)

    patch_std = float(np.std(gray))
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    edge_energy = float(np.mean(np.hypot(gx, gy)[sf]))
    if patch_std < 4.0 or edge_energy < 4.0:
        return False, 0.0, "flat"

    core_vals = gray[sc]
    notch_vals = gray[nc]
    dL_all = float(np.mean(core_vals) - np.mean(notch_vals))
    nw_c = core_vals < 248.0
    nw_n = notch_vals < 248.0
    dL_nw = float(np.mean(core_vals[nw_c]) - np.mean(notch_vals[nw_n])) if (np.any(nw_c) and np.any(nw_n)) else dL_all
    dark_core = float(np.mean(core_vals < 65.0))
    nw_core_frac = float(np.mean(nw_c))
    b, g, r = patch_bgr[:, :, 0][sc].astype(np.float32), patch_bgr[:, :, 1][sc].astype(np.float32), patch_bgr[:, :, 2][sc].astype(np.float32)
    chroma = float(np.mean(np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)))

    tpl_r = cv2.resize(tpl, (pw, ph), interpolation=cv2.INTER_AREA)
    u_ncc = float(cv2.matchTemplate(gray, tpl_r, cv2.TM_CCOEFF_NORMED)[0, 0])
    m_ncc = float(compute_masked_ncc_map(gray, tpl_r)[0, 0]) if allow_masked else u_ncc

    if (dL_all < 6.0 and dL_nw < 25.0) or dark_core > 0.12 or u_ncc < 0.05 or (chroma > 65.0 and u_ncc < 0.25):
        return False, 0.0, "contrast_or_ink_reject"
    if nw_core_frac < 0.20 and u_ncc < 0.30:
        return False, 0.0, "sliver_reject"
    return True, round(m_ncc if allow_masked else u_ncc, 4), "structured_ok"


FRESH_40 = {5, 8, 9, 14, 17, 19, 28, 30, 40, 42, 45, 48, 49, 59, 71, 74, 84, 94, 96, 99, 100, 105, 106, 107, 109, 112, 117, 118, 121, 127, 128, 142, 147, 151, 153, 154, 155, 156, 157, 161}

with db.get_connection() as conn:
    rows = conn.execute("SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()

neg_scores_u = []
neg_scores_m = []
neg_structured_u = []
neg_structured_m = []
flat_cnt = 0
roi_size = 220

for r in rows:
    if r["id"] in FRESH_40:
        continue
    img = cv2.imread(r["original_path"], cv2.IMREAD_COLOR)
    if img is None:
        continue
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    ih, iw = img.shape[:2]
    for cname, x1, y1, x2, y2 in [
        ("BL", 0, max(0, ih - roi_size), min(iw, roi_size), ih),
        ("TR", max(0, iw - roi_size), 0, iw, min(ih, roi_size)),
        ("TL", 0, 0, min(iw, roi_size), min(ih, roi_size)),
    ]:
        roi = gray[y1:y2, x1:x2]
        if roi.shape[0] < 108 or roi.shape[1] < 108:
            continue
        # Best unmasked match
        _, mv_u, _, ml_u = cv2.minMaxLoc(cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED))
        p_u = img[y1 + ml_u[1] : y1 + ml_u[1] + 108, x1 + ml_u[0] : x1 + ml_u[0] + 108]
        ok_u, sc_u, why_u = measure_structured_score(p_u, allow_masked=False)
        neg_scores_u.append(sc_u if ok_u else 0.0)
        if ok_u:
            neg_structured_u.append((sc_u, r["id"], cname))
        elif why_u == "flat":
            flat_cnt += 1

        # Best masked match
        _, mv_m, _, ml_m = cv2.minMaxLoc(compute_masked_ncc_map(roi, tpl))
        p_m = img[y1 + ml_m[1] : y1 + ml_m[1] + 108, x1 + ml_m[0] : x1 + ml_m[0] + 108]
        ok_m, sc_m, why_m = measure_structured_score(p_m, allow_masked=True)
        neg_scores_m.append(sc_m if ok_m else 0.0)
        if ok_m:
            neg_structured_m.append((sc_m, r["id"], cname))

        if len(neg_scores_u) >= 200:
            break
    if len(neg_scores_u) >= 200:
        break

u_arr = np.array(neg_scores_u)
m_arr = np.array(neg_scores_m)
su_arr = np.array([x[0] for x in neg_structured_u]) if neg_structured_u else np.array([0.0])
sm_arr = np.array([x[0] for x in neg_structured_m]) if neg_structured_m else np.array([0.0])

print(f"200 non-BR corners (flat rejected={flat_cnt}):")
print(f"  Unmasked ALL 200      : min={u_arr.min():.4f} med={np.median(u_arr):.4f} P95={np.percentile(u_arr,95):.4f} P99={np.percentile(u_arr,99):.4f} max={u_arr.max():.4f}")
print(f"  Unmasked STRUCT ({len(neg_structured_u):2d}) : min={su_arr.min():.4f} med={np.median(su_arr):.4f} P95={np.percentile(su_arr,95):.4f} max={su_arr.max():.4f}")
print("    Top 5 unmasked structured negatives:", sorted(neg_structured_u, reverse=True)[:5])
print(f"  Masked   ALL 200      : min={m_arr.min():.4f} med={np.median(m_arr):.4f} P95={np.percentile(m_arr,95):.4f} P99={np.percentile(m_arr,99):.4f} max={m_arr.max():.4f}")
print(f"  Masked   STRUCT ({len(neg_structured_m):2d}) : min={sm_arr.min():.4f} med={np.median(sm_arr):.4f} P95={np.percentile(sm_arr,95):.4f} max={sm_arr.max():.4f}")
print("    Top 5 masked structured negatives:", sorted(neg_structured_m, reverse=True)[:5])
