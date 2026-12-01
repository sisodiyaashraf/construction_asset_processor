import sys, os, cv2, numpy as np
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db

def main():
    # Inspect the bottom-right 250x250 of #31 to find exact sparkle center & radius
    a31 = db.get_asset(31)
    img31 = cv2.imread(a31["original_path"])
    h, w = img31.shape[:2]
    br31 = img31[h-250:h, w-250:w]
    gray31 = cv2.cvtColor(br31, cv2.COLOR_BGR2GRAY).astype(np.float32)

    # Check other known BR corners
    for aid in [3, 29, 31, 52, 53, 65, 159]:
        a = db.get_asset(aid)
        im = cv2.imread(a["original_path"])
        ih, iw = im.shape[:2]
        br = im[ih-220:ih, iw-220:iw]
        cv2.imwrite(f"reports/validation/sparkle_debug/br220_{aid}.png", br)

    # Let's build a parametric Gemini 4-pointed star template matching the real pixel mask of #31
    # In br31 (250x250), let's sweep size S in [64, 80, 90, 96, 100, 104, 112] and exponent p in [0.45, 0.5, 0.55, 0.6]
    # and find peak TM_CCOEFF_NORMED on #31's BR 250x250!
    best = (-1.0, 0, 0, None)
    for S in range(60, 121, 4):
        for p in [0.45, 0.50, 0.55, 0.60]:
            tpl = np.zeros((S, S), dtype=np.float32)
            mid = (S - 1) / 2.0
            r = S * 0.46
            for y in range(S):
                for x in range(S):
                    dx = abs(x - mid) / r
                    dy = abs(y - mid) / r
                    val = dx**p + dy**p
                    if val <= 1.0:
                        tpl[y, x] = 1.0
            res = cv2.matchTemplate(gray31, tpl, cv2.TM_CCOEFF_NORMED)
            _, max_v, _, max_loc = cv2.minMaxLoc(res)
            if max_v > best[0]:
                best = (max_v, S, p, max_loc, tpl)

    max_v, S, p, max_loc, best_tpl = best
    gx = (w - 250) + max_loc[0]
    gy = (h - 250) + max_loc[1]
    print(f"Best parametric star match on #31 BR: score={max_v:.4f}, size={S}x{S}, p={p}, global_box=({gx}, {gy}, {S}, {S})")

    # Save visualization on #31
    vis31 = br31.copy()
    cv2.rectangle(vis31, max_loc, (max_loc[0]+S, max_loc[1]+S), (0, 255, 0), 2)
    cv2.imwrite("reports/validation/sparkle_debug/match_31_test.png", vis31)

    # Extract the actual sparkle patch from #31 and compare against the parametric star
    patch31 = br31[max_loc[1]:max_loc[1]+S, max_loc[0]:max_loc[0]+S]
    cv2.imwrite("reports/validation/sparkle_debug/extracted_sparkle_31_raw.png", patch31)

    # Test this template (and high-pass / gradient / luminance versions) on known images vs #124
    for aid in [1, 3, 10, 26, 27, 29, 31, 51, 52, 53, 54, 55, 65, 124, 159]:
        a = db.get_asset(aid)
        im = cv2.imread(a["original_path"])
        ih, iw = im.shape[:2]
        roi = cv2.cvtColor(im[ih-250:ih, iw-250:iw], cv2.COLOR_BGR2GRAY).astype(np.float32)
        # Check luminance match and dark/light normalized match (positive & negative star)
        res = cv2.matchTemplate(roi, best_tpl, cv2.TM_CCOEFF_NORMED)
        min_val, max_val, min_loc, m_loc = cv2.minMaxLoc(res)
        # Also test gradient/laplacian or difference from local smoothed median
        bg_med = cv2.medianBlur(roi.astype(np.uint8), 51).astype(np.float32)
        hp = roi - bg_med
        res_hp = cv2.matchTemplate(hp, best_tpl, cv2.TM_CCOEFF_NORMED)
        _, max_hp, _, hp_loc = cv2.minMaxLoc(res_hp)
        print(f"ID {aid:3d}: raw_NCC={max_val:.4f} at ({iw-250+m_loc[0]},{ih-250+m_loc[1]}) | hp_NCC={max_hp:.4f} at ({iw-250+hp_loc[0]},{ih-250+hp_loc[1]})")

if __name__ == "__main__":
    main()
