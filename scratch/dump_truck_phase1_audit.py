"""
Phase 1: Source Image Discovery, Metadata Audit, Duplicate/Collage Detection, and Visual Contact Sheet
for Dump Truck assets in C:/Users/sk/Downloads/construction vehicle/new dump truck assets parts.
Strictly read-only on source files. Copies originals non-destructively to output/prepared_sprites/dump_truck/source_images/.
"""
import hashlib
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = Path(r"C:\Users\sk\Downloads\construction vehicle\new dump truck assets parts")
PREP_ROOT = ROOT / "output" / "prepared_sprites" / "dump_truck"
SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def compute_sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def main():
    for sub in ("source_images", "cleaned", "approved", "needs_review", "rejected", "previews", "metadata", "export_package"):
        (PREP_ROOT / sub).mkdir(parents=True, exist_ok=True)

    all_files = sorted([p for p in SRC_DIR.rglob("*") if p.is_file()])
    supported = [p for p in all_files if p.suffix.lower() in SUPPORTED_EXTS]
    unsupported = [str(p) for p in all_files if p.suffix.lower() not in SUPPORTED_EXTS]

    print(f"Total files found: {len(all_files)} | Supported images: {len(supported)} | Unsupported: {unsupported}")

    records = []
    by_hash = defaultdict(list)

    for idx, src_p in enumerate(supported, start=1):
        rel = src_p.relative_to(SRC_DIR)
        sha = compute_sha256(src_p)
        by_hash[sha].append(str(rel))

        # Copy untouched original into source_images/
        copy_dst = PREP_ROOT / "source_images" / rel
        copy_dst.parent.mkdir(parents=True, exist_ok=True)
        if not copy_dst.exists():
            shutil.copy2(src_p, copy_dst)

        with Image.open(src_p) as im:
            w, h = im.size
            fmt = im.format or src_p.suffix.lstrip(".").upper()
            mode = im.mode
            has_alpha = "A" in mode or ("transparency" in im.info)
            rgba = np.array(im.convert("RGBA"))

        alpha = rgba[:, :, 3]
        pct_transparent = round(100.0 * float(np.count_nonzero(alpha < 10)) / float(max(1, w * h)), 2)
        pct_opaque = round(100.0 * float(np.count_nonzero(alpha > 245)) / float(max(1, w * h)), 2)

        # Quick white-matte connected-component probe on RGB to see multiple components / collages
        rgb = rgba[:, :, :3]
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        non_bg = ((gray < 245) | (np.max(rgb, axis=2) - np.min(rgb, axis=2) > 15)) & (alpha > 10)
        k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        closed = cv2.morphologyEx(non_bg.astype(np.uint8) * 255, cv2.MORPH_CLOSE, k5)
        n_lbl, _, stats, _ = cv2.connectedComponentsWithStats(closed, connectivity=8)
        sig_boxes = []
        for l_i in range(1, n_lbl):
            x, y, bw, bh, area = [int(v) for v in stats[l_i]]
            if area >= max(150, int(w * h * 0.002)):
                sig_boxes.append((x, y, bw, bh, area))

        rec = {
            "index": idx,
            "original_filename": src_p.name,
            "relative_path": str(rel),
            "source_path": str(src_p),
            "width": w,
            "height": h,
            "format": fmt,
            "color_mode": mode,
            "has_alpha": bool(has_alpha),
            "pct_transparent": pct_transparent,
            "pct_opaque": pct_opaque,
            "file_size_bytes": src_p.stat().st_size,
            "sha256": sha,
            "rough_components_count": len(sig_boxes),
            "rough_boxes": sig_boxes,
        }
        records.append(rec)
        print(
            f"[{idx:2d}] {src_p.name:60s} | {w:4d}x{h:4d} | {fmt:4s} | {mode:4s} | alpha={str(has_alpha):5s} "
            f"(tr={pct_transparent:5.1f}%) | {src_p.stat().st_size//1024:4d}KB | comps={len(sig_boxes)}"
        )

    dups = {h: names for h, names in by_hash.items() if len(names) > 1}
    print(f"\nExact SHA-256 duplicates: {dups if dups else 'None'}")

    audit_path = PREP_ROOT / "metadata" / "phase1_source_audit.json"
    audit_path.write_text(json.dumps({"records": records, "exact_duplicates": dups}, indent=2), encoding="utf-8")

    # Generate visual contact sheet of ALL source images (scaled onto neutral medium gray + thin frame so white backgrounds stand out clearly)
    cols = 4
    tw, th = 420, 320
    rows_cnt = (len(records) + cols - 1) // cols
    canvas = np.full((rows_cnt * th, cols * tw, 3), 40, dtype=np.uint8)

    for i, rec in enumerate(records):
        r = i // cols
        c = i % cols
        x0, y0 = c * tw, r * th
        with Image.open(rec["source_path"]) as im:
            im_rgba = np.array(im.convert("RGBA"))
        # Composite onto checker for transparent or show white bg visibly against dark frame
        iw, ih = im_rgba.shape[1], im_rgba.shape[0]
        box_w, box_h = tw - 24, 235
        sc = min(box_w / float(iw), box_h / float(ih))
        rw, rh = max(1, int(iw * sc)), max(1, int(ih * sc))
        rs = cv2.resize(im_rgba, (rw, rh), interpolation=cv2.INTER_AREA)

        yy, xx = np.indices((rh, rw))
        cb = (((yy // 10) + (xx // 10)) % 2) == 0
        bg = np.where(cb[:, :, None], 210, 175).astype(np.float32)
        a = rs[:, :, 3:4].astype(np.float32) / 255.0
        comp_rgb = np.clip(rs[:, :, :3].astype(np.float32) * a + bg * (1.0 - a), 0, 255).astype(np.uint8)
        comp_bgr = cv2.cvtColor(comp_rgb, cv2.COLOR_RGB2BGR)

        dx = x0 + 12 + (box_w - rw) // 2
        dy = y0 + 10 + (box_h - rh) // 2
        canvas[dy : dy + rh, dx : dx + rw] = comp_bgr
        cv2.rectangle(canvas, (dx - 1, dy - 1), (dx + rw, dy + rh), (110, 118, 129), 1)

        fn_disp = rec["original_filename"]
        if len(fn_disp) > 46:
            fn_disp = fn_disp[:43] + "..."
        cv2.putText(canvas, f"[{rec['index']}] {fn_disp}", (x0 + 12, y0 + 266), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (240, 244, 248), 1)
        info_txt = f"{rec['width']}x{rec['height']} {rec['format']} {rec['color_mode']} tr={rec['pct_transparent']}% comps={rec['rough_components_count']}"
        cv2.putText(canvas, info_txt, (x0 + 12, y0 + 288), cv2.FONT_HERSHEY_SIMPLEX, 0.39, (165, 180, 200), 1)
        if len(rec["original_filename"]) > 46:
            cv2.putText(canvas, rec["original_filename"][43:90], (x0 + 12, y0 + 306), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (195, 205, 220), 1)

    sheet_path = PREP_ROOT / "previews" / "phase1_source_contact_sheet.png"
    cv2.imwrite(str(sheet_path), canvas)
    print(f"Saved source contact sheet: {sheet_path}")
    print(f"Saved Phase 1 audit JSON: {audit_path}")


if __name__ == "__main__":
    main()
