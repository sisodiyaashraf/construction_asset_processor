import sys, os, cv2, numpy as np
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.watermark_engine import WatermarkDetectionEngine
from scratch.sweep_gemini_sparkle_161 import GeminiSparkleDetector

def main():
    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        print("Tables:", [r[0] for r in cur.fetchall()])
        for aid in [31, 124]:
            cur.execute("SELECT * FROM watermark_regions WHERE asset_id = ?", (aid,))
            print(f"DB watermark_regions for #{aid}:", [dict(r) for r in cur.fetchall()])

    eng = WatermarkDetectionEngine()
    sd = GeminiSparkleDetector()
    out_dir = Path("reports/validation/sparkle_debug")
    out_dir.mkdir(parents=True, exist_ok=True)

    for aid in [3, 29, 31, 52, 53, 65, 124, 159]:
        a = db.get_asset(aid)
        p = a["original_path"]
        img = cv2.imread(p)
        h, w = img.shape[:2]
        # Save bottom-right 250x250 crop
        br = img[h-250:h, w-250:w].copy()
        cv2.imwrite(str(out_dir / f"asset_{aid}_br_250.png"), br)
        if aid in (31, 124):
            cands, _, _, _ = eng.detect_watermarks(p)
            scands = sd.detect_in_image(img)
            print(f"\n=== Asset #{aid} ({w}x{h}) ===")
            print(f"WatermarkDetectionEngine ({len(cands)}):")
            for c in cands: print(" ", c)
            print(f"GeminiSparkleDetector ({len(scands)}):")
            for c in scands: print(" ", c)

if __name__ == "__main__":
    main()
