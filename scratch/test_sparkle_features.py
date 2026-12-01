import sys, os, random, cv2, numpy as np
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db

def build_star(size=104, p=0.45, radius_frac=0.46):
    tpl = np.zeros((size, size), dtype=np.float32)
    mid = (size - 1) / 2.0
    r = size * radius_frac
    for y in range(size):
        for x in range(size):
            dx = abs(x - mid) / r
            dy = abs(y - mid) / r
            if (dx**p + dy**p) <= 1.0:
                tpl[y, x] = 1.0
    return tpl

def compute_real_sparkle_score(roi_bgr):
    """
    Evaluate Gemini sparkle NCC score in a corner ROI:
    1) Local luminance high-pass / star correlation at multiple scales (84-116px)
    2) Real sparkle template correlation
    """
    gray = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    h, w = gray.shape[:2]

    # Measure on both raw gray and locally detrended gray (subtract coarse background trend)
    trend = cv2.GaussianBlur(gray, (151, 151), 50.0)
    detrended = gray - trend

    best_score = -1.0
    best_box = (0, 0, 0, 0)
    for S in [88, 96, 104, 112]:
        if h < S or w < S:
            continue
        star = build_star(S, p=0.45, radius_frac=0.46)
        # Positive ring: star=+1, surrounding square=-0.35 (zero-mean)
        star_zm = star - np.mean(star)

        res1 = cv2.matchTemplate(detrended, star_zm, cv2.TM_CCOEFF_NORMED)
        _, mv1, _, ml1 = cv2.minMaxLoc(res1)

        # Also check on raw gray (clean uniform backgrounds like sky/dirt)
        res2 = cv2.matchTemplate(gray, star_zm, cv2.TM_CCOEFF_NORMED)
        _, mv2, _, ml2 = cv2.minMaxLoc(res2)

        # Combine weighted score biased toward detrended star match
        comb = max(mv1, 0.9 * mv2)
        loc = ml1 if mv1 >= 0.9 * mv2 else ml2
        if comb > best_score:
            best_score = float(comb)
            best_box = (loc[0], loc[1], S, S)

    return best_score, best_box

def main():
    # Let's inspect top 5 from earlier (153, 135, 115, 85, 126) and known ones (31, 3, 29, 52, 53, 65, 159) + non-sparkle (1, 10, 54, 124)
    test_ids = [153, 135, 115, 85, 126, 31, 3, 29, 52, 53, 65, 159, 1, 10, 54, 124]
    for aid in test_ids:
        a = db.get_asset(aid)
        im = cv2.imread(a["original_path"])
        h, w = im.shape[:2]
        br = im[h-220:h, w-220:w]
        sc, box = compute_real_sparkle_score(br)
        print(f"ID {aid:3d} ({a['filename'][:35]:35s}): score={sc:.4f} at ({w-220+box[0]}, {h-220+box[1]}, {box[2]}x{box[3]})")

    # Also test 200 random non-BR corners
    with db.get_connection() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()]
    other = []
    for r in rows:
        im = cv2.imread(r["original_path"])
        if im is None: continue
        h, w = im.shape[:2]
        if h < 220 or w < 220: continue
        other.append((r["id"], "TL", im[0:220, 0:220]))
        other.append((r["id"], "TR", im[0:220, w-220:w]))
        other.append((r["id"], "BL", im[h-220:h, 0:220]))

    random.seed(42)
    sample = random.sample(other, min(200, len(other)))
    rscores = [compute_real_sparkle_score(c[2])[0] for c in sample]
    print(f"\n200 Random Non-BR Corners: min={min(rscores):.4f}, median={np.median(rscores):.4f}, mean={np.mean(rscores):.4f}, p95={np.percentile(rscores,95):.4f}, max={max(rscores):.4f}")

if __name__ == "__main__":
    main()
