import sys, os, random, cv2, numpy as np
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db

# Extract the EXACT Gemini sparkle pixel signature from #3 (or #153) where it sits cleanly on uniform brown/dark ground
# Look at br220_3.png: the bottom-right sparkle sits on brown ground (top) & checkerboard (bottom).
# Let's check #153, #135, #115, #31 to find one sitting on a completely uniform dark/sky background so we extract the EXACT alpha profile!
def main():
    with db.get_connection() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()]

    # Find images among top BR NCC where the 120x120 around (w-165, h-165) has lowest high-frequency background variance (cleanest uniform bg behind sparkle)
    candidates = [153, 135, 115, 100, 61, 85, 34, 28, 133, 30, 126, 31]
    for aid in candidates:
        a = db.get_asset(aid)
        im = cv2.imread(a["original_path"])
        h, w = im.shape[:2]
        br = im[h-200:h, w-200:w]
        cv2.imwrite(f"reports/validation/sparkle_debug/top_{aid}.png", br)
        print(f"Saved top_{aid}.png ({w}x{h})")

if __name__ == "__main__":
    main()
