import sys
import os
import sqlite3
import cv2
import numpy as np
from pathlib import Path
from skimage.metrics import structural_similarity as ssim

sys.path.insert(0, os.path.abspath("."))
from core.database import db

def extract_content_crop(img_bgr: np.ndarray) -> np.ndarray:
    if img_bgr is None or img_bgr.size == 0:
        return np.zeros((256, 256), dtype=np.uint8)
    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if len(img_bgr.shape) >= 3 else img_bgr

    # Sample border pixels to detect background color
    top = gray[:max(2, int(h * 0.02)), :]
    bot = gray[-max(2, int(h * 0.02)):, :]
    left = gray[:, :max(2, int(w * 0.02))]
    right = gray[:, -max(2, int(w * 0.02)):]
    borders = np.concatenate([top.flatten(), bot.flatten(), left.flatten(), right.flatten()])
    bg_val = int(np.median(borders))

    diff = cv2.absdiff(gray, bg_val)
    pts = np.argwhere(diff > 22)
    if len(pts) > 200:
        y1, x1 = pts.min(axis=0)
        y2, x2 = pts.max(axis=0)
        pad = 6
        y1, y2 = max(0, y1 - pad), min(h, y2 + pad)
        x1, x2 = max(0, x1 - pad), min(w, x2 + pad)
        crop = gray[y1:y2, x1:x2]
    else:
        crop = gray

    return cv2.resize(crop, (256, 256), interpolation=cv2.INTER_AREA)

def main():
    out_dir = Path("reports/validation")
    out_dir.mkdir(parents=True, exist_ok=True)

    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, filename, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL ORDER BY id ASC")
        all_assets = [dict(r) for r in cur.fetchall()]

    print(f"Extracting content regions for {len(all_assets)} assets...")
    crops = {}
    for a in all_assets:
        aid = a["id"]
        p = a["original_path"]
        if p and Path(p).exists():
            img = cv2.imread(p)
            if img is not None:
                crops[aid] = {
                    "crop_gray": extract_content_crop(img),
                    "filename": a["filename"],
                    "path": p,
                    "sha": a.get("file_hash", ""),
                }

    print(f"Successfully processed {len(crops)} asset content regions. Comparing all pairs via SSIM...")
    flagged_pairs = []
    aids = sorted(crops.keys())

    for i in range(len(aids)):
        id1 = aids[i]
        c1 = crops[id1]["crop_gray"]
        sha1 = crops[id1]["sha"]
        for j in range(i + 1, len(aids)):
            id2 = aids[j]
            c2 = crops[id2]["crop_gray"]
            sha2 = crops[id2]["sha"]

            is_exact = (sha1 == sha2 and len(sha1) > 10)
            mse = np.mean((c1.astype(np.float32) - c2.astype(np.float32)) ** 2)

            if is_exact:
                score = 1.0
                flagged_pairs.append({
                    "id1": id1, "fn1": crops[id1]["filename"],
                    "id2": id2, "fn2": crops[id2]["filename"],
                    "ssim": 1.0, "type": "EXACT_SHA256",
                })
            elif mse < 900:
                score = float(ssim(c1, c2))
                if score >= 0.88:
                    flagged_pairs.append({
                        "id1": id1, "fn1": crops[id1]["filename"],
                        "id2": id2, "fn2": crops[id2]["filename"],
                        "ssim": round(score, 4), "type": "NEAR_DUPLICATE_SSIM",
                    })

    print(f"\n=======================================================")
    print(f"CONTENT-CROP SSIM DEDUPE RESULTS: {len(flagged_pairs)} Flagged Pairs across 161 Assets")
    print(f"=======================================================")
    print(f"{'Idx':<4} | {'Asset 1':<10} | {'Asset 2':<10} | {'SSIM Score':<12} | {'Duplicate Type':<22} | {'Filenames':<50}")
    print("-" * 115)

    for idx, p in enumerate(flagged_pairs, 1):
        fn_pair = f"{p['fn1'][:22]} vs {p['fn2'][:22]}"
        print(f"#{idx:<3} | #{p['id1']:<9} | #{p['id2']:<9} | {p['ssim']:<12.4f} | {p['type']:<22} | {fn_pair:<50}")

    # Specific re-test for #29 vs #159 and #52 vs #53
    print("\n--- SPECIFIC TARGET PAIR RE-TESTS ---")
    for pair in [(29, 159), (52, 53)]:
        id1, id2 = pair
        if id1 in crops and id2 in crops:
            c1 = crops[id1]["crop_gray"]
            c2 = crops[id2]["crop_gray"]
            score = float(ssim(c1, c2))
            sha_match = (crops[id1]["sha"] == crops[id2]["sha"])
            print(f"Pair #{id1} vs #{id2}: Content SSIM = {score:.4f} | Exact SHA Match = {sha_match}")
            print(f"  #{id1}: {crops[id1]['filename']}")
            print(f"  #{id2}: {crops[id2]['filename']}")

    # Build Side-by-Side Contact Sheet for all flagged pairs
    if flagged_pairs:
        target_h = 240
        target_w = 480
        cols = 2
        rows = (len(flagged_pairs) + cols - 1) // cols
        sheet = np.full((rows * target_h, cols * target_w, 3), 245, dtype=np.uint8)

        for i, pair in enumerate(flagged_pairs):
            r = i // cols
            c = i % cols
            xb = c * target_w
            yb = r * target_h

            p1 = crops[pair["id1"]]["path"]
            p2 = crops[pair["id2"]]["path"]
            img1 = cv2.imread(p1)
            img2 = cv2.imread(p2)

            if img1 is not None and img2 is not None:
                # Resize each to half-cell
                hw = (target_w - 30) // 2
                hh = target_h - 60
                r1 = cv2.resize(img1, (hw, hh), interpolation=cv2.INTER_AREA)
                r2 = cv2.resize(img2, (hw, hh), interpolation=cv2.INTER_AREA)
                sep = np.zeros((hh, 4, 3), dtype=np.uint8)
                sep[:, :] = [0, 165, 255]
                combined = np.hstack([r1, sep, r2])
                sheet[yb+30:yb+30+hh, xb+10:xb+10+combined.shape[1]] = combined

            cv2.rectangle(sheet, (xb+4, yb+4), (xb+target_w-4, yb+target_h-4), (200, 200, 200), 1)
            title = f"#{pair['id1']} vs #{pair['id2']} | SSIM: {pair['ssim']:.3f} ({pair['type']})"
            cv2.putText(sheet, title, (xb+10, yb+20), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (20, 20, 20), 1)

        cs_path = out_dir / "contact_sheet_content_ssim_duplicates.png"
        cv2.imwrite(str(cs_path), sheet)
        print(f"\nSide-by-side duplicate contact sheet saved to {cs_path}")

if __name__ == "__main__":
    main()
