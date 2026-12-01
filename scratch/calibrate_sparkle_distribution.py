import sys, os, random, cv2, numpy as np
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db

def build_astroid_template(size=104, p=0.48, radius_frac=0.45):
    """Build exact Gemini 4-pointed concave astroid sparkle template."""
    tpl = np.zeros((size, size), dtype=np.float32)
    mid = (size - 1) / 2.0
    r = size * radius_frac
    for y in range(size):
        for x in range(size):
            dx = abs(x - mid) / r
            dy = abs(y - mid) / r
            d = dx**p + dy**p
            if d <= 1.0:
                tpl[y, x] = 1.0
    # Smooth anti-aliased edge slightly
    tpl = cv2.GaussianBlur(tpl, (3, 3), 0.6)
    return tpl

def score_corner_ncc(corner_bgr, tpl_sizes=(88, 96, 104, 112)):
    """Compute max TM_CCOEFF_NORMED over multi-scale Gemini sparkle templates in a corner ROI."""
    gray = cv2.cvtColor(corner_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    h, w = gray.shape[:2]
    best_score = -1.0
    best_box = (0, 0, 0, 0)
    for S in tpl_sizes:
        if h < S or w < S:
            continue
        tpl = build_astroid_template(size=S, p=0.48, radius_frac=0.45)
        res = cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)
        _, max_v, _, max_loc = cv2.minMaxLoc(res)
        if max_v > best_score:
            best_score = float(max_v)
            best_box = (max_loc[0], max_loc[1], S, S)
    return best_score, best_box

def extract_real_sparkle_mask(img31):
    """Extract the real Gemini sparkle shape from asset #31 BR corner."""
    h, w = img31.shape[:2]
    br = img31[h-250:h, w-250:w]
    best_s, best_b = score_corner_ncc(br)
    bx, by, bw, bh = best_b
    patch = br[by:by+bh, bx:bx+bw]
    # Also return clean alpha-blended astroid template fitted to #31
    fit_tpl = build_astroid_template(size=bw, p=0.48, radius_frac=0.45)
    return patch, fit_tpl, (w - 250 + bx, h - 250 + by, bw, bh), best_s

def main():
    # First sweep ALL 161 BR corners (220x220) to see the full distribution & inspect top candidates
    with db.get_connection() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id"
        ).fetchall()]

    print(f"Loaded {len(rows)} original assets.")
    a31 = db.get_asset(31)
    img31 = cv2.imread(a31["original_path"])
    patch31, tpl31, box31, s31 = extract_real_sparkle_mask(img31)
    print(f"Extracted #31 sparkle box: {box31}, NCC={s31:.4f}")

    # Score BR corner (220x220) of ALL 161 images, AND sample 200 random non-BR corners (TL/TR/BL)
    br_scores = []
    other_corners = []

    for r in rows:
        im = cv2.imread(r["original_path"])
        if im is None:
            continue
        h, w = im.shape[:2]
        if h < 220 or w < 220:
            continue
        br = im[h-220:h, w-220:w]
        sc, box = score_corner_ncc(br)
        gx, gy = w - 220 + box[0], h - 220 + box[1]
        br_scores.append((sc, r["id"], r["filename"], (gx, gy, box[2], box[3])))

        # Collect TL, TR, BL 220x220 corners
        other_corners.append((r["id"], "TL", im[0:220, 0:220]))
        other_corners.append((r["id"], "TR", im[0:220, w-220:w]))
        other_corners.append((r["id"], "BL", im[h-220:h, 0:220]))

    br_scores.sort(reverse=True)
    print("\n=== TOP 35 BR CORNER NCC SCORES ACROSS ALL 161 IMAGES ===")
    for sc, aid, fn, box in br_scores[:35]:
        print(f"  NCC={sc:.4f} | ID #{aid:3d} | box={box} | {fn}")

    print("\n=== SCORES 36-60 BR CORNER NCC ===")
    for sc, aid, fn, box in br_scores[35:60]:
        print(f"  NCC={sc:.4f} | ID #{aid:3d} | box={box} | {fn}")

    # Sample 200 random corners from other corners (deterministic seed=42)
    random.seed(42)
    sample_200 = random.sample(other_corners, min(200, len(other_corners)))
    rand_scores = []
    for aid, cname, cimg in sample_200:
        sc, _ = score_corner_ncc(cimg)
        rand_scores.append((sc, aid, cname))
    rand_vals = [x[0] for x in rand_scores]

    print("\n=== 200 RANDOM NON-BR CORNER CROPS DISTRIBUTION ===")
    print(f"  Count : {len(rand_vals)}")
    print(f"  Min   : {min(rand_vals):.4f}")
    print(f"  Median: {np.median(rand_vals):.4f}")
    print(f"  Mean  : {np.mean(rand_vals):.4f} (std={np.std(rand_vals):.4f})")
    print(f"  P95   : {np.percentile(rand_vals, 95):.4f}")
    print(f"  P99   : {np.percentile(rand_vals, 99):.4f}")
    print(f"  Max   : {max(rand_vals):.4f}")
    top5 = sorted(rand_scores, reverse=True)[:5]
    print(f"  Top 5 random corners: {[(round(s,4), aid, cn) for s, aid, cn in top5]}")

if __name__ == "__main__":
    main()
