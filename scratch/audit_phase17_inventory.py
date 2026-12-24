"""Phase 17.0 Step 1: Recursive source inventory, technical diagnostics, and category contact sheets."""

import hashlib
import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

SRC_DIR = Path(r"C:\Users\sk\Downloads\construction vehicle\background , environment,other materials and soil,")
PKG_ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\environment_assets_v1")
META_DIR = PKG_ROOT / "metadata"
PREV_DIR = PKG_ROOT / "previews"
STUDY_DIR = Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\phase17_study")

for d in (
    PKG_ROOT / "backgrounds",
    PKG_ROOT / "environment",
    PKG_ROOT / "soil",
    PKG_ROOT / "ground",
    PKG_ROOT / "rocks",
    PKG_ROOT / "construction_materials",
    PKG_ROOT / "vegetation",
    PKG_ROOT / "other_materials",
    PREV_DIR,
    META_DIR,
    STUDY_DIR,
):
    d.mkdir(parents=True, exist_ok=True)

EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}

CAT_NAMES = {
    1: "Background and distant landscape",
    2: "Ground and terrain",
    3: "Soil and dirt",
    4: "Rocks and stones",
    5: "Construction materials",
    6: "Environmental objects",
    7: "Trees and vegetation",
    8: "Buildings and structures",
    9: "Road and road markings",
    10: "Decorative elements",
    11: "Unknown or unclassified assets",
}


def classify_filename(name: str) -> int:
    n = name.lower()
    if any(k in n for k in ("asphalt", "road")):
        return 9 if "road" in n or "broken asphalt" in n or "asphalt" in n else 2
    if any(k in n for k in ("background", "sky", "landscape", "horizon")):
        return 1
    if "terrain texture" in n or "surface texture" in n or "water texture" in n or n == "sand.png":
        return 2
    if any(k in n for k in ("soil", "mud", "clay", "topsoil", "sand pile", "sand clumps", "sand particles", "excavator digging")):
        return 3
    if any(k in n for k in ("stone", "granite", "limestone", "marble", "gravel", "rubble")):
        return 4
    if any(k in n for k in ("brick", "concrete", "pipe", "rebar", "steel beam", "timber", "wood", "metal", "pouring", "falling debris", "construction debris", "scaffolding", "drainage", "wet concrete")):
        return 5
    if any(k in n for k in ("building structures", "scaffolding")):
        return 8
    if any(k in n for k in ("rocks, trees", "trees", "vegetation", "bush", "plant")):
        return 7
    if any(k in n for k in ("construction site containers", "construction site utility", "construction site tools", "construction site safety", "construction site lighting")):
        return 6
    if any(k in n for k in ("decoration", "smoke", "dust", "exhaust effects", "light effects")):
        return 10
    if any(k in n for k in ("vehicle ", "diesel fuel", "excavator hydraulic")):
        return 11
    return 11


