import tempfile, time, sys
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0, ".")
from core.text_engine import TextDetectionEngine

eng = TextDetectionEngine()
# Test on ID 54 original bytes (no fresh 40 touched!)
img_path = Path("excavater/other images/Gemini_Generated_Image_84bky384bky384bk.png")
t0 = time.perf_counter()
r1, _, m1, _ = eng.detect_text(img_path)
t_cold = time.perf_counter() - t0

t1 = time.perf_counter()
r2, _, m2, _ = eng.detect_text(img_path)
t_warm = time.perf_counter() - t1

print(f"OCR Cold: {t_cold:.3f}s ({len(r1)} cands) | OCR Warm (same SHA-256): {t_warm:.4f}s ({len(r2)} cands) | Identical: {r1 == r2}")

# Modify 1 pixel -> SHA-256 MUST change & miss cache cleanly
img = cv2.imread(str(img_path))
img[0, 0, 0] = (int(img[0, 0, 0]) + 1) % 256
with tempfile.TemporaryDirectory() as tmpd:
    mod_p = Path(tmpd) / "mod_1px.png"
    cv2.imwrite(str(mod_p), img)
    t2 = time.perf_counter()
    r3, _, _, _ = eng.detect_text(mod_p)
    t_mut = time.perf_counter() - t2
    # Clean temporary test key out of cache so only real catalog hashes stay in data/ocr_cache.json
    sha_mod = eng._compute_image_sha256(mod_p, img)
    eng._ocr_cache.pop(f"RapidOCR:1.4.4:{sha_mod}", None)
    eng._save_ocr_cache()
print(f"1-pixel mutated image bypassed cache cleanly in {t_mut:.3f}s (cands={len(r3)})")
