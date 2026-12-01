import sys, os, cv2
from pathlib import Path
from rapidocr_onnxruntime import RapidOCR
sys.path.insert(0, os.path.abspath("."))
from core.database import db

ocr = RapidOCR()
out_dir = Path("reports/validation/text_noise_debug")
out_dir.mkdir(parents=True, exist_ok=True)

for aid in [10, 54, 55]:
    a = db.get_asset(aid)
    img = cv2.imread(a["original_path"])
    res, _ = ocr(img)
    print(f"\n=== Raw RapidOCR on Asset #{aid} ({a['filename']}) ===")
    for idx, item in enumerate(res or [], 1):
        pts, txt, conf = item[0], item[1], item[2]
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        bx, by, bw, bh = int(min(xs)), int(min(ys)), int(max(xs)-min(xs)), int(max(ys)-min(ys))
        print(f"  #{idx:2d}: text={txt!r:35s} | conf={conf:.4f} | box=({bx},{by},{bw}x{bh})")
        crop = img[max(0,by-15):min(img.shape[0],by+bh+15), max(0,bx-15):min(img.shape[1],bx+bw+15)]
        cv2.imwrite(str(out_dir / f"asset_{aid}_ocr_{idx}.png"), crop)

for aid in [51, 54, 62, 125]:
    a = db.get_asset(aid)
    im = cv2.imread(a["original_path"])
    h, w = im.shape[:2]
    cv2.imwrite(f"reports/validation/sparkle_debug/br220_{aid}.png", im[h-220:h, w-220:w])
