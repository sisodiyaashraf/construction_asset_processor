import hashlib
import os
import shutil
from collections import deque

import cv2
import numpy as np
from PIL import Image, ImageDraw

PROC_ROOT = r"C:\Users\sk\Desktop\construction_asset_processor"
OUT_ROOT = os.path.join(PROC_ROOT, "output", "prepared_sprites", "telehandler")

BRAIN_PREV = r"C:\Users\sk\.gemini\antigravity\brain\1f765353-5eba-4020-85b8-54bc34eab778"
MASTER_RAW_JPG = os.path.join(BRAIN_PREV, "telehandler_master_raw_1797400601489.jpg")
CHASSIS_RAW_JPG = os.path.join(BRAIN_PREV, "telehandler_chassis_body_clean_1797401693748.jpg")
CABIN_RAW_JPG = os.path.join(BRAIN_PREV, "telehandler_cabin_isolated_v2_1797401645232.jpg")
BOOM_HYD_JPG = os.path.join(BRAIN_PREV, "telehandler_boom_hydraulics_parts_1797401783500.jpg")
ATTACH_DET_JPG = os.path.join(BRAIN_PREV, "telehandler_attachments_details_sheet_1797401782726.jpg")

SUBDIRS = [
    "masters", "body", "cabin", "wheels", "mudguards",
    "boom", "hydraulics", "attachments", "details", "metadata", "previews",
]

PAD_PX = 8


def remove_white_bg_floodfill(
    im: Image.Image,
    white_thresh: int = 242,
    halo_thresh: int = 222,
    interior_seed_boxes=None,
) -> Image.Image:
    rgba = im.convert("RGBA")
    w, h = rgba.size
    arr = np.array(rgba, dtype=np.uint8)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    is_bg = (r >= white_thresh) & (g >= white_thresh) & (b >= white_thresh)
    visited = np.zeros((h, w), dtype=np.uint8)
    q = deque()

    def push(x, y):
        if 0 <= x < w and 0 <= y < h and not visited[y, x] and is_bg[y, x]:
            visited[y, x] = 1
            q.append((x, y))

    for x in range(w):
        push(x, 0)
        push(x, h - 1)
    for y in range(h):
        push(0, y)
        push(w - 1, y)

    if interior_seed_boxes:
        for (x0, y0, x1, y1) in interior_seed_boxes:
            x0c, y0c = max(0, x0), max(0, y0)
            x1c, y1c = min(w, x1), min(h, y1)
            ys, xs = np.where(is_bg[y0c:y1c, x0c:x1c])
            for dy, dx in zip(ys, xs):
                push(x0c + int(dx), y0c + int(dy))

    while q:
        x, y = q.popleft()
        arr[y, x] = (0, 0, 0, 0)
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h and not visited[ny, nx] and is_bg[ny, nx]:
                visited[ny, nx] = 1
                q.append((nx, ny))

    for _pass in range(2):
        bg_mask = arr[:, :, 3] == 0
        touch = np.zeros((h, w), dtype=bool)
        touch[1:, :] |= bg_mask[:-1, :]
        touch[:-1, :] |= bg_mask[1:, :]
        touch[:, 1:] |= bg_mask[:, :-1]
        touch[:, :-1] |= bg_mask[:, 1:]
        touch &= ~bg_mask

        lum = (arr[:, :, 0].astype(np.float32) + arr[:, :, 1] + arr[:, :, 2]) / 3.0
        ys, xs = np.where(touch & (lum >= halo_thresh))
        for y, x in zip(ys, xs):
            pr, pg, pb, _ = arr[y, x]
            l_val = (float(pr) + pg + pb) / 3.0
            alpha_f = max(0.0, min(1.0, (250.0 - l_val) / (250.0 - 165.0)))
            na = int(round(alpha_f * 255))
            if na < 16:
                arr[y, x] = (0, 0, 0, 0)
            else:
                nr = max(0, min(255, int(round((pr - (1.0 - alpha_f) * 255.0) / alpha_f))))
                ng = max(0, min(255, int(round((pg - (1.0 - alpha_f) * 255.0) / alpha_f))))
                nb = max(0, min(255, int(round((pb - (1.0 - alpha_f) * 255.0) / alpha_f))))
                arr[y, x] = (nr, ng, nb, na)

    return Image.fromarray(arr, "RGBA")


def remove_small_specks(rgba: Image.Image, min_area: int = 20) -> Image.Image:
    arr = np.array(rgba, dtype=np.uint8)
    fg = (arr[:, :, 3] > 0).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(fg)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < min_area:
            arr[labels == i] = (0, 0, 0, 0)
    return Image.fromarray(arr, "RGBA")


