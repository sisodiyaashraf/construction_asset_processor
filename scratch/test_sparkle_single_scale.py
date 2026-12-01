import sys, os, random, cv2, numpy as np
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from scratch.test_extracted_sparkle_ncc import extract_canonical_template

def masked_ncc_at_box(patch_gray, tpl):
    """Compute NCC only over non-white (< 248) pixels if >= 25% of patch is non-white."""
    valid = patch_gray < 248.0
    if np.mean(valid) < 0.25:
        return 0.0
    p = patch_gray[valid]
    t = tpl[valid]
    p_zm = p - np.mean(p)
    t_zm = t - np.mean(t)
    denom = np.sqrt(np.sum(p_zm**2) * np.sum(t_zm**2))
    if denom < 1e-3:
        return 0.0
    return float(np.sum(p_zm * t_zm) / denom)

def main():
    tpl = extract_canonical_template()
    # Test standard NCC vs non-white-masked NCC across benchmark IDs and ranks 45..65
    with db.get_connection() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()]

    # Run standard NCC across all 161 BR (220x220) with single canonical size (108x108)
    scores = []
    other = []
    for r in rows:
        im = cv2.imread(r["original_path"])
        if im is None: continue
        h, w = im.shape[:2]
        if h < 220 or w < 220: continue
        br = cv2.cvtColor(im[h-220:h, w-220:w], cv2.COLOR_BGR2GRAY).astype(np.float32)
        res = cv2.matchTemplate(br, tpl, cv2.TM_CCOEFF_NORMED)
        _, mv, _, ml = cv2.minMaxLoc(res)
        # Also test masked NCC at the best box and at expected Gemini offset (w-162, h-162) -> in 220x220 roi, offset is (58, 58)
        patch_best = br[ml[1]:ml[1]+108, ml[0]:ml[0]+108]
        mncc_best = masked_ncc_at_box(patch_best, tpl)
        # Expected offset around (58, 58) +/- 12px
        best_mncc_offset = 0.0
        for dy in range(44, 72, 2):
            for dx in range(44, 72, 2):
                p = br[dy:dy+108, dx:dx+108]
                if p.shape == tpl.shape:
                    v = masked_ncc_at_box(p, tpl)
                    if v > best_mncc_offset:
                        best_mncc_offset = v
        scores.append((mv, r["id"], r["filename"], (w-220+ml[0], h-220+ml[1], 108, 108), mncc_best, best_mncc_offset))

        other.append((r["id"], "TL", cv2.cvtColor(im[0:220, 0:220], cv2.COLOR_BGR2GRAY).astype(np.float32)))
        other.append((r["id"], "TR", cv2.cvtColor(im[0:220, w-220:w], cv2.COLOR_BGR2GRAY).astype(np.float32)))
        other.append((r["id"], "BL", cv2.cvtColor(im[h-220:h, 0:220], cv2.COLOR_BGR2GRAY).astype(np.float32)))

    scores.sort(reverse=True)
    print("=== RANKS 35..65 (Canonical 108x108 Template) ===")
    for idx, (mv, aid, fn, box, mb, mo) in enumerate(scores[34:65], 35):
        print(f"  #{idx:2d} | NCC={mv:.4f} | masked_off={mo:.4f} | ID #{aid:3d} | box={box} | {fn}")

    print("\n=== BENCHMARK IDS ===")
    by_id = {aid: (mv, box, mb, mo) for mv, aid, _, box, mb, mo in scores}
    for aid in [153, 135, 31, 3, 29, 52, 53, 65, 159, 1, 10, 51, 54, 55, 124]:
        mv, box, mb, mo = by_id[aid]
        print(f"  ID #{aid:3d}: NCC={mv:.4f} | masked_off={mo:.4f} | box={box}")

    random.seed(42)
    sample_200 = random.sample(other, min(200, len(other)))
    r_ncc = []
    r_mncc = []
    for aid, cn, cgray in sample_200:
        res = cv2.matchTemplate(cgray, tpl, cv2.TM_CCOEFF_NORMED)
        _, mv, _, ml = cv2.minMaxLoc(res)
        r_ncc.append(float(mv))
        r_mncc.append(masked_ncc_at_box(cgray[ml[1]:ml[1]+108, ml[0]:ml[0]+108], tpl))

    print(f"\n=== 200 RANDOM NON-BR CORNERS (108x108 Single Scale) ===")
    print(f"  Raw NCC   : min={min(r_ncc):.4f}, median={np.median(r_ncc):.4f}, mean={np.mean(r_ncc):.4f}, p95={np.percentile(r_ncc,95):.4f}, p99={np.percentile(r_ncc,99):.4f}, max={max(r_ncc):.4f}")
    print(f"  Masked NCC: min={min(r_mncc):.4f}, median={np.median(r_mncc):.4f}, mean={np.mean(r_mncc):.4f}, p95={np.percentile(r_mncc,95):.4f}, p99={np.percentile(r_mncc,99):.4f}, max={max(r_mncc):.4f}")

if __name__ == "__main__":
    main()
