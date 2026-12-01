import sys, os, random, cv2, numpy as np
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db

def build_star(size=100, p=0.45, radius_frac=0.46):
    tpl = np.zeros((size, size), dtype=np.float32)
    mid = (size - 1) / 2.0
    r = size * radius_frac
    for y in range(size):
        for x in range(size):
            dx = abs(x - mid) / r
            dy = abs(y - mid) / r
            if (dx**p + dy**p) <= 1.0:
                tpl[y, x] = 1.0
    tpl = cv2.GaussianBlur(tpl, (5, 5), 1.0)
    return tpl

def oriented_gradient_sparkle_score(roi_bgr, scales=(88, 96, 104)):
    """
    Match Gemini sparkle using normalized oriented-gradient correlation:
    Because the Gemini sparkle is ALWAYS a bright translucent overlay (brighter inside than outside),
    its inward gradient vectors (gx, gy) point in exact concave-star normal directions regardless of
    background brightness, and cancel orthogonal stripes (fences, grids) completely!
    """
    gray = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    h, w = gray.shape[:2]
    # Smooth slightly to suppress JPEG/pixel noise while keeping clean 1-2px star boundary
    g_smooth = cv2.GaussianBlur(gray, (3, 3), 0.7)
    igx = cv2.Sobel(g_smooth, cv2.CV_32F, 1, 0, ksize=3)
    igy = cv2.Sobel(g_smooth, cv2.CV_32F, 0, 1, ksize=3)

    best_score = -1.0
    best_box = (0, 0, 0, 0)

    for S in scales:
        if h < S or w < S:
            continue
        star = build_star(S, p=0.45, radius_frac=0.45)
        tgx = cv2.Sobel(star, cv2.CV_32F, 1, 0, ksize=3)
        tgy = cv2.Sobel(star, cv2.CV_32F, 0, 1, ksize=3)

        # Edge ring mask (only evaluate gradient norm over the star contour band, ignoring flat center/corners)
        t_mag = np.sqrt(tgx**2 + tgy**2)
        ring = t_mag > (0.15 * np.max(t_mag))
        t_energy = float(np.sqrt(np.sum(tgx[ring]**2 + tgy[ring]**2))) + 1e-6

        # Correlate gx with tgx + gy with tgy
        corr_x = cv2.matchTemplate(igx, tgx, cv2.TM_CCORR)
        corr_y = cv2.matchTemplate(igy, tgy, cv2.TM_CCORR)
        raw_dot = corr_x + corr_y

        # Normalize by local image gradient energy in the star edge ring (exact cosine similarity!)
        img_energy_sq = cv2.matchTemplate(igx**2 + igy**2, ring.astype(np.float32), cv2.TM_CCORR)
        denom = np.sqrt(np.maximum(1e-4, img_energy_sq)) * t_energy
        ncc_map = raw_dot / denom

        # Gate tiny contrast noise (< 8.0 gray delta across boundary)
        min_energy = 150.0  # minimum gradient energy in ring
        ncc_map[np.sqrt(np.maximum(0, img_energy_sq)) < min_energy] = 0.0

        _, max_v, _, max_loc = cv2.minMaxLoc(ncc_map)
        if max_v > best_score:
            best_score = float(max_v)
            best_box = (max_loc[0], max_loc[1], S, S)

    return best_score, best_box

def main():
    # Inspect #153 BR first and also test our 16 benchmark IDs
    a153 = db.get_asset(153)
    im153 = cv2.imread(a153["original_path"])
    cv2.imwrite("reports/validation/sparkle_debug/br220_153.png", im153[-220:, -220:])

    test_ids = [153, 135, 115, 85, 126, 31, 3, 29, 52, 53, 65, 159, 1, 10, 54, 124]
    print("=== ORIENTED GRADIENT STAR NCC ON KNOWN & NEGATIVE ASSETS ===")
    for aid in test_ids:
        a = db.get_asset(aid)
        im = cv2.imread(a["original_path"])
        h, w = im.shape[:2]
        br = im[h-220:h, w-220:w]
        sc, box = oriented_gradient_sparkle_score(br)
        print(f"ID {aid:3d} ({a['filename'][:35]:35s}): og_NCC={sc:.4f} at ({w-220+box[0]}, {h-220+box[1]}, {box[2]}x{box[3]})")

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
    rscores = [(oriented_gradient_sparkle_score(c[2])[0], c[0], c[1]) for c in sample]
    rvals = [x[0] for x in rscores]
    print(f"\n200 Random Non-BR Corners (Oriented Gradient NCC):")
    print(f"  min={min(rvals):.4f}, median={np.median(rvals):.4f}, mean={np.mean(rvals):.4f}, std={np.std(rvals):.4f}, p95={np.percentile(rvals,95):.4f}, p99={np.percentile(rvals,99):.4f}, max={max(rvals):.4f}")
    print(f"  Top 5 random corners: {[(round(s,4), aid, cn) for s, aid, cn in sorted(rscores, reverse=True)[:5]]}")

if __name__ == "__main__":
    main()