def decontaminate_neutral_fringe(rgba: Image.Image, min_rgb_thresh: int = 145) -> Image.Image:
    """Clean residual light-grey/white studio backdrop anti-alias fringe after resize/extraction."""
    arr = np.array(rgba.convert("RGBA"), dtype=np.uint8)
    h, w, _ = arr.shape
    for _ in range(2):
        a = arr[:, :, 3]
        bg_mask = a == 0
        touch = np.zeros((h, w), dtype=bool)
        touch[1:, :] |= bg_mask[:-1, :]
        touch[:-1, :] |= bg_mask[1:, :]
        touch[:, 1:] |= bg_mask[:, :-1]
        touch[:, :-1] |= bg_mask[:, 1:]
        touch &= ~bg_mask

        r = arr[:, :, 0].astype(np.int16)
        g = arr[:, :, 1].astype(np.int16)
        b = arr[:, :, 2].astype(np.int16)
        min_rgb = np.minimum(np.minimum(r, g), b)
        max_rgb = np.maximum(np.maximum(r, g), b)
        neutral_bright = (min_rgb >= min_rgb_thresh) & ((max_rgb - min_rgb) <= 36)
        semi_or_edge = touch | (a < 235)
        ys, xs = np.where(semi_or_edge & neutral_bright)
        for y, x in zip(ys, xs):
            pr, pg, pb, pa = arr[y, x]
            l_val = (float(pr) + pg + pb) / 3.0
            if touch[y, x] and l_val >= 205.0 and pa < 200:
                arr[y, x] = (0, 0, 0, 0)
            elif touch[y, x]:
                # Un-premultiply fringe pixel against white and clamp bright neutral rim
                alpha_f = max(0.0, min(1.0, (245.0 - l_val) / (245.0 - 115.0)))
                na = int(round(alpha_f * pa))
                if na < 20:
                    arr[y, x] = (0, 0, 0, 0)
                else:
                    scale = 38.0 / max(1.0, l_val)
                    arr[y, x] = (
                        int(round(pr * scale)),
                        int(round(pg * scale)),
                        int(round(pb * scale)),
                        na,
                    )
            else:
                # Interior semi-transparent edge pixel from LANCZOS: un-blend white contribution
                af = max(0.15, pa / 255.0)
                nr = max(0, min(255, int(round((pr - (1.0 - af) * 255.0) / af))))
                ng = max(0, min(255, int(round((pg - (1.0 - af) * 255.0) / af))))
                nb = max(0, min(255, int(round((pb - (1.0 - af) * 255.0) / af))))
                arr[y, x] = (nr, ng, nb, pa)
    return Image.fromarray(arr, "RGBA")


def crop_and_pad(rgba: Image.Image, pad: int = PAD_PX, clean_fringe: bool = True):
    if clean_fringe:
        rgba = decontaminate_neutral_fringe(rgba)
    bbox = rgba.getbbox()
    assert bbox is not None, "Empty sprite alpha!"
    cropped = rgba.crop(bbox)
    out = Image.new("RGBA", (cropped.width + 2 * pad, cropped.height + 2 * pad), (0, 0, 0, 0))
    out.paste(cropped, (pad, pad))
    return out, bbox


def draw_ink_line(img_arr: np.ndarray, p1, p2, thickness: int = 3, color=(20, 20, 22, 255)):
    im = Image.fromarray(img_arr, "RGBA")
    ImageDraw.Draw(im).line([p1, p2], fill=color, width=thickness)
    return np.array(im, dtype=np.uint8)


def stroke_alpha_edge(arr: np.ndarray, mask_new_cut: np.ndarray, thickness: int = 2, color=(22, 18, 14, 255)) -> np.ndarray:
    """Add crisp dark outline ONLY on opaque pixels newly exposed along mask_new_cut."""
    fg = arr[:, :, 3] > 128
    dil = cv2.dilate(mask_new_cut.astype(np.uint8), np.ones((thickness * 2 + 1, thickness * 2 + 1), np.uint8)) > 0
    edge = fg & dil
    arr[edge] = color
    return arr


def extract_polygon_from_rgba(rgba: Image.Image, poly_pts, pad: int = PAD_PX):
    w, h = rgba.size
    mask_hi = Image.new("L", (w * 4, h * 4), 0)
    ImageDraw.Draw(mask_hi).polygon([(x * 4, y * 4) for x, y in poly_pts], fill=255)
    mask = mask_hi.resize((w, h), Image.LANCZOS)

    arr = np.array(rgba, dtype=np.uint8)
    m_arr = np.array(mask, dtype=np.float32) / 255.0
    arr[:, :, 3] = np.clip(np.round(arr[:, :, 3].astype(np.float32) * m_arr), 0, 255).astype(np.uint8)
    arr[arr[:, :, 3] < 8] = (0, 0, 0, 0)
    out = remove_small_specks(Image.fromarray(arr, "RGBA"), min_area=18)
    return crop_and_pad(out, pad=pad)


