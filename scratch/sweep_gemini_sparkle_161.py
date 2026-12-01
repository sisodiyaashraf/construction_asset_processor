import sys
import os
import sqlite3
import cv2
import numpy as np
from pathlib import Path

sys.path.insert(0, os.path.abspath("."))
from core.database import db

# Load or define normalized sparkle template
def get_sparkle_template():
    # 25x25 idealized 4-pointed star kernel normalized [-1, 1]
    sz = 25
    mid = sz // 2
    tpl = np.zeros((sz, sz), dtype=np.float32)
    r = mid - 1
    for y in range(sz):
        for x in range(sz):
            dx = abs(x - mid) / float(r)
            dy = abs(y - mid) / float(r)
            if (dx**0.65 + dy**0.65) <= 1.0:
                tpl[y, x] = 1.0
            else:
                tpl[y, x] = -0.5
    return tpl

class GeminiSparkleDetector:
    def __init__(self):
        self.tpl = get_sparkle_template()
        self.th, self.tw = self.tpl.shape[:2]

    def detect_in_image(self, img_bgr: np.ndarray):
        if img_bgr is None or img_bgr.size == 0:
            return []
        h, w = img_bgr.shape[:2]
        gray = cv2.cvtColor(img_bgr[:, :, :3], cv2.COLOR_BGR2GRAY) if len(img_bgr.shape) >= 3 else img_bgr

        # Four corners (within 240px margin)
        corners = [
            ("BR", max(0, w - 240), max(0, h - 240), w, h),
            ("BL", 0, max(0, h - 240), min(w, 240), h),
            ("TR", max(0, w - 240), 0, w, min(h, 240)),
            ("TL", 0, 0, min(w, 240), min(h, 240)),
        ]

        hits = []
        for cname, x1, y1, x2, y2 in corners:
            roi = gray[y1:y2, x1:x2]
            if roi.shape[0] < 35 or roi.shape[1] < 35:
                continue

            med_bg = np.median(roi)
            diff = cv2.absdiff(roi, int(med_bg))
            _, thresh = cv2.threshold(diff, 28, 255, cv2.THRESH_BINARY)
            cnts, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            for cnt in cnts:
                bx, by, bw, bh = cv2.boundingRect(cnt)
                # Cap size ~16-65 px as specified
                if 15 <= bw <= 65 and 15 <= bh <= 65:
                    aspect = float(bw) / float(max(1, bh))
                    if 0.65 <= aspect <= 1.55:
                        ca = cv2.contourArea(cnt)
                        if ca < 50:
                            continue
                        # Margin contrast check
                        roi_patch = roi[by:by+bh, bx:bx+bw]
                        contrast = float(np.max(roi_patch) - np.min(roi_patch))
                        if contrast < 35.0:
                            continue

                        # Check distance from outer image corner (must be within corner zone, not touching extreme edge)
                        if bx < 2 or by < 2 or (bx + bw) > (x2 - x1 - 2) or (by + bh) > (y2 - y1 - 2):
                            continue

                        # Symmetry & template correlation
                        # Resize patch to template size for correlation
                        patch_resized = cv2.resize(roi_patch, (self.tw, self.th)).astype(np.float32)
                        patch_norm = patch_resized - np.mean(patch_resized)
                        std = np.std(patch_norm)
                        if std > 1e-3:
                            patch_norm /= std
                            corr_pos = float(np.sum(patch_norm * self.tpl)) / float(self.tw * self.th)
                            corr_neg = float(np.sum(-patch_norm * self.tpl)) / float(self.tw * self.th)
                            match_score = max(corr_pos, corr_neg)
                        else:
                            match_score = 0.0

                        # Star symmetry check (horizontal & vertical flips)
                        h_flip = np.mean(np.abs(patch_resized - np.fliplr(patch_resized)))
                        v_flip = np.mean(np.abs(patch_resized - np.flipud(patch_resized)))
                        sym_score = max(0.0, 1.0 - (h_flip + v_flip) / float(max(1.0, contrast)))

                        # Candidate confirmed if symmetry and contrast match sparkle geometry
                        if (match_score >= 0.28 or sym_score >= 0.65) and contrast >= 35.0:
                            gx = x1 + bx
                            gy = y1 + by
                            hits.append({
                                "corner": cname,
                                "box": (gx, gy, bw, bh),
                                "contrast": round(contrast, 1),
                                "aspect": round(aspect, 2),
                                "match_score": round(match_score, 3),
                                "sym_score": round(sym_score, 2),
                            })
        return hits

