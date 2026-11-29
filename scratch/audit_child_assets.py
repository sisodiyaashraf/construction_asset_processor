import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os, json
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from core.database import db
from core.processors.splitter_processor import SplitterProcessor

splitter = SplitterProcessor()
out_dir = Path("reports/validation")
out_dir.mkdir(parents=True, exist_ok=True)

def create_checkerboard(width, height, check_size=12):
    bg = Image.new("RGBA", (width, height), (240, 240, 240, 255))
    draw = ImageDraw.Draw(bg)
    for y in range(0, height, check_size):
        for x in range(0, width, check_size):
            if ((x // check_size) + (y // check_size)) % 2 == 0:
                draw.rectangle([x, y, x + check_size - 1, y + check_size - 1], fill=(215, 215, 215, 255))
    return bg

audit_results = {}

for aid in [52, 53, 55, 10]:
    row = db.get_asset(aid)
    if not row:
        continue

    # Reset current_path to original_path for clean test
    row["current_path"] = row["original_path"]
    filename = row["filename"]
    res = splitter.run(row)
    children = res.metadata.get("child_assets", [])
    discarded = res.metadata.get("discarded_fragments", 0)

    # Inspect each child for white halo, cut-off edges, confidence
    child_records = []
    for c in children:
        child_p = c.get("final_path") or c.get("raw_cutout_path")
        arr = cv2.imread(child_p, cv2.IMREAD_UNCHANGED)
        h, w = arr.shape[:2]

        # Check cut-off edges: non-zero alpha touching borders
        has_alpha = len(arr.shape) == 3 and arr.shape[2] == 4
        cut_off_edges = False
        white_halo = False
        if has_alpha:
            alpha = arr[:, :, 3]
            # Border touching pixels
            border_alpha = np.concatenate([alpha[0, :], alpha[-1, :], alpha[:, 0], alpha[:, -1]])
            if np.count_nonzero(border_alpha > 50) > (len(border_alpha) * 0.05):
                cut_off_edges = True

            # White halo check: semi-transparent pixels with high RGB brightness
            semi_trans = (alpha > 20) & (alpha < 240)
            if np.count_nonzero(semi_trans) > 0:
                rgb_semi = arr[:, :, :3][semi_trans]
                if np.mean(rgb_semi) > 230:
                    white_halo = True

        child_item = {
            "index": c["index"],
            "child_id": c.get("child_id"),
            "size": f"{w}x{h}",
            "is_white_bg": c.get("is_white_bg"),
            "bg_removed": c.get("bg_removed"),
            "has_alpha": has_alpha,
            "cut_off_edges": cut_off_edges,
            "white_halo": white_halo,
            "verdict": c.get("verdict"),
            "confidence": round(float(c.get("confidence", 90.0)), 1),
            "final_path": child_p,
        }
        child_records.append(child_item)

    audit_results[aid] = {
        "filename": filename,
        "expected_count": 16 if aid in (52, 53) else (10 if aid == 55 else 6),
        "actual_count": len(children),
        "discarded_fragments": discarded,
        "children": child_records,
    }

    # Generate new contact sheet
    cols = 4 if len(children) <= 8 else 5
    rows = (len(children) + cols - 1) // cols
    cell_w = 260
    cell_h = 280
    thumb_size = (240, 180)
    margin = 25
    header_h = 70

    sheet_w = margin * 2 + cols * cell_w
    sheet_h = margin * 2 + header_h + rows * cell_h

    sheet = Image.new("RGBA", (sheet_w, sheet_h), (30, 32, 38, 255))
    draw = ImageDraw.Draw(sheet)

    title_text = f"Asset #{aid}: {filename} — Contact Sheet ({len(children)} Cutouts, Expected: {audit_results[aid]['expected_count']})"
    draw.text((margin, margin), title_text, fill=(240, 240, 240, 255))
    subtitle_text = f"Splitter Verdict: {res.recommended_verdict} | Processed via Narrow-Neck Watershed, BG Removal, Alpha Trimming & QA"
    draw.text((margin, margin + 28), subtitle_text, fill=(160, 175, 200, 255))

    for idx, c in enumerate(child_records):
        r = idx // cols
        col = idx % cols
        x0 = margin + col * cell_w
        y0 = margin + header_h + r * cell_h

        draw.rectangle([x0 + 4, y0 + 4, x0 + cell_w - 6, y0 + cell_h - 6], fill=(42, 46, 56, 255), outline=(65, 72, 88, 255), width=1)

        img_path = c.get("final_path")
        if img_path and os.path.exists(img_path):
            try:
                c_img = Image.open(img_path).convert("RGBA")
                c_img.thumbnail(thumb_size, Image.Resampling.LANCZOS)
                thumb_box_w, thumb_box_h = thumb_size
                cb = create_checkerboard(thumb_box_w, thumb_box_h)
                paste_x = (thumb_box_w - c_img.width) // 2
                paste_y = (thumb_box_h - c_img.height) // 2
                cb.paste(c_img, (paste_x, paste_y), c_img)
                sheet.paste(cb, (x0 + 10, y0 + 10))
            except Exception as e:
                print(f"Error loading thumbnail {img_path}: {e}")

        info_y = y0 + 10 + thumb_size[1] + 6
        draw.text((x0 + 12, info_y), f"Item {c['index']:02d} (ID: {c['child_id']})", fill=(255, 255, 255, 255))
        draw.text((x0 + 12, info_y + 18), f"Size: {c['size']} px", fill=(180, 180, 190, 255))
        halo_str = "Halo: YES" if c["white_halo"] else "Halo: Clean"
        draw.text((x0 + 12, info_y + 36), f"{halo_str} | Cutoff: {'YES' if c['cut_off_edges'] else 'No'}", fill=(180, 190, 210, 255))
        v_col = (72, 199, 142, 255) if c["verdict"] == "GAME_READY" else (255, 170, 0, 255)
        draw.text((x0 + 12, info_y + 54), f"[{c['verdict']}] ({c['confidence']:.0f}%)", fill=v_col)

    contact_path = out_dir / f"contact_sheet_{aid}.png"
    sheet.save(contact_path)
    print(f"Asset #{aid}: Expected={audit_results[aid]['expected_count']}, Actual={audit_results[aid]['actual_count']}, Contact Sheet: {contact_path}")

with open("reports/validation/child_assets_audit.json", "w") as f:
    json.dump(audit_results, f, indent=2)

print("Child asset audit and contact sheet generation complete.")
