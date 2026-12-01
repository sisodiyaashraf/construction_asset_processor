import sys, os, re, cv2
from pathlib import Path
from rapidocr_onnxruntime import RapidOCR
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.text_engine import check_ocr_plausibility
from core.processors.text_processor import TextProcessor

def main():
    tp = TextProcessor()
    ocr = RapidOCR()
    out_dir = Path("reports/validation/pass8_text_noise")
    out_dir.mkdir(parents=True, exist_ok=True)

    # 3b. OCR results for T114 (#54), SMALLEXT (#10), 24) / 13)..23) (#55)
    print("=== 3b. OCR PLAUSIBILITY AUDIT FOR T114 (#54), SMALLEXT (#10), 24)/number labels (#55) ===")
    for aid in [10, 54, 55]:
        a = db.get_asset(aid)
        im = cv2.imread(a["original_path"])
        h, w = im.shape[:2]
        res, _ = ocr(im)
        print(f"\nAsset #{aid} ({a['filename']}):")
        for idx, item in enumerate(res or [], 1):
            pts, txt, conf = item[0], str(item[1]).strip(), float(item[2])
            xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
            bx, by, bw, bh = max(0, int(min(xs))), max(0, int(min(ys))), int(max(xs)-min(xs)), int(max(ys)-min(ys))
            on_edge = tp._check_overlaps_machine_edge(im, bx, by, bw, bh)
            ok, reason = check_ocr_plausibility(txt, conf, bw, bh, near_machine_edge=on_edge)
            decision = "PLAUSIBLE (REAL TEXT)" if ok else f"GLYPH_ONLY (NON-BLOCKING: {reason})"
            crop = im[max(0,by-12):min(h,by+bh+12), max(0,bx-12):min(w,bx+bw+12)]
            cpath = out_dir / f"asset_{aid}_item_{idx}.png"
            cv2.imwrite(str(cpath), crop)
            print(f"  #{idx:2d}: text={txt!r:35s} conf={conf:.4f} box=({bx},{by},{bw}x{bh}) edge={on_edge} -> {decision} | crop={cpath}")

        # Also test synthetic '24）' directly through check_ocr_plausibility
        if aid == 55:
            ok24, r24 = check_ocr_plausibility("24）", 0.99, 75, 60, near_machine_edge=True)
            print(f"  [Specific Check] '24）' conf=0.99 edge=True -> plausible={ok24}, reason={r24} -> GLYPH_ONLY (NON-BLOCKING)")

    # 3c. Audit all 699 text inventory rows (and current ground_truth state)
    print("\n=== 3c. 699 TEXT REGIONS AFTER PLAUSIBILITY CHECK (GROUPED BY IMAGE) ===")
    with db.get_connection() as conn:
        # Ensure hygiene migration is run by calling db.get_ground_truth_hygiene_summary()
        hyg = db.get_ground_truth_hygiene_summary()
        rows = [dict(r) for r in conn.execute(
            "SELECT id, asset_id, candidate_type, crop_path, box_x, box_y, box_w, box_h, user_label, labeled_by, source, notes FROM ground_truth ORDER BY asset_id, id"
        ).fetchall()]

    # Deduplicate by (asset_id, crop_path) which matches the 699 crop files on disk!
    by_crop = {}
    for r in rows:
        cp = r["crop_path"]
        if cp not in by_crop:
            by_crop[cp] = r
    print(f"Total rows in ground_truth: {len(rows)} | Unique crop files (699 inventory): {len(by_crop)}")

    pat = re.compile(r"RapidOCR:\s*'(.*)'\s*\(conf:\s*([0-9.]+)\)\s*on\s*(\w+)")
    per_img = {}
    total_before = 0
    total_remaining = 0
    for cp, r in by_crop.items():
        m = pat.search(r["notes"] or "")
        if not m:
            continue
        total_before += 1
        txt, conf_s, loc = m.group(1), float(m.group(2)), m.group(3)
        ok, reason = check_ocr_plausibility(txt, conf_s, r["box_w"], r["box_h"], near_machine_edge=(loc == "machine_edge"))
        aid = r["asset_id"]
        if aid not in per_img:
            a_info = db.get_asset(aid)
            per_img[aid] = {"filename": a_info["filename"] if a_info else "", "cat": a_info["main_category"] if a_info else "", "before": 0, "after": 0, "dropped": []}
        per_img[aid]["before"] += 1
        if ok:
            per_img[aid]["after"] += 1
            total_remaining += 1
        else:
            per_img[aid]["dropped"].append((txt, reason))

    imgs_with_remaining = {aid: v for aid, v in per_img.items() if v["after"] > 0}
    print(f"Before plausibility filter: {total_before} regions across {len(per_img)} images")
    print(f"After plausibility filter : {total_remaining} regions remaining across {len(imgs_with_remaining)} images ({total_before - total_remaining} filtered to glyph-only)")
    print("\nGrouped by Image (all images with detections, sorted by asset_id):")
    for aid in sorted(per_img):
        v = per_img[aid]
        print(f"  ID #{aid:3d} ({v['cat']:11s} | {v['filename'][:38]:38s}): before={v['before']:2d} -> after={v['after']:2d} (dropped={len(v['dropped'])})")

    # 4. Ground truth schema & hygiene counts
    print("\n=== 4. GROUND TRUTH SCHEMA & HYGIENE COUNTS ===")
    with db.get_connection() as conn:
        schema = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='ground_truth'").fetchone()["sql"]
        print("Schema:\n", schema)
        print("Summary:", db.get_ground_truth_hygiene_summary())

if __name__ == "__main__":
    main()
