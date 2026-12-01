import sys
import os
import sqlite3
import cv2
import numpy as np
from pathlib import Path
from rapidocr_onnxruntime import RapidOCR

sys.path.insert(0, os.path.abspath("."))
from core.database import db

def check_overlaps_machine_edge(cv_img, bx, by, bw, bh):
    h, w = cv_img.shape[:2]
    gray = cv2.cvtColor(cv_img[:, :, :3], cv2.COLOR_BGR2GRAY) if len(cv_img.shape) >= 3 else cv_img
    smooth = cv2.bilateralFilter(gray, 7, 50, 50)
    structural_edges = cv2.Canny(smooth, 50, 150)
    pad = 6
    x1, y1 = max(0, bx - pad), max(0, by - pad)
    x2, y2 = min(w, bx + bw + pad), min(h, by + bh + pad)
    roi_edges = structural_edges[y1:y2, x1:x2]
    perimeter_mask = np.zeros((y2 - y1, x2 - x1), dtype=np.uint8)
    cv2.rectangle(perimeter_mask, (0, 0), (x2 - x1 - 1, y2 - y1 - 1), 255, 2)
    edge_crossings = np.count_nonzero((roi_edges > 0) & (perimeter_mask > 0))
    top_m = gray[max(0, by - 12):by, x1:x2]
    bot_m = gray[by + bh:min(h, by + bh + 12), x1:x2]
    left_m = gray[y1:y2, max(0, bx - 12):bx]
    right_m = gray[y1:y2, bx + bw:min(w, bx + bw + 12)]
    margin_samples = [m.flatten() for m in (top_m, bot_m, left_m, right_m) if m.size > 0]
    margin_std = float(np.std(np.concatenate(margin_samples))) if margin_samples else 0.0
    return (edge_crossings > 14) or (margin_std > 28.0 and edge_crossings > 6)

def main():
    ocr = RapidOCR()
    out_dir = Path("reports/validation/text_inventory_crops")
    out_dir.mkdir(parents=True, exist_ok=True)

    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, filename, original_path, main_category, composition_type FROM assets WHERE parent_asset_id IS NULL ORDER BY id ASC")
        all_assets = [dict(r) for r in cur.fetchall()]

    print(f"Scanning ALL {len(all_assets)} originals with RapidOCR directly...", flush=True)
    inventory = []

    for idx_a, a in enumerate(all_assets, 1):
        aid = a["id"]
        fn = a["filename"]
        cat = str(a.get("main_category") or "").lower()
        if cat in ("ui", "user_interface"):
            continue

        p = a["original_path"]
        if not p or not Path(p).exists():
            continue
        img = cv2.imread(p)
        if img is None:
            continue
        h, w = img.shape[:2]

        try:
            res, _ = ocr(img)
        except Exception as e:
            continue

        if not res:
            continue

        hit_idx = 1
        for item in res:
            pts, text, conf = item[0], str(item[1]).strip(), float(item[2])
            if len(text) < 3 or conf < 0.50:
                continue

            xs = [pt[0] for pt in pts]
            ys = [pt[1] for pt in pts]
            bx = max(0, int(min(xs)))
            by = max(0, int(min(ys)))
            bw = min(w - bx, int(max(xs) - bx))
            bh = min(h - by, int(max(ys) - by))
            if bw < 8 or bh < 8:
                continue

            is_edge = check_overlaps_machine_edge(img, bx, by, bw, bh)
            loc_str = "machine_edge" if is_edge else "flat"

            # Save crop
            pad = 20
            y1, y2 = max(0, by - pad), min(h, by + bh + pad)
            x1, x2 = max(0, bx - pad), min(w, bx + bw + pad)
            crop = img[y1:y2, x1:x2]
            cpath = out_dir / f"text_inv_asset_{aid}_{hit_idx}.png"
            cv2.imwrite(str(cpath), crop)
            hit_idx += 1

            # Insert into ground_truth table for review queue
            try:
                db.record_candidate_review(
                    asset_id=aid,
                    candidate_type=f"text_{loc_str}",
                    crop_path=str(cpath),
                    user_label="pending",
                    box=(bx, by, bw, bh),
                    notes=f"RapidOCR: '{text}' (conf: {conf:.2f}) on {loc_str}",
                )
            except Exception:
                pass

            inventory.append({
                "asset_id": aid,
                "filename": fn,
                "text": text,
                "conf": conf,
                "box": (bx, by, bw, bh),
                "location": loc_str,
                "crop_path": str(cpath),
            })
            print(f"[{idx_a}/161] Hit on #{aid}: '{text}' ({loc_str}, conf={conf:.2f})", flush=True)

    print(f"\n=======================================================", flush=True)
    print(f"RAPIDOCR TEXT INVENTORY ACROSS ALL 161 ORIGINALS: {len(inventory)} detections", flush=True)
    print(f"=======================================================", flush=True)
    print(f"{'Idx':<4} | {'ID':<5} | {'Location':<13} | {'ROI':<18} | {'Conf':<6} | {'Text':<35} | {'Filename':<30}", flush=True)
    print("-" * 120, flush=True)
    for idx, item in enumerate(inventory, 1):
        roi_str = f"({item['box'][0]},{item['box'][1]},{item['box'][2]}x{item['box'][3]})"
        print(f"#{idx:<3} | #{item['asset_id']:<4} | {item['location']:<13} | {roi_str:<18} | {item['conf']:<6.2f} | {item['text'][:35]:<35} | {item['filename'][:30]:<30}", flush=True)

if __name__ == "__main__":
    main()
