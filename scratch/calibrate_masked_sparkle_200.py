import sys, os, random, cv2, numpy as np
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from scratch.test_extracted_sparkle_ncc import extract_canonical_template

def compute_masked_ncc_map(roi_gray: np.ndarray, tpl: np.ndarray, min_nonwhite_frac: float = 0.25) -> np.ndarray:
    """
    Compute Normalized Cross-Correlation over non-white pixels (< 248) at every position.
    Falls back to standard TM_CCOEFF_NORMED when image is mostly non-white (>= 95%),
    and zeros out positions where < 25% of template pixels sit on non-white pixels.
    """
    valid = (roi_gray < 248.0).astype(np.float32)
    t_ones = np.ones_like(tpl, dtype=np.float32)
    n_pix = float(tpl.size)
    # Count valid pixels per window
    n_valid = cv2.matchTemplate(valid, t_ones, cv2.TM_CCORR)
    # Standard TM_CCOEFF_NORMED for fully non-white windows
    std_ncc = cv2.matchTemplate(roi_gray, tpl, cv2.TM_CCOEFF_NORMED)

    # Masked correlation via integral sums
    img_v = roi_gray * valid
    sum_i = cv2.matchTemplate(img_v, t_ones, cv2.TM_CCORR)
    sum_ii = cv2.matchTemplate(img_v * img_v, t_ones, cv2.TM_CCORR)
    sum_t = cv2.matchTemplate(valid, tpl, cv2.TM_CCORR)
    sum_tt = cv2.matchTemplate(valid, tpl * tpl, cv2.TM_CCORR)
    sum_it = cv2.matchTemplate(img_v, tpl, cv2.TM_CCORR)

    nv = np.maximum(1.0, n_valid)
    num = sum_it - (sum_i * sum_t) / nv
    var_i = np.maximum(0.0, sum_ii - (sum_i * sum_i) / nv)
    var_t = np.maximum(0.0, sum_tt - (sum_t * sum_t) / nv)
    denom = np.sqrt(var_i * var_t)

    masked_ncc = np.where(denom > 1e-3, num / np.maximum(1e-3, denom), 0.0)
    # Require >= min_nonwhite_frac valid pixels and meaningful local contrast (std_i >= 4.0)
    std_i = np.sqrt(var_i / nv)
    # Use standard NCC if nearly all pixels are valid (>= 95%), else masked NCC
    use_std = (n_valid >= 0.95 * n_pix)
    out = np.where(use_std, std_ncc, masked_ncc)
    out[(n_valid < min_nonwhite_frac * n_pix) | (std_i < 4.0)] = 0.0
    return out.astype(np.float32)

def main():
    tpl = extract_canonical_template()
    with db.get_connection() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()]

    br_scores = []
    other = []
    for r in rows:
        im = cv2.imread(r["original_path"])
        if im is None: continue
        h, w = im.shape[:2]
        if h < 220 or w < 220: continue
        br = cv2.cvtColor(im[h-220:h, w-220:w], cv2.COLOR_BGR2GRAY).astype(np.float32)
        nmap = compute_masked_ncc_map(br, tpl)
        _, mv, _, ml = cv2.minMaxLoc(nmap)
        br_scores.append((float(mv), r["id"], r["filename"], (w-220+ml[0], h-220+ml[1], 108, 108)))

        other.append((r["id"], "TL", cv2.cvtColor(im[0:220, 0:220], cv2.COLOR_BGR2GRAY).astype(np.float32)))
        other.append((r["id"], "TR", cv2.cvtColor(im[0:220, w-220:w], cv2.COLOR_BGR2GRAY).astype(np.float32)))
        other.append((r["id"], "BL", cv2.cvtColor(im[h-220:h, 0:220], cv2.COLOR_BGR2GRAY).astype(np.float32)))

    br_scores.sort(reverse=True)
    print("=== BENCHMARK IDS (White-Clip-Aware Masked NCC) ===")
    by_id = {aid: (mv, box) for mv, aid, _, box in br_scores}
    for aid in [153, 135, 29, 52, 53, 159, 31, 65, 51, 3, 54, 124, 1, 10, 55]:
        mv, box = by_id[aid]
        print(f"  ID #{aid:3d}: score={mv:.4f} | box={box}")

    print("\n=== ALL BR SCORES RANK 50..85 ===")
    for idx, (mv, aid, fn, box) in enumerate(br_scores[49:85], 50):
        print(f"  #{idx:2d} | score={mv:.4f} | ID #{aid:3d} | box={box} | {fn}")

    random.seed(42)
    sample_200 = random.sample(other, min(200, len(other)))
    rvals = []
    rtuples = []
    for aid, cn, cgray in sample_200:
        nmap = compute_masked_ncc_map(cgray, tpl)
        _, mv, _, _ = cv2.minMaxLoc(nmap)
        rvals.append(float(mv))
        rtuples.append((float(mv), aid, cn))
    print(f"\n=== 200 RANDOM NON-BR CORNERS (Exact Same Matcher) ===")
    print(f"  min={min(rvals):.4f}, median={np.median(rvals):.4f}, mean={np.mean(rvals):.4f}, std={np.std(rvals):.4f}, p95={np.percentile(rvals,95):.4f}, p99={np.percentile(rvals,99):.4f}, max={max(rvals):.4f}")
    print(f"  Top 5 random: {[(round(s,4), aid, cn) for s, aid, cn in sorted(rtuples, reverse=True)[:5]]}")

if __name__ == "__main__":
    main()
