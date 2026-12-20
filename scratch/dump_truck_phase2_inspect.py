"""
Phase 2 Deep Inspection Script for all 20 Dump Truck source PNGs.
Uses existing processor engines (checkerboard detector, RapidOCR text detector, Gemini sparkle watermark detector)
plus exact alpha-profile, wheel circularity, and edge-fringe metrics. Never modifies source files.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.transparency_engine import detect_checkerboard_background
from core.text_engine import TextDetectionEngine
from core.watermark_engine import WatermarkDetectionEngine

SRC_DIR = Path(r"C:\Users\sk\Downloads\construction vehicle\new dump truck assets parts")
PREP_ROOT = ROOT / "output" / "prepared_sprites" / "dump_truck"


def inspect_alpha_and_bg(rgba: np.ndarray):
    h, w = rgba.shape[:2]
    a = rgba[:, :, 3]
    rgb = rgba[:, :, :3]
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    zero_a = int(np.count_nonzero(a == 0))
    semi_a = int(np.count_nonzero((a > 0) & (a < 255)))
    full_a = int(np.count_nonzero(a == 255))
    total = h * w

    # Check if pixels inside alpha==255 contain white or grey/checkerboard perimeter
    # Inspect opaque pixels in corners/outer margin
    margin = max(16, int(min(h, w) * 0.04))
    border_mask = np.zeros((h, w), dtype=bool)
    border_mask[:margin, :] = True
    border_mask[-margin:, :] = True
    border_mask[:, :margin] = True
    border_mask[:, -margin:] = True
    border_opaque = int(np.count_nonzero(border_mask & (a > 10)))

    # Check opaque bounding box & near-white opaque edge pixels
    ys, xs = np.where(a > 10)
    if len(xs) > 0:
        bx1, by1, bx2, by2 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    else:
        bx1, by1, bx2, by2 = 0, 0, 0, 0

    # Check for baked checkerboard on RGB (composite onto white or check opaque pixels)
    is_cb_raw, cb_hits, cb_tones = detect_checkerboard_background(bgr)

    # Check if opaque pixels near the opaque contour boundary look like neutral light-gray/white halo or baked checker
    op_mask = a > 10
    k7 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    op_inner = cv2.erode(op_mask.astype(np.uint8), k7).astype(bool)
    op_rim = op_mask & ~op_inner
    rim_rgb = rgb[op_rim]
    if len(rim_rgb) > 0:
        rim_sat = np.max(rim_rgb, axis=1).astype(np.int16) - np.min(rim_rgb, axis=1).astype(np.int16)
        rim_mean_v = float(np.mean(rim_rgb))
        rim_neutral_light_frac = float(np.count_nonzero((rim_sat <= 14) & (np.min(rim_rgb, axis=1) >= 195))) / float(len(rim_rgb))
    else:
        rim_mean_v = 0.0
        rim_neutral_light_frac = 0.0

    # Check semi-transparent halo whiteness
    semi_mask = (a > 0) & (a < 255)
    semi_light_frac = 0.0
    if np.any(semi_mask):
        sr = rgb[semi_mask]
        ssat = np.max(sr, axis=1).astype(np.int16) - np.min(sr, axis=1).astype(np.int16)
        semi_light_frac = float(np.count_nonzero((ssat <= 18) & (np.min(sr, axis=1) >= 200))) / float(len(sr))

    return {
        "zero_alpha_pct": round(100.0 * zero_a / total, 2),
        "semi_alpha_pct": round(100.0 * semi_a / total, 2),
        "full_alpha_pct": round(100.0 * full_a / total, 2),
        "border_opaque_px": border_opaque,
        "bbox": [bx1, by1, bx2 - bx1, by2 - by1],
        "bbox_aspect": round((bx2 - bx1) / float(max(1, by2 - by1)), 3),
        "checkerboard_detected": bool(is_cb_raw),
        "checkerboard_hits": cb_hits,
        "checkerboard_tones": cb_tones,
        "rim_neutral_light_pct": round(100.0 * rim_neutral_light_frac, 2),
        "semi_light_pct": round(100.0 * semi_light_frac, 2),
    }


def main():
    txt_eng = TextDetectionEngine()
    wm_eng = WatermarkDetectionEngine()

    files = sorted([p for p in SRC_DIR.rglob("*") if p.is_file() and p.suffix.lower() == ".png"])
    results = []

    for idx, p in enumerate(files, start=1):
        with Image.open(p) as im:
            rgba = np.array(im.convert("RGBA"))
        bgr = cv2.cvtColor(rgba[:, :, :3], cv2.COLOR_RGB2BGR)
        info = inspect_alpha_and_bg(rgba)

        # Text & sparkle check on white-composited copy (simulates how pipeline sees it)
        a_f = rgba[:, :, 3:4].astype(np.float32) / 255.0
        comp_white = np.clip(bgr.astype(np.float32) * a_f + 255.0 * (1.0 - a_f), 0, 255).astype(np.uint8)
        ocr_cands, _, _, _ = txt_eng.detect_text(comp_white, skip_secondary=True)
        ocr_verified = [c.get("raw_ocr_text") for c in ocr_cands if c.get("ocr_verified")]
        wm_cands, wm_meta = wm_eng.detect_gemini_sparkles(comp_white)

        info["index"] = idx
        info["filename"] = p.name
        info["ocr_verified_texts"] = ocr_verified
        info["sparkle_hits"] = [
            {"corner": c.get("corner"), "score": c.get("ncc_score"), "bbox": [c.get("x"), c.get("y"), c.get("width"), c.get("height")]}
            for c in wm_cands
        ]
        results.append(info)
        print(
            f"[{idx:2d}] {p.name[:44]:44s} | a0={info['zero_alpha_pct']:5.1f}% semi={info['semi_alpha_pct']:4.1f}% "
            f"cb={str(info['checkerboard_detected']):5s} rimL={info['rim_neutral_light_pct']:4.1f}% "
            f"semiL={info['semi_light_pct']:4.1f}% bbox={info['bbox']} ar={info['bbox_aspect']:.2f} "
            f"ocr={ocr_verified} spk={len(wm_cands)}",
            flush=True,
        )

    out_p = PREP_ROOT / "metadata" / "phase2_inspection.json"
    out_p.write_text(json.dumps(results, indent=2), encoding="utf-8")

    # Build targeted high-res detail panels for key visual questions:
    # 1) Master Ref (#1) + Cabin (#18) + Dump Bed (#19) + Chassis (#20)
    # 2) #10 Front Tyre & #15 Rear Tyre on dark/light/red-highlight backgrounds to expose opaque halo/checkerboard
    # 3) #8 3-part sheet & edge/questionable items (#2, #3, #5, #7, #13, #16, #17)
    panels = []
    q_ids = [1, 10, 15, 8, 2, 3, 5, 7, 13, 16, 17, 18, 19, 9, 14]
    by_idx = {r["index"]: r for r in results}

    # Build two zoom inspection sheets:
    # Sheet A: #10, #15 (on solid magenta background to reveal ANY hidden opaque pixels/alpha=255 checkerboards!), plus #1, #18, #19, #20
    # Sheet B: #2, #3, #5, #7, #8 (full + 3 zoomed crops), #13, #16, #17, #9, #14
    def render_on_magenta(rgba_img, box=None, max_dim=480):
        sub = rgba_img
        if box:
            x, y, bw, bh = box
            x1 = max(0, x - 12); y1 = max(0, y - 12)
            x2 = min(rgba_img.shape[1], x + bw + 12); y2 = min(rgba_img.shape[0], y + bh + 12)
            sub = rgba_img[y1:y2, x1:x2]
        h, w = sub.shape[:2]
        sc = min(max_dim / float(max(1, w)), max_dim / float(max(1, h)))
        rw, rh = max(1, int(w * sc)), max(1, int(h * sc))
        rs = cv2.resize(sub, (rw, rh), interpolation=cv2.INTER_AREA)
        # Magenta checkerboard bg makes both white matte AND grey baked checker immediately visible
        yy, xx = np.indices((rh, rw))
        cb = (((yy // 12) + (xx // 12)) % 2) == 0
        bg = np.zeros((rh, rw, 3), dtype=np.float32)
        bg[cb] = (230, 50, 210)
        bg[~cb] = (140, 20, 130)
        a = rs[:, :, 3:4].astype(np.float32) / 255.0
        comp = np.clip(rs[:, :, :3].astype(np.float32) * a + bg * (1.0 - a), 0, 255).astype(np.uint8)
        return cv2.cvtColor(comp, cv2.COLOR_RGB2BGR)

    # Create inspection sheet 1: tyres (#10, #15) + main body parts (#1, #18, #19, #20)
    tiles_1 = []
    for fid in (1, 18, 19, 20, 10, 15):
        p = files[fid - 1]
        with Image.open(p) as im:
            rgba = np.array(im.convert("RGBA"))
        comp = render_on_magenta(rgba, max_dim=440)
        tile = np.full((500, 480, 3), 24, dtype=np.uint8)
        th, tw = comp.shape[:2]
        ox = (480 - tw) // 2
        oy = 12 + (440 - th) // 2
        tile[oy : oy + th, ox : ox + tw] = comp
        rec = by_idx[fid]
        cv2.putText(tile, f"[{fid}] {p.name[:42]}", (10, 472), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (240, 240, 240), 1)
        cv2.putText(tile, f"cb={rec['checkerboard_detected']} rimL={rec['rim_neutral_light_pct']}% bbox={rec['bbox']}", (10, 492), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (180, 200, 220), 1)
        tiles_1.append(tile)
    sheet1 = np.vstack([np.hstack(tiles_1[:3]), np.hstack(tiles_1[3:6])])
    cv2.imwrite(str(PREP_ROOT / "previews" / "phase2_inspect_main_and_tyres.png"), sheet1)

    # Create inspection sheet 2: #2, #3, #5, #6, #7, #8, #9, #11, #12, #13, #14, #16, #17 (plus cropped zoom)
    tiles_2 = []
    for fid in (2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 16, 17):
        p = files[fid - 1]
        with Image.open(p) as im:
            rgba = np.array(im.convert("RGBA"))
        rec = by_idx[fid]
        bx, by, bw, bh = rec["bbox"]
        comp = render_on_magenta(rgba, box=(bx, by, bw, bh) if bw > 0 else None, max_dim=360)
        tile = np.full((420, 400, 3), 24, dtype=np.uint8)
        th, tw = comp.shape[:2]
        ox = (400 - tw) // 2
        oy = 8 + (360 - th) // 2
        tile[oy : oy + th, ox : ox + tw] = comp
        cv2.putText(tile, f"[{fid}] {p.name[:40]}", (8, 392), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (240, 240, 240), 1)
        cv2.putText(tile, f"cb={rec['checkerboard_detected']} rimL={rec['rim_neutral_light_pct']}% ar={rec['bbox_aspect']}", (8, 411), cv2.FONT_HERSHEY_SIMPLEX, 0.37, (180, 200, 220), 1)
        tiles_2.append(tile)
    while len(tiles_2) % 4 != 0:
        tiles_2.append(np.full((420, 400, 3), 24, dtype=np.uint8))
    rows_2 = [np.hstack(tiles_2[i : i + 4]) for i in range(0, len(tiles_2), 4)]
    cv2.imwrite(str(PREP_ROOT / "previews" / "phase2_inspect_details_zoom.png"), np.vstack(rows_2))
    print("Saved Phase 2 magenta-backdrop zoom inspection sheets.")


if __name__ == "__main__":
    main()
