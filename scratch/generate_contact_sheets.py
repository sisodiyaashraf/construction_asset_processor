import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os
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

for aid in [52, 53, 55, 10]:
    row = db.get_asset(aid)
    if not row:
        print(f"Asset {aid} not found in DB")
        continue

    print(f"\nProcessing Splitter & Generating Contact Sheet for Asset {aid} ({row['filename']})...")
    res = splitter.run(row)
    children = res.metadata.get("child_assets", [])
    discarded = res.metadata.get("discarded_fragments", 0)
    print(f"Extracted {len(children)} child cutouts ({discarded} discarded fragments)")

    if not children:
        print(f"No children extracted for Asset {aid}")
        continue

    # Grid layout parameters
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

    # Header
    title_text = f"Asset #{aid}: {row['filename']} — Contact Sheet ({len(children)} Cutouts, {discarded} Filtered Fragments)"
    draw.text((margin, margin), title_text, fill=(240, 240, 240, 255))
    subtitle_text = f"Parent Verdict: {res.recommended_verdict} (Confidence: {res.confidence}%) | All cutouts processed via Background Removal, Defringe, Quality Validation"
    draw.text((margin, margin + 28), subtitle_text, fill=(160, 175, 200, 255))

    for idx, c in enumerate(children):
        r = idx // cols
        col = idx % cols
        x0 = margin + col * cell_w
        y0 = margin + header_h + r * cell_h

        # Cell background card
        draw.rectangle([x0 + 4, y0 + 4, x0 + cell_w - 6, y0 + cell_h - 6], fill=(42, 46, 56, 255), outline=(65, 72, 88, 255), width=1)

        # Load child image (prefer final transparent path, fallback to raw)
        img_path = c.get("final_path") or c.get("raw_cutout_path")
        if img_path and os.path.exists(img_path):
            try:
                c_img = Image.open(img_path).convert("RGBA")
                # Thumbnail preserving aspect ratio
                c_img.thumbnail(thumb_size, Image.Resampling.LANCZOS)
                
                # Composite thumbnail over checkerboard
                thumb_box_w, thumb_box_h = thumb_size
                cb = create_checkerboard(thumb_box_w, thumb_box_h)
                paste_x = (thumb_box_w - c_img.width) // 2
                paste_y = (thumb_box_h - c_img.height) // 2
                cb.paste(c_img, (paste_x, paste_y), c_img)

                # Paste onto sheet
                sheet.paste(cb, (x0 + 10, y0 + 10))
            except Exception as e:
                print(f"Error loading image {img_path}: {e}")

        # Metadata labels below thumbnail
        info_y = y0 + 10 + thumb_size[1] + 6
        item_title = f"Item {c['index']:02d} (ID: {c.get('child_id', 0)})"
        draw.text((x0 + 12, info_y), item_title, fill=(255, 255, 255, 255))

        dim_text = f"Size: {c['width']}x{c['height']} px"
        draw.text((x0 + 12, info_y + 18), dim_text, fill=(180, 180, 190, 255))

        # White BG status badge
        is_w = c.get("is_white_bg", False)
        bg_text = "White BG: YES" if is_w else "White BG: NO"
        bg_col = (100, 200, 255, 255) if is_w else (180, 180, 180, 255)
        draw.text((x0 + 12, info_y + 36), bg_text, fill=bg_col)

        # Verdict badge
        v = c.get("verdict", "GAME_READY")
        conf = c.get("confidence", 90.0)
        v_col = (72, 199, 142, 255) if v == "GAME_READY" else (255, 170, 0, 255)
        draw.text((x0 + 12, info_y + 54), f"[{v}] ({conf:.0f}%)", fill=v_col)

    contact_path = out_dir / f"contact_sheet_{aid}.png"
    sheet.save(contact_path)
    print(f"Saved contact sheet for Asset {aid} to: {contact_path}")