def build_master_reference() -> Image.Image:
    raw = Image.open(MASTER_RAW_JPG)
    gap_seeds = [
        (696, 239, 718, 295),   # Mirror bracket loop
        (295, 344, 430, 362),   # Under-boom / clevis gaps
        (790, 426, 860, 444),   # Front mudguard-to-tyre gap
        (1015, 474, 1038, 512), # Boom head tilt-link gap
        (262, 570, 370, 616),   # Rear wheel rim slots
        (775, 570, 885, 616),   # Front wheel rim slots
    ]
    master = remove_white_bg_floodfill(raw, white_thresh=242, halo_thresh=222, interior_seed_boxes=gap_seeds)
    master = remove_small_specks(master, min_area=15)
    master = decontaminate_neutral_fringe(master)
    out_path = os.path.join(OUT_ROOT, "masters", "telehandler_master_reference.png")
    master.save(out_path, "PNG", optimize=True)
    print(f"[MASTER] Saved {out_path}: {master.size}, bbox={master.getbbox()}")
    return master


def preserve_wheels():
    for wname in ("telehandler_wheel_movement_cutout_01.png", "telehandler_wheel_movement_cutout_02.png"):
        src = os.path.join(OUT_ROOT, "cutouts", wname)
        dst = os.path.join(OUT_ROOT, "wheels", wname)
        shutil.copy2(src, dst)
        h1 = hashlib.sha256(open(src, "rb").read()).hexdigest()
        h2 = hashlib.sha256(open(dst, "rb").read()).hexdigest()
        assert h1 == h2
        print(f"[WHEEL] Preserved {wname} sha256={h2[:16]}...")


def build_chassis():
    raw = Image.open(CHASSIS_RAW_JPG)
    rgba = remove_white_bg_floodfill(raw, white_thresh=242, halo_thresh=222)
    arr = np.array(rgba, dtype=np.uint8)

    # Clear entire rear counterweight bumper overhang (x < 214 for ALL rows y >= 478 through bottom of image)
    # Above y=478, keep turret upright (x >= 182). Between y=475..495 keep existing dark-grey pillar edge!
    arr[475:492, :222] = (0, 0, 0, 0)
    arr[492:, :214] = (0, 0, 0, 0)

    # Add crisp 2px dark outline strictly on actual opaque pixels exposed at x=214..216, y=492..555
    for y in range(492, 560):
        if arr[y, 216, 3] > 128:
            arr[y, 214:217] = (20, 22, 26, 255)

    rgba_clean = remove_small_specks(Image.fromarray(arr, "RGBA"), min_area=40)
    out, bbox = crop_and_pad(rgba_clean)
    out_path = os.path.join(OUT_ROOT, "body", "telehandler_main_chassis.png")
    out.save(out_path, "PNG", optimize=True)
    print(f"[CHASSIS] Saved {out_path}: size={out.size}, master_bbox={bbox}")
    return bbox


def build_cabin():
    raw = Image.open(CABIN_RAW_JPG)
    gap_seeds = [
        (696, 239, 718, 295),
        (710, 310, 735, 390),
    ]
    rgba = remove_white_bg_floodfill(raw, white_thresh=242, halo_thresh=222, interior_seed_boxes=gap_seeds)
    rgba = remove_small_specks(rgba, min_area=20)
    out, bbox = crop_and_pad(rgba)
    out_path = os.path.join(OUT_ROOT, "cabin", "telehandler_driver_cabin.png")
    out.save(out_path, "PNG", optimize=True)
    print(f"[CABIN] Saved {out_path}: size={out.size}, master_bbox={bbox}")
    return bbox


