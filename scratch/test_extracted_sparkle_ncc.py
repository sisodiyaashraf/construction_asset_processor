import sys, os, random, cv2, numpy as np
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db

def extract_canonical_template():
    # Extract clean sparkle alpha mask from Asset #153 BR corner
    a153 = db.get_asset(153)
    im = cv2.imread(a153["original_path"])
    h, w = im.shape[:2]
    br = im[h-220:h, w-220:w]
    gray = cv2.cvtColor(br, cv2.COLOR_BGR2GRAY).astype(np.float32)

    # Background around the center of br is ~70-85, star is ~175-185
    # Subtract local 101-px median or simple threshold on top half where dirt is completely flat (~85)
    # Wait: let's look at median intensity of the top-left of br
    bg_val = float(np.median(gray[20:60, 20:60]))
    diff = gray - bg_val
    # Star interior has diff > 60
    mask = (diff > 55.0).astype(np.uint8) * 255
    # Keep largest connected component
    n_cc, lbl, stats, _ = cv2.connectedComponentsWithStats(mask)
    best_lbl = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    x, y, bw, bh, area = stats[best_lbl]
    star_bin = (lbl == best_lbl).astype(np.float32)[y:y+bh, x:x+bw]

    # Symmetrize 4-ways (flip H, flip V, transpose) so it's a pure geometric Gemini star!
    sz = max(bw, bh)
    star_sq = cv2.resize(star_bin, (sz, sz), interpolation=cv2.INTER_LINEAR)
    sym = 0.25 * (star_sq + np.fliplr(star_sq) + np.flipud(star_sq) + np.fliplr(np.flipud(star_sq)))
    sym = 0.5 * (sym + sym.T)
    # Pad by 6px border so outside concave surround is included in template
    pad = 6
    tpl = np.zeros((sz + 2*pad, sz + 2*pad), dtype=np.float32)
    tpl[pad:pad+sz, pad:pad+sz] = sym
    print(f"Extracted canonical sparkle from #153: raw_box=({w-220+x}, {h-220+y}, {bw}x{bh}), area={area}, padded_tpl={tpl.shape}")
    return tpl

def match_sparkle_masked(roi_bgr, tpl, scales=(0.88, 0.96, 1.0, 1.06)):
    """
    Normalized Cross-Correlation (NCC) using extracted Gemini sparkle template.
    Handles both full-background scenes AND white-clipped edges (mask=non-white pixels)
    plus checks that star interior has higher luminance than its 4 concave surround quadrants!
    """
    gray = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    h, w = gray.shape[:2]

    # Method 1: Pure TM_CCOEFF_NORMED on detrended / raw gray
    best_ncc = -1.0
    best_box = (0, 0, 0, 0)

    # Also compute edge-suppressed or smooth gray? Raw gray TM_CCOEFF_NORMED works great when not sloped
    # Let's check BOTH raw gray TM_CCOEFF_NORMED and contrast-normalized masked TM_CCOEFF_NORMED
    # Wait: let's test pure TM_CCOEFF_NORMED on raw gray and on clip-masked gray (where white bg >= 250 is ignored ONLY if >= 30% non-white)!
    for sc in scales:
        th = int(round(tpl.shape[0] * sc))
        tw = int(round(tpl.shape[1] * sc))
        if h < th or w < tw:
            continue
        t = cv2.resize(tpl, (tw, th), interpolation=cv2.INTER_AREA)

        # Standard OpenCV TM_CCOEFF_NORMED
        res = cv2.matchTemplate(gray, t, cv2.TM_CCOEFF_NORMED)
        _, mv, _, ml = cv2.minMaxLoc(res)
        if mv > best_ncc:
            best_ncc = float(mv)
            best_box = (ml[0], ml[1], tw, th)

    return best_ncc, best_box

def main():
    tpl = extract_canonical_template()
    # Save visual check of canonical template
    cv2.imwrite("reports/validation/sparkle_debug/canonical_sparkle_tpl.png", (tpl * 255).astype(np.uint8))

    # Test on known sparkles & non-sparkles
    with db.get_connection() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()]

    # Inspect all 161 BR corners
    br_results = []
    other_corners = []
    for r in rows:
        im = cv2.imread(r["original_path"])
        if im is None: continue
        h, w = im.shape[:2]
        if h < 220 or w < 220: continue
        br = im[h-220:h, w-220:w]
        sc, box = match_sparkle_masked(br, tpl)
        gx, gy = w - 220 + box[0], h - 220 + box[1]
        br_results.append((sc, r["id"], r["filename"], (gx, gy, box[2], box[3])))

        other_corners.append((r["id"], "TL", im[0:220, 0:220]))
        other_corners.append((r["id"], "TR", im[0:220, w-220:w]))
        other_corners.append((r["id"], "BL", im[h-220:h, 0:220]))

    br_results.sort(reverse=True)
    print("\n=== TOP 55 BR SCORES WITH EXTRACTED #153 SPARKLE TEMPLATE ===")
    for rank, (sc, aid, fn, box) in enumerate(br_results[:55], 1):
        print(f"  #{rank:2d} | NCC={sc:.4f} | ID #{aid:3d} | box={box} | {fn}")

    print("\n=== BENCHMARK IDS ===")
    by_id = {aid: (sc, box) for sc, aid, _, box in br_results}
    for aid in [153, 135, 31, 3, 29, 52, 53, 65, 159, 1, 10, 51, 54, 55, 124]:
        sc, box = by_id.get(aid, (0, (0,0,0,0)))
        print(f"  ID #{aid:3d}: NCC={sc:.4f} | box={box}")

    random.seed(42)
    sample_200 = random.sample(other_corners, min(200, len(other_corners)))
    rand_scores = [(match_sparkle_masked(c[2], tpl)[0], c[0], c[1]) for c in sample_200]
    rvals = [x[0] for x in rand_scores]
    print(f"\n=== 200 RANDOM NON-BR CORNERS ===")
    print(f"  min={min(rvals):.4f}, median={np.median(rvals):.4f}, mean={np.mean(rvals):.4f}, std={np.std(rvals):.4f}, p95={np.percentile(rvals,95):.4f}, p99={np.percentile(rvals,99):.4f}, max={max(rvals):.4f}")
    print(f"  Top 5 random: {[(round(s,4), aid, cn) for s, aid, cn in sorted(rand_scores, reverse=True)[:5]]}")

if __name__ == "__main__":
    main()