def detect_bg_and_quality(path: Path) -> dict:
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    with Image.open(path) as im:
        fmt = im.format or path.suffix.lstrip(".").upper()
        orig_mode = im.mode
        w, h = im.size
        rgba = np.array(im.convert("RGBA"), dtype=np.uint8)

    al = rgba[:, :, 3]
    rgb = rgba[:, :, :3]
    a0_pct = round(100.0 * float(np.mean(al == 0)), 2)
    a255_pct = round(100.0 * float(np.mean(al == 255)), 2)
    has_transp = bool(np.any(al < 250))

    # Corner probe
    corners = [rgba[5, 5], rgba[5, w - 6], rgba[h - 6, 5], rgba[h - 6, w - 6]]
    corner_opaque_white = sum(1 for c in corners if c[3] > 230 and min(c[:3]) >= 235)
    corner_opaque_dark = sum(1 for c in corners if c[3] > 230 and max(c[:3]) <= 35)
    corner_transparent = sum(1 for c in corners if c[3] <= 10)

    # Check if full opaque canvas looks like a seamless texture (edge variance)
    full_opaque = a0_pct < 0.5
    bg_type = "transparent"
    if full_opaque:
        if corner_opaque_white >= 3:
            bg_type = "opaque_white_bg"
        elif corner_opaque_dark >= 3:
            bg_type = "opaque_dark_bg"
        else:
            bg_type = "opaque_full_frame"
    elif corner_transparent >= 3:
        bg_type = "rgba_transparent"
    else:
        bg_type = "mixed_alpha"

    # White halo check if transparent exists
    halo_pct = 0.0
    if corner_transparent >= 1:
        fg = al > 15
        er = cv2.erode(fg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
        eb = fg & (~er)
        we = eb & (rgb[:, :, 0] >= 242) & (rgb[:, :, 1] >= 242) & (rgb[:, :, 2] >= 242)
        halo_pct = round(100.0 * float(we.sum()) / max(1, int(eb.sum())), 2)

    # Connected component count & bottom-right sparkle check
    n_cc, _, st, _ = cv2.connectedComponentsWithStats((al > 10).astype(np.uint8), connectivity=8)
    br_region = rgba[max(0, h - 180):h, max(0, w - 180):w]
    br_nonwhite = np.any(br_region[:, :, :3] < 240, axis=2) & (br_region[:, :, 3] > 15)
    br_sparkle_suspect = bool(0 < int(br_nonwhite.sum()) < 2500 and (corner_transparent >= 1 or corner_opaque_white >= 1))

    return {
        "filename": path.name,
        "folder": str(path.parent),
        "rel_path": str(path.relative_to(SRC_DIR)),
        "width": int(w),
        "height": int(h),
        "format": fmt,
        "color_mode": orig_mode,
        "has_transparency": has_transp,
        "alpha_0_pct": a0_pct,
        "alpha_255_pct": a255_pct,
        "bg_type": bg_type,
        "white_halo_pct": halo_pct,
        "cc_count": int(max(0, n_cc - 1)),
        "br_sparkle_suspect": br_sparkle_suspect,
        "file_size_bytes": len(raw),
        "sha256": sha,
    }


def make_contact_sheet(items: list, out_path: Path, title: str) -> None:
    cols = 4
    rows = max(1, math.ceil(len(items) / cols))
    cw, ch = 460, 320
    header_h = 46
    sheet = np.full((header_h + rows * ch, cols * cw, 3), (26, 30, 38), dtype=np.uint8)
    im = Image.fromarray(sheet)
    draw = ImageDraw.Draw(im)
    draw.text((16, 14), f"{title} ({len(items)} items)", fill=(255, 220, 120))

    for idx, item in enumerate(items):
        p = Path(item["folder"]) / item["filename"]
        r_i, c_i = divmod(idx, cols)
        x0, y0 = c_i * cw, header_h + r_i * ch
        with Image.open(p) as src:
            rgba = np.array(src.convert("RGBA"), dtype=np.uint8)
        avail_w, avail_h = cw - 20, ch - 64
        ih, iw = rgba.shape[:2]
        sc = min(avail_w / max(1, iw), avail_h / max(1, ih))
        nw, nh = max(1, int(iw * sc)), max(1, int(ih * sc))
        res = np.array(Image.fromarray(rgba).resize((nw, nh), Image.Resampling.LANCZOS))
        # Dark slate bg inside cell
        cell_bg = np.full((nh, nw, 3), (38, 44, 54), dtype=np.uint8)
        a = res[:, :, 3:4].astype(np.float32) / 255.0
        comp = np.clip(a * res[:, :, :3].astype(np.float32) + (1.0 - a) * cell_bg.astype(np.float32), 0, 255).astype(np.uint8)
        im.paste(Image.fromarray(comp), (x0 + (cw - nw) // 2, y0 + 8 + (avail_h - nh) // 2))
        draw.rectangle([x0 + 2, y0 + 2, x0 + cw - 3, y0 + ch - 3], outline=(70, 82, 100), width=1)
        short = item["filename"][:46]
        draw.text((x0 + 8, y0 + ch - 48), f"{idx+1:02d}. {short}", fill=(230, 240, 255))
        draw.text((x0 + 8, y0 + ch - 28), f"{item['width']}x{item['height']} | {item['bg_type']} | halo={item['white_halo_pct']}% | cc={item['cc_count']}", fill=(165, 200, 235))

    im.save(str(out_path))


def main():
    files = sorted([p for p in SRC_DIR.rglob("*") if p.is_file() and p.suffix.lower() in EXTS], key=lambda p: p.name.lower())
    inventory = []
    by_cat = {k: [] for k in CAT_NAMES}
    for p in files:
        info = detect_bg_and_quality(p)
        cat_id = classify_filename(p.name)
        info["category_id"] = cat_id
        info["category"] = CAT_NAMES[cat_id]
        inventory.append(info)
        by_cat[cat_id].append(info)

    (META_DIR / "source_inventory_raw.json").write_text(json.dumps({"total": len(inventory), "items": inventory}, indent=2), encoding="utf-8")

    # Summary print
    print(f"TOTAL IMAGES FOUND: {len(inventory)}")
    for cid, cname in CAT_NAMES.items():
        lst = by_cat[cid]
        if lst:
            sheet_name = f"cat_{cid:02d}_{cname.lower().replace(' ', '_').replace('&','and')}.png"
            make_contact_sheet(lst, STUDY_DIR / sheet_name, f"Category {cid}: {cname}")
            print(f"  Cat {cid:02d} ({cname}): {len(lst)} -> {sheet_name}")
            for x in lst:
                print(f"     - {x['filename']} [{x['width']}x{x['height']}, {x['color_mode']}, {x['bg_type']}, cc={x['cc_count']}, halo={x['white_halo_pct']}%, sparkle={x['br_sparkle_suspect']}]")


if __name__ == "__main__":
    main()