def build_counterweight(master: Image.Image):
    arr = np.array(master, dtype=np.uint8).copy()

    # 1. Pure clean horizontal gradient fill for tail-light bezel + drop shadow (x=112..154, y=386..478)
    for y in range(386, 479):
        left_rgb = arr[y, 107:111, :3].mean(axis=0)
        right_rgb = arr[y, 156:162, :3].mean(axis=0)
        for x in range(111, 156):
            t = (x - 111) / float(156 - 111)
            arr[y, x, :3] = np.clip(np.round((1.0 - t) * left_rgb + t * right_rgb), 0, 255).astype(np.uint8)
            arr[y, x, 3] = 255
    arr[386:479, 110:157, :3] = cv2.GaussianBlur(arr[386:479, 110:157, :3], (5, 5), 1.0)

    # 2. Fill right-side yellow wedge covered by mudguard/tyre (y=428..497, x=179..220) seamlessly
    for y in range(428, 497):
        ref_y_rgb = arr[y, 172:178, :3].mean(axis=0)
        for x in range(178, 220):
            if x >= 190 or arr[y, x, 3] < 250 or (int(arr[y, x, 0]) - int(arr[y, x, 2]) < 45):
                arr[y, x, :3] = np.clip(np.round(ref_y_rgb), 0, 255).astype(np.uint8)
                arr[y, x, 3] = 255

    # 3. Clean convex polygon matching counterweight + rear bumper
    cw_poly = [
        (84, 336),
        (177, 336),
        (200, 385),
        (215, 434),
        (206, 494),
        (194, 494),
        (194, 550),
        (84, 550),
    ]
    cw_rgba = Image.fromarray(arr, "RGBA")
    out, bbox = extract_polygon_from_rgba(cw_rgba, cw_poly, pad=0)
    o_arr = np.array(out, dtype=np.uint8)
    bx0, by0 = bbox[0], bbox[1]

    # Strip any dark-grey turret border pixels along top-right diagonal (above y=492, right of x=175)
    for ly in range(0, min(o_arr.shape[0], 492 - by0)):
        for lx in range(max(0, 175 - bx0), o_arr.shape[1]):
            r, g, b, a = o_arr[ly, lx]
            if a > 0 and (int(r) - int(b) < 42):
                o_arr[ly, lx] = (0, 0, 0, 0)

    # Stroke clean 2px dark border strictly on EXISTING opaque boundary pixels along right edge (zero protruding lines!)
    fg = o_arr[:, :, 3] > 128
    bg = ~fg
    right_edge = np.zeros_like(fg)
    right_edge[:, :-1] |= fg[:, :-1] & bg[:, 1:]
    right_edge[:, max(0, 174 - bx0):] &= True
    right_edge[:, :max(0, 174 - bx0)] = False
    # Also exclude top outer edge (y < 344)
    right_edge[:max(0, 344 - by0), :] = False
    edge_dil = cv2.dilate(right_edge.astype(np.uint8), np.ones((2, 2), np.uint8)) > 0
    o_arr[fg & edge_dil] = (24, 18, 12, 255)

    final_cw, _ = crop_and_pad(remove_small_specks(Image.fromarray(o_arr, "RGBA"), min_area=20), pad=PAD_PX)
    out_path = os.path.join(OUT_ROOT, "body", "telehandler_counterweight.png")
    final_cw.save(out_path, "PNG", optimize=True)
    print(f"[COUNTERWEIGHT] Saved {out_path}: size={final_cw.size}, master_bbox={bbox}")
    return bbox


