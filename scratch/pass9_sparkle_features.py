import sys
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine, load_sparkle_template, compute_masked_ncc_map

eng = WatermarkDetectionEngine()
tpl = load_sparkle_template()  # 108x108 in [0,1]

# Define core star interior (tpl > 0.50), outer star (tpl > 0.25), and 4 concave external notch zones
star_core = tpl > 0.55
star_full = tpl > 0.25
# 4 concave corner quadrants just outside the star body (where bg shows through)
h_t, w_t = tpl.shape
yy, xx = np.mgrid[0:h_t, 0:w_t]
notches = (~star_full) & (tpl < 0.05) & (np.abs(xx - 54) < 42) & (np.abs(yy - 54) < 42)
# Full standard TM_CCOEFF_NORMED without white-clipping

def measure_patch(patch_bgr: np.ndarray):
    gray = cv2.cvtColor(patch_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    ph, pw = gray.shape
    sc = cv2.resize(star_core.astype(np.uint8), (pw, ph), interpolation=cv2.INTER_NEAREST).astype(bool)
    sf = cv2.resize(star_full.astype(np.uint8), (pw, ph), interpolation=cv2.INTER_NEAREST).astype(bool)
    nc = cv2.resize(notches.astype(np.uint8), (pw, ph), interpolation=cv2.INTER_NEAREST).astype(bool)

    unmasked_ncc = float(cv2.matchTemplate(gray, cv2.resize(tpl, (pw, ph)), cv2.TM_CCOEFF_NORMED)[0, 0])
    masked_ncc = float(compute_masked_ncc_map(gray, cv2.resize(tpl, (pw, ph)))[0, 0])

    # Check non-white notch availability & star-over-notch delta (contrast signature!)
    nonwhite_core = float(np.mean(gray[sc] < 248.0))
    nonwhite_notch = float(np.mean(gray[nc] < 248.0))
    # Inside non-white pixels only vs all pixels
    core_vals = gray[sc]
    notch_vals = gray[nc]
    # Note: white sparkle increases brightness above bg; on clipped white background, bg is already 255
    # Look at pixels where notch < 248 vs core:
    nw_mask_n = notch_vals < 248.0
    nw_mask_c = core_vals < 248.0
    dL_all = float(np.mean(core_vals) - np.mean(notch_vals))
    dL_nw = float(np.mean(core_vals[nw_mask_c]) - np.mean(notch_vals[nw_mask_n])) if (np.any(nw_mask_c) and np.any(nw_mask_n)) else 0.0

    # Ink/dark fraction inside star center (real sparkle sits OVER image so almost no pure black < 60 in core unless semi-transparent over black, wait check!)
    r_core = patch_bgr[:, :, 2][sc].astype(np.float32)
    g_core = patch_bgr[:, :, 1][sc].astype(np.float32)
    b_core = patch_bgr[:, :, 0][sc].astype(np.float32)
    chroma_core = float(np.mean(np.maximum(np.maximum(r_core, g_core), b_core) - np.minimum(np.minimum(r_core, g_core), b_core)))
    dark_core_frac = float(np.mean(core_vals < 75.0))
    patch_std = float(np.std(gray))
    core_std = float(np.std(core_vals))

    # 4-quadrant correlation consistency: split into 4 quadrants around (54,54), compute NCC in each
    q_corrs = []
    for qy1, qy2, qx1, qx2 in [(0,54,0,54),(0,54,54,108),(54,108,0,54),(54,108,54,108)]:
        qg = gray[qy1:qy2, qx1:qx2]
        qt = tpl[qy1:qy2, qx1:qx2]
        if np.std(qg) > 2.0 and np.std(qt) > 0.01:
            qc = float(np.corrcoef(qg.flatten(), qt.flatten())[0, 1])
        else:
            qc = 0.0
        q_corrs.append(qc)
    q_pos_count = sum(1 for qc in q_corrs if qc > 0.25)

    return {
        "u_ncc": round(unmasked_ncc, 3),
        "m_ncc": round(masked_ncc, 3),
        "dL_all": round(dL_all, 1),
        "dL_nw": round(dL_nw, 1),
        "nw_core": round(nonwhite_core, 2),
        "nw_notch": round(nonwhite_notch, 2),
        "dark_c": round(dark_core_frac, 2),
        "chroma": round(chroma_core, 1),
        "std": round(patch_std, 1),
        "c_std": round(core_std, 1),
        "q_pos": q_pos_count,
        "q_min": round(min(q_corrs), 2),
    }

# Test selected clear positives vs clear false positives we visually observed!
samples = [
    (153, "BR", "CLEAR_POS_DIRT"),
    (135, "BR", "CLEAR_POS_DIRT"),
    (61, "BR", "CLEAR_POS_DARK"),
    (85, "BR", "FAINT_POS_GRAY"),
    (126, "BR", "FAINT_POS_GRAY"),
    (29, "BR", "CLIPPED_POS_BROWN"),
    (52, "BR", "CLIPPED_POS_BOOT"),
    (53, "BR", "CLIPPED_POS_CUFF"),
    (31, "BR", "CLEAR_POS_FENCE"),
    (18, "BR", "CLEAR_POS_BLADE"),
    (51, "BR", "CLEAR_POS_SHOVEL"),
    (65, "BR", "CLEAR_POS_GATE"),
    (69, "BR", "CLEAR_POS_JACK"),
    (21, "BR", "CLEAR_POS_SMOKE"),
    (19, "BR", "POS_CHECKERBOARD"),
    (41, "BR", "POS_CHECKERBOARD"),
    (88, "BL", "FALSE_POS_FENDER"),
    (89, "BR", "FALSE_POS_SHADOW"),
    (106, "BR", "FALSE_POS_CARWHEEL"),
    (103, "BR", "FALSE_POS_TRUCK"),
    (79, "BR", "FALSE_POS_WHEEL"),
    (149, "BR", "FALSE_POS_WHEEL"),
    (27, "BR", "FALSE_POS_CARWHEEL"),
    (150, "TR", "FALSE_POS_TIRETR"),
    (25, "BL", "FALSE_POS_BL"),
]

print("ID  | Label               | uNCC  | mNCC  | dL_all | dL_nw | nw_c | nw_n | darkC | chr  | q+ | q_min")
print("-" * 100)
for aid, corner, lbl in samples:
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"], cv2.IMREAD_COLOR)
    cands, _ = eng.detect_gemini_sparkles(img)
    match = [c for c in cands if (corner == "BR" and c["corner"] == "Bottom-Right") or (corner == "BL" and c["corner"] == "Bottom-Left") or (corner == "TR" and c["corner"] == "Top-Right")]
    if not match:
        continue
    c = match[0]
    p = img[c["y"]:c["y"]+c["height"], c["x"]:c["x"]+c["width"]]
    m = measure_patch(p)
    print(f"{aid:3d} | {lbl:19s} | {m['u_ncc']:5.3f} | {m['m_ncc']:5.3f} | {m['dL_all']:+6.1f} | {m['dL_nw']:+5.1f} | {m['nw_core']:4.2f} | {m['nw_notch']:4.2f} | {m['dark_c']:5.2f} | {m['chroma']:4.1f} | {m['q_pos']:2d} | {m['q_min']:+5.2f}")