def main():
    detector = GeminiSparkleDetector()
    out_dir = Path("reports/validation/sparkle_sweep")
    out_dir.mkdir(parents=True, exist_ok=True)

    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, filename, original_path, width, height FROM assets WHERE parent_asset_id IS NULL ORDER BY id ASC")
        all_assets = [dict(r) for r in cur.fetchall()]

    print(f"Sweeping ALL {len(all_assets)} originals for Gemini sparkle in 4 corners...")
    all_hits = []

    for a in all_assets:
        aid = a["id"]
        fn = a["filename"]
        p = a["original_path"]
        if not p or not Path(p).exists():
            continue
        img = cv2.imread(p)
        if img is None:
            continue

        cands = detector.detect_in_image(img)
        for idx, c in enumerate(cands, 1):
            gx, gy, bw, bh = c["box"]
            pad = 20
            h, w = img.shape[:2]
            y1, y2 = max(0, gy - pad), min(h, gy + bh + pad)
            x1, x2 = max(0, gx - pad), min(w, gx + bw + pad)
            crop = img[y1:y2, x1:x2]
            cpath = out_dir / f"hit_asset_{aid}_{c['corner']}_{idx}.png"
            cv2.imwrite(str(cpath), crop)

            all_hits.append({
                "asset_id": aid,
                "filename": fn,
                "corner": c["corner"],
                "box": c["box"],
                "contrast": c["contrast"],
                "match_score": c["match_score"],
                "sym_score": c["sym_score"],
                "crop_path": str(cpath),
            })

    print(f"\n=======================================================")
    print(f"TOTAL GEMINI SPARKLE HITS ACROSS ALL 161 ORIGINALS: {len(all_hits)}")
    print(f"=======================================================")
    print(f"{'Hit':<4} | {'ID':<5} | {'Corner':<7} | {'ROI':<18} | {'Contrast':<9} | {'Score':<7} | {'Symmetry':<9} | {'Filename':<35}")
    print("-" * 110)
    for idx, h in enumerate(all_hits, 1):
        roi_str = f"({h['box'][0]},{h['box'][1]},{h['box'][2]}x{h['box'][3]})"
        print(f"#{idx:<3} | #{h['asset_id']:<4} | {h['corner']:<7} | {roi_str:<18} | {h['contrast']:<9.1f} | {h['match_score']:<7.3f} | {h['sym_score']:<9.2f} | {h['filename'][:35]:<35}")

    # Build Contact Sheet of all hits
    if all_hits:
        cell_w, cell_h = 240, 240
        cols = 5
        rows = (len(all_hits) + cols - 1) // cols
        sheet = np.full((rows * cell_h, cols * cell_w, 3), 240, dtype=np.uint8)

        for i, h in enumerate(all_hits):
            r = i // cols
            c = i % cols
            xb = c * cell_w
            yb = r * cell_h

            crop = cv2.imread(h["crop_path"])
            if crop is not None:
                ih, iw = crop.shape[:2]
                scale = min((cell_w - 30) / float(iw), (cell_h - 60) / float(ih))
                nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
                resized = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA)

                px = xb + (cell_w - nw) // 2
                py = yb + 30 + (cell_h - 60 - nh) // 2
                sheet[py:py+nh, px:px+nw] = resized

            cv2.rectangle(sheet, (xb + 4, yb + 4), (xb + cell_w - 4, yb + cell_h - 4), (200, 200, 200), 1)
            cv2.putText(sheet, f"#{i+1}: Asset #{h['asset_id']} ({h['corner']})", (xb + 8, yb + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (10, 10, 10), 1)
            cv2.putText(sheet, f"Score: {h['match_score']:.2f} | Ctr: {h['contrast']:.0f}", (xb + 8, yb + cell_h - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (50, 50, 50), 1)

        sheet_file = Path("reports/validation/contact_sheet_sparkle_sweep_161.png")
        cv2.imwrite(str(sheet_file), sheet)
        print(f"\nContact sheet saved to {sheet_file}")

if __name__ == "__main__":
    main()