def extract_clean_mudguard(master: Image.Image, poly_pts, wheel_cx: float, wheel_cy: float, tyre_r: float):
    """Extract pure dark-grey mudguard arch + struts, rejecting yellow hood & its black outlines + tyre."""
    rm_raw, bbox = extract_polygon_from_rgba(master, poly_pts, pad=0)
    arr = np.array(rm_raw, dtype=np.uint8)
    bx0, by0 = bbox[0], bbox[1]
    h, w, _ = arr.shape

    r = arr[:, :, 0].astype(np.int16)
    g = arr[:, :, 1].astype(np.int16)
    b = arr[:, :, 2].astype(np.int16)
    a = arr[:, :, 3]

    # Identify yellow hood pixels and dilate by 3px to also drop their dark outlines
    yellow = (a > 0) & ((r - b) > 30) & (r > 115)
    yellow_excl = cv2.dilate(yellow.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0

    # Identify tyre exclusion circle (strictly r <= tyre_r around wheel center)
    yy, xx = np.mgrid[0:h, 0:w]
    gx = xx + bx0
    gy = yy + by0
    dist = np.sqrt((gx - wheel_cx) ** 2 + (gy - wheel_cy) ** 2)
    tyre_excl = dist <= tyre_r

    # Dark-grey mudguard interior pixels (blue-slate dark grey, not black outline, not yellow)
    dark_grey_body = (a > 128) & (~yellow_excl) & (~tyre_excl) & (r >= 42) & (r <= 145) & ((b - r) >= -5) & (abs(r - b) < 25)
    # Keep ONLY foreground pixels within 4px of the dark_grey_body (preserves the crisp black arch outline!)
    valid_zone = cv2.dilate(dark_grey_body.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0

    drop = (~valid_zone) | yellow_excl | tyre_excl
    arr[drop] = (0, 0, 0, 0)

    clean = remove_small_specks(Image.fromarray(arr, "RGBA"), min_area=40)
    return crop_and_pad(clean, pad=PAD_PX), bbox


def build_mudguards(master: Image.Image):
    rear_poly = [
        (191, 488), (206, 462), (232, 434), (266, 415), (308, 408),
        (356, 415), (389, 433), (405, 447), (399, 458), (376, 458),
        (356, 449), (354, 461), (341, 459), (342, 443), (309, 437),
        (270, 445), (272, 461), (259, 463), (256, 448), (226, 466),
        (206, 492), (192, 492),
    ]
    (rm_out, _), rm_bbox = extract_clean_mudguard(master, rear_poly, wheel_cx=314.0, wheel_cy=557.0, tyre_r=118.5)
    rm_path = os.path.join(OUT_ROOT, "mudguards", "telehandler_rear_mudguard.png")
    rm_out.save(rm_path, "PNG", optimize=True)
    print(f"[REAR_MUDGUARD] Saved {rm_path}: size={rm_out.size}, master_bbox={rm_bbox}")

    front_poly = [
        (715, 474), (727, 452), (755, 429), (792, 417), (836, 416),
        (881, 426), (912, 443), (920, 455), (911, 465), (890, 463),
        (879, 454), (875, 462), (863, 460), (866, 449), (834, 442),
        (795, 448), (796, 460), (784, 462), (781, 452), (750, 460),
        (728, 475), (717, 477),
    ]
    (fm_out, _), fm_bbox = extract_clean_mudguard(master, front_poly, wheel_cx=830.0, wheel_cy=557.0, tyre_r=121.5)
    fm_path = os.path.join(OUT_ROOT, "mudguards", "telehandler_front_mudguard.png")
    fm_out.save(fm_path, "PNG", optimize=True)
    print(f"[FRONT_MUDGUARD] Saved {fm_path}: size={fm_out.size}, master_bbox={fm_bbox}")
    return fm_bbox, rm_bbox


def build_boom_and_hydraulics(master: Image.Image):
    sheet = Image.open(BOOM_HYD_JPG)
    rgba = remove_white_bg_floodfill(sheet, white_thresh=242, halo_thresh=222)
    arr = np.array(rgba, dtype=np.uint8)

    # 1. Outer Telescopic Boom Base
    bb_crop = arr[80:226, 65:980].copy()
    # Cleanly remove behind-clevis shadow plate (starts at crop x=382, y=130 -> x=428, y=106)
    for cx in range(378, 436):
        max_y = int(round(131 - (cx - 378) * (25.0 / 50.0)))
        bb_crop[max_y:, cx] = (0, 0, 0, 0)
    bb_crop = draw_ink_line(bb_crop, (376, 130), (428, 105), thickness=3, color=(24, 18, 12, 255))

    # Pinhole centered accurately at crop (367, 120)
    im_bb = Image.fromarray(bb_crop, "RGBA")
    d_bb = ImageDraw.Draw(im_bb)
    d_bb.ellipse([361, 113, 375, 127], fill=(42, 36, 30, 255), outline=(22, 16, 12, 255), width=2)
    bb_crop = np.array(im_bb, dtype=np.uint8)

    # Flat 2D collar
    bb_crop[:, 871:] = (0, 0, 0, 0)
    bb_crop[:15, 850:872] = (0, 0, 0, 0)
    bb_crop[118:, 850:872] = (0, 0, 0, 0)
    bb_crop = draw_ink_line(bb_crop, (850, 15), (870, 15), thickness=3, color=(24, 18, 12, 255))
    bb_crop = draw_ink_line(bb_crop, (850, 117), (870, 117), thickness=3, color=(24, 18, 12, 255))
    bb_crop = draw_ink_line(bb_crop, (870, 15), (870, 117), thickness=3, color=(24, 18, 12, 255))

    bb_rgba = remove_small_specks(Image.fromarray(bb_crop, "RGBA"), min_area=20)
    bb_trim, _ = crop_and_pad(bb_rgba, pad=0)
    bb_scale = 665.0 / bb_trim.width
    bb_scaled = bb_trim.resize((int(round(bb_trim.width * bb_scale)), int(round(bb_trim.height * bb_scale))), Image.LANCZOS)
    bb_out, _ = crop_and_pad(bb_scaled, pad=PAD_PX)
    bb_path = os.path.join(OUT_ROOT, "boom", "telehandler_boom_base.png")
    bb_out.save(bb_path, "PNG", optimize=True)
    print(f"[BOOM_BASE] Saved {bb_path}: size={bb_out.size}")

    # 2. Inner Extending Boom Section
    ib_crop = arr[322:420, 72:945].copy()
    ib_crop[:, 832:] = (0, 0, 0, 0)
    col_fg = np.where(ib_crop[:, 825, 3] > 128)[0]
    y_top, y_bot = int(col_fg.min()), int(col_fg.max())
    ib_crop[y_top + 2:y_bot - 1, 827:830] = ib_crop[y_top + 2:y_bot - 1, 822:825]
    ib_crop = draw_ink_line(ib_crop, (830, y_top + 1), (830, y_bot - 1), thickness=3, color=(15, 18, 22, 255))
    im_ib = Image.fromarray(ib_crop, "RGBA")
    d_ib = ImageDraw.Draw(im_ib)
    pin_cx, pin_cy = 800, (y_top + y_bot) // 2
    d_ib.ellipse([pin_cx - 9, pin_cy - 9, pin_cx + 9, pin_cy + 9], fill=(54, 60, 68, 255), outline=(15, 18, 22, 255), width=2)
    ib_rgba = remove_small_specks(im_ib, min_area=20)
    ib_trim, _ = crop_and_pad(ib_rgba, pad=0)
    ib_scale = 62.0 / ib_trim.height
    ib_scaled = ib_trim.resize((int(round(ib_trim.width * ib_scale)), int(round(ib_trim.height * ib_scale))), Image.LANCZOS)
    ib_out, _ = crop_and_pad(ib_scaled, pad=PAD_PX)
    ib_out.save(os.path.join(OUT_ROOT, "boom", "telehandler_boom_inner.png"), "PNG", optimize=True)

    # 3. Boom Head & Quick-Coupler (clean joint contour centered at upper pin (1047, 476) & tilt eyelet (1019, 525))
    head_poly = [
        (934, 302), (1008, 302), (1046, 375), (1055, 459),
        (1060, 474), (1056, 484), (1047, 488), (1038, 483),
        (1026, 488), (1026, 514), (1026, 526), (1021, 534),
        (1012, 532), (999, 488), (966, 418), (945, 376), (934, 376),
    ]
    bh_raw, bh_bbox = extract_polygon_from_rgba(master, head_poly, pad=0)
    # Paint clean rounded pin ears on right side behind carriage seam (no clipped cut edge!)
    bx0, by0 = bh_bbox[0], bh_bbox[1]
    bh_im = Image.new("RGBA", (bh_raw.width + 8, bh_raw.height + 8), (0, 0, 0, 0))
    bh_im.paste(bh_raw, (0, 0))
    d_bh = ImageDraw.Draw(bh_im)
    # Upper hinge ear around (1047, 476)
    ux, uy = 1047 - bx0, 476 - by0
    d_bh.ellipse([ux - 13, uy - 13, ux + 13, uy + 13], fill=(238, 162, 34, 255), outline=(24, 18, 12, 255), width=2)
    d_bh.ellipse([ux - 7, uy - 7, ux + 7, uy + 7], fill=(162, 104, 36, 255), outline=(24, 18, 12, 255), width=2)
    # Lower tilt rod eyelet around (1019, 525)
    tx, ty = 1019 - bx0, 525 - by0
    d_bh.ellipse([tx - 8, ty - 8, tx + 8, ty + 8], fill=(212, 146, 56, 255), outline=(24, 18, 12, 255), width=2)
    d_bh.ellipse([tx - 4, ty - 4, tx + 4, ty + 4], fill=(138, 92, 42, 255), outline=(24, 18, 12, 255), width=1)
    # Restore crisp upper arm pixels over top-left of upper hinge
    bh_im.alpha_composite(bh_raw, (0, 0))
    bh_arr = np.array(bh_im, dtype=np.uint8)
    # Clean vertical outline on left seam x=934
    bh_arr[:, 0:2] = np.where(bh_arr[:, 0:2, 3:4] > 128, np.array([24, 18, 12, 255], dtype=np.uint8), bh_arr[:, 0:2])
    bh_out, _ = crop_and_pad(remove_small_specks(Image.fromarray(bh_arr, "RGBA"), min_area=20), pad=PAD_PX)
    bh_path = os.path.join(OUT_ROOT, "boom", "telehandler_boom_head_coupler.png")
    bh_out.save(bh_path, "PNG", optimize=True)
    print(f"[BOOM_HEAD] Saved {bh_path}: size={bh_out.size}, master_bbox={bh_bbox}")

    # 4. Hydraulic Cylinder Barrel & Piston
    cyl_crop = arr[555:685, 65:645].copy()
    cyl_crop[:, 564:] = (0, 0, 0, 0)
    c_fg = np.where(cyl_crop[:, 558, 3] > 128)[0]
    cy_t, cy_b = int(c_fg.min()), int(c_fg.max())
    cyl_crop[cy_t + 2:cy_b - 1, 559:562] = cyl_crop[cy_t + 2:cy_b - 1, 554:557]
    cyl_crop = draw_ink_line(cyl_crop, (562, cy_t + 1), (562, cy_b - 1), thickness=3, color=(15, 18, 22, 255))
    cyl_rgba = remove_small_specks(Image.fromarray(cyl_crop, "RGBA"), min_area=20)
    cyl_trim, _ = crop_and_pad(cyl_rgba, pad=0)
    hyd_scale = 0.39
    cyl_scaled = cyl_trim.resize((int(round(cyl_trim.width * hyd_scale)), int(round(cyl_trim.height * hyd_scale))), Image.LANCZOS)
    cyl_out, _ = crop_and_pad(cyl_scaled, pad=PAD_PX)
    cyl_out.save(os.path.join(OUT_ROOT, "hydraulics", "telehandler_boom_hydraulic_cylinder.png"), "PNG", optimize=True)

    pis_crop = arr[585:680, 685:1115].copy()
    pis_rgba = remove_small_specks(Image.fromarray(pis_crop, "RGBA"), min_area=20)
    pis_trim, _ = crop_and_pad(pis_rgba, pad=0)
    pis_scaled = pis_trim.resize((int(round(pis_trim.width * hyd_scale)), int(round(pis_trim.height * hyd_scale))), Image.LANCZOS)
    pis_out, _ = crop_and_pad(pis_scaled, pad=PAD_PX)
    pis_out.save(os.path.join(OUT_ROOT, "hydraulics", "telehandler_boom_hydraulic_piston.png"), "PNG", optimize=True)
    return bh_bbox


def build_attachments(master: Image.Image):
    # 1. Fork Carriage (follows carriage's natural dark inner seam cleanly)
    arr = np.array(master, dtype=np.uint8).copy()
    for y in range(454, 552):
        ref_px = arr[y, 1089].copy()
        if ref_px[3] > 200:
            arr[y, 1091:1096] = ref_px
            arr[y, 1096:1098] = (24, 18, 12, 255)
    # Keep vertical front plate (1065..1098, 439..553) + inner flange + lower rear bellcrank cleanly
    fc_poly = [
        (1065, 439), (1098, 439), (1098, 553), (1048, 553),
        (1038, 542), (1012, 536), (1011, 520), (1025, 509),
        (1041, 492), (1056, 474), (1062, 456), (1065, 444),
    ]
    fc_raw, fc_bbox = extract_polygon_from_rgba(Image.fromarray(arr, "RGBA"), fc_poly, pad=0)
    fc_arr = np.array(fc_raw, dtype=np.uint8)
    bx0, by0 = fc_bbox[0], fc_bbox[1]
    for ly in range(max(0, 490 - by0), min(fc_arr.shape[0], 525 - by0)):
        for lx in range(0, min(fc_arr.shape[1], 1034 - bx0)):
            r, g, b, a = fc_arr[ly, lx]
            if a > 0 and abs(int(r) - int(b)) < 25 and r > 105:
                fc_arr[ly, lx] = (0, 0, 0, 0)
    if 1098 - bx0 < fc_arr.shape[1]:
        fc_arr[:, 1098 - bx0:] = (0, 0, 0, 0)
    # Keep natural existing outline cleanly (no double offset line!)
    fc_img = Image.fromarray(fc_arr, "RGBA")
    fc_out, _ = crop_and_pad(remove_small_specks(fc_img, min_area=20), pad=PAD_PX)
    fc_path = os.path.join(OUT_ROOT, "attachments", "telehandler_fork_carriage.png")
    fc_out.save(fc_path, "PNG", optimize=True)
    print(f"[FORK_CARRIAGE] Saved {fc_path}: size={fc_out.size}, master_bbox={fc_bbox}")

    # 2. Fork Pair
    att_sheet = Image.open(ATTACH_DET_JPG)
    att_rgba = remove_white_bg_floodfill(att_sheet, white_thresh=242, halo_thresh=222)
    att_arr = np.array(att_rgba, dtype=np.uint8)
    fp_crop = remove_small_specks(Image.fromarray(att_arr[85:425, 525:1075], "RGBA"), min_area=20)
    fp_trim, _ = crop_and_pad(fp_crop, pad=0, clean_fringe=False)
    fp_scale = 208.0 / fp_trim.width
    fp_scaled = fp_trim.resize((int(round(fp_trim.width * fp_scale)), int(round(fp_trim.height * fp_scale))), Image.LANCZOS)
    fp_out, _ = crop_and_pad(fp_scaled, pad=PAD_PX)
    fp_out.save(os.path.join(OUT_ROOT, "attachments", "telehandler_fork_pair.png"), "PNG", optimize=True)

    # 3. Stowed Front Stabilizer Outrigger (trace actual rounded shoulder, zero protruding L-lines!)
    out_poly = [
        (952, 474), (994, 474), (1000, 480), (1006, 488), (1006, 558),
        (1011, 566), (1011, 587), (950, 587), (950, 564), (952, 558),
    ]
    out_img, out_bbox = extract_polygon_from_rgba(master, out_poly, pad=0)
    o_arr = np.array(out_img, dtype=np.uint8)
    bx0, by0 = out_bbox[0], out_bbox[1]
    # Stroke ONLY where opaque pixels meet transparent left/top edge (no straight lines into empty space!)
    fg = o_arr[:, :, 3] > 128
    bg_l = ~fg
    edge_px = np.zeros_like(fg)
    edge_px[:, 1:] |= fg[:, 1:] & bg_l[:, :-1]
    edge_px[1:, :] |= fg[1:, :] & bg_l[:-1, :]
    cut_zone = np.zeros_like(fg)
    cut_zone[:max(0, 562 - by0), :max(0, 960 - bx0)] = True
    cut_zone[:max(0, 480 - by0), :] = True
    edge_dil = cv2.dilate((edge_px & cut_zone).astype(np.uint8), np.ones((2, 2), np.uint8)) > 0
    o_arr[fg & edge_dil] = (22, 18, 14, 255)

    o_final, _ = crop_and_pad(remove_small_specks(Image.fromarray(o_arr, "RGBA"), min_area=25), pad=PAD_PX)
    out_path = os.path.join(OUT_ROOT, "attachments", "telehandler_outrigger.png")
    o_final.save(out_path, "PNG", optimize=True)
    print(f"[OUTRIGGER] Saved {out_path}: size={o_final.size}, master_bbox={out_bbox}")
    return fc_bbox, out_bbox


def build_details(master: Image.Image):
    att_sheet = Image.open(ATTACH_DET_JPG)
    att_rgba = remove_white_bg_floodfill(att_sheet, white_thresh=242, halo_thresh=222)
    att_arr = np.array(att_rgba, dtype=np.uint8)

    hl_crop = remove_small_specks(Image.fromarray(att_arr[530:795, 145:325], "RGBA"), min_area=15)
    hl_trim, _ = crop_and_pad(hl_crop, pad=0)
    hl_s = 84.0 / hl_trim.width
    hl_scaled = hl_trim.resize((int(round(hl_trim.width * hl_s)), int(round(hl_trim.height * hl_s))), Image.LANCZOS)
    hl_out, _ = crop_and_pad(hl_scaled, pad=PAD_PX)
    hl_out.save(os.path.join(OUT_ROOT, "details", "telehandler_headlights.png"), "PNG", optimize=True)

    rl_crop = remove_small_specks(Image.fromarray(att_arr[525:800, 505:645], "RGBA"), min_area=15)
    rl_trim, _ = crop_and_pad(rl_crop, pad=0)
    rl_s = 140.0 / rl_trim.height
    rl_scaled = rl_trim.resize((int(round(rl_trim.width * rl_s)), int(round(rl_trim.height * rl_s))), Image.LANCZOS)
    rl_out, _ = crop_and_pad(rl_scaled, pad=PAD_PX)
    rl_out.save(os.path.join(OUT_ROOT, "details", "telehandler_rear_lights.png"), "PNG", optimize=True)

    bc_crop = remove_small_specks(Image.fromarray(att_arr[565:755, 825:1005], "RGBA"), min_area=15)
    bc_trim, _ = crop_and_pad(bc_crop, pad=0)
    bc_s = 72.0 / bc_trim.height
    bc_scaled = bc_trim.resize((int(round(bc_trim.width * bc_s)), int(round(bc_trim.height * bc_s))), Image.LANCZOS)
    bc_out, _ = crop_and_pad(bc_scaled, pad=PAD_PX)
    bc_out.save(os.path.join(OUT_ROOT, "details", "telehandler_roof_beacon.png"), "PNG", optimize=True)

    m_arr = np.array(master, dtype=np.uint8).copy()
    ex_region = m_arr[195:365, 368:402].copy()
    ref_row = ex_region[72, :].copy()
    for ly in range(78, 150):
        ex_region[ly, :] = ref_row
    valid_x = np.where(ref_row[:, 3] > 64)[0]
    x_l, x_r = int(valid_x.min()), int(valid_x.max())
    ex_region[78:150, :x_l] = (0, 0, 0, 0)
    ex_region[78:150, x_r + 1:] = (0, 0, 0, 0)
    ex_region[150:, :] = (0, 0, 0, 0)
    ex_region = draw_ink_line(ex_region, (x_l, 149), (x_r, 149), thickness=2, color=(18, 20, 22, 255))
    ex_img = remove_small_specks(Image.fromarray(ex_region, "RGBA"), min_area=15)
    ex_out, _ = crop_and_pad(ex_img, pad=PAD_PX)
    ex_out.save(os.path.join(OUT_ROOT, "details", "telehandler_exhaust_pipe.png"), "PNG", optimize=True)
    print(f"[DETAILS] Saved headlights={hl_out.size}, rear_lights={rl_out.size}, beacon={bc_out.size}, exhaust={ex_out.size}")


def main():
    for d in SUBDIRS:
        os.makedirs(os.path.join(OUT_ROOT, d), exist_ok=True)
    master = build_master_reference()
    preserve_wheels()
    build_chassis()
    build_cabin()
    build_counterweight(master)
    build_mudguards(master)
    build_boom_and_hydraulics(master)
    build_attachments(master)
    build_details(master)
    print("All Telehandler modular sprites extracted & refined successfully.")


if __name__ == "__main__":
    main()
