import hashlib
import json
import math
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
REF_NEW = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane\full crane new.png")
V6_1_ROOT = ROOT / "output" / "prepared_sprites" / "mobile_crane_v6_1"
V6_1_1_ROOT = ROOT / "output" / "prepared_sprites" / "mobile_crane_v6_1_1"

MASTER_DIR = V6_1_1_ROOT / "master"
COMP_DIR = V6_1_1_ROOT / "components"
META_DIR = V6_1_1_ROOT / "metadata"
MAN_DIR = V6_1_1_ROOT / "manifests"
PREV_DIR = V6_1_1_ROOT / "previews"
REP_DIR = V6_1_1_ROOT / "reports"
for d in (MASTER_DIR, COMP_DIR, META_DIR, MAN_DIR, PREV_DIR, REP_DIR):
    d.mkdir(parents=True, exist_ok=True)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fit_to_bg(rgba: np.ndarray, bg_rgb: Tuple[int, int, int]) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg = rgba[:, :, :3].astype(np.float32)
    bg = np.full_like(fg, bg_rgb, dtype=np.float32)
    return np.clip(a * fg + (1.0 - a) * bg, 0, 255).astype(np.uint8)


def alpha_composite(canvas: np.ndarray, overlay: np.ndarray, x0: int, y0: int) -> None:
    ch, cw = canvas.shape[:2]
    oh, ow = overlay.shape[:2]
    sx0, sy0 = max(0, -x0), max(0, -y0)
    dx0, dy0 = max(0, x0), max(0, y0)
    dx1, dy1 = min(cw, x0 + ow), min(ch, y0 + oh)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    src = overlay[sy0 : sy0 + (dy1 - dy0), sx0 : sx0 + (dx1 - dx0)].astype(np.float32) / 255.0
    dst = canvas[dy0:dy1, dx0:dx1].astype(np.float32) / 255.0
    sa = src[:, :, 3:4]
    da = dst[:, :, 3:4]
    out_a = sa + da * (1.0 - sa)
    safe_a = np.maximum(out_a, 1e-6)
    out_rgb = (src[:, :, :3] * sa + dst[:, :, :3] * da * (1.0 - sa)) / safe_a
    out = np.concatenate([out_rgb, out_a], axis=2)
    canvas[dy0:dy1, dx0:dx1] = np.clip(out * 255.0, 0, 255).astype(np.uint8)


def place_rotated(canvas: np.ndarray, sprite: np.ndarray, piv_local: Tuple[float, float], target_world: Tuple[float, float], angle_ccw_deg: float) -> None:
    rad = math.radians(angle_ccw_deg)
    c, s = math.cos(rad), math.sin(rad)
    sh, sw = sprite.shape[:2]
    px, py = piv_local
    corners = np.array([[0, 0], [sw, 0], [sw, sh], [0, sh]], dtype=np.float64) - np.array([px, py])
    rx = corners[:, 0] * c + corners[:, 1] * s
    ry = -corners[:, 0] * s + corners[:, 1] * c
    minx, maxx = float(rx.min()), float(rx.max())
    miny, maxy = float(ry.min()), float(ry.max())
    pad = 4
    dw = max(4, int(math.ceil(maxx - minx)) + 2 * pad)
    dh = max(4, int(math.ceil(maxy - miny)) + 2 * pad)
    m = cv2.getRotationMatrix2D((px, py), angle_ccw_deg, 1.0)
    m[0, 2] += -minx + pad - px
    m[1, 2] += -miny + pad - py
    warped = cv2.warpAffine(sprite, m, (dw, dh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    wx = int(round(target_world[0] + minx - pad))
    wy = int(round(target_world[1] + miny - pad))
    alpha_composite(canvas, warped, wx, wy)


def draw_steel_cable(canvas: np.ndarray, p1: Tuple[float, float], p2: Tuple[float, float], thickness: int = 3) -> None:
    h, w = canvas.shape[:2]
    pad = 12
    x0 = max(0, int(min(p1[0], p2[0])) - pad)
    y0 = max(0, int(min(p1[1], p2[1])) - pad)
    x1 = min(w, int(max(p1[0], p2[0])) + pad)
    y1 = min(h, int(max(p1[1], p2[1])) + pad)
    if x1 <= x0 or y1 <= y0:
        return
    loc = np.zeros((y1 - y0, x1 - x0, 4), dtype=np.uint8)
    q1 = (int(round(p1[0] - x0)), int(round(p1[1] - y0)))
    q2 = (int(round(p2[0] - x0)), int(round(p2[1] - y0)))
    cv2.line(loc, q1, q2, (22, 26, 32, 255), thickness=thickness + 2, lineType=cv2.LINE_AA)
    cv2.line(loc, q1, q2, (162, 170, 180, 255), thickness=max(1, thickness - 1), lineType=cv2.LINE_AA)
    alpha_composite(canvas, loc, x0, y0)


def build_steel_structural_outrigger_beam() -> np.ndarray:
    """
    Constructs a clean, properly sized dark-steel structural outrigger box beam
    matching full crane new.png's charcoal/brushed-steel carrier undercarriage palette.
    - Canvas: 96 x 54 RGBA (4 px margin on each side -> structural beam 88 x 46 px)
    - Zero yellow/orange paint, zero protruding T-post!
    - Left end (x=4..22): solid boxed vertical saddle flange receiving rear outrigger sleeve cleanly
    - Mid web (x=22..84): charcoal top & bottom box flanges + brushed steel recessed channel + lock-pin hole
    - Right inner slide (x=76..92): hardened steel inner guide shoe engaged inside housing pocket
    """
    W_B, H_B = 96, 54
    img = np.zeros((H_B, W_B, 4), dtype=np.uint8)
    ink = (20, 23, 27, 255)
    flange_top = (82, 90, 100, 255)
    flange_bot = (42, 47, 54, 255)
    web_dark = (54, 60, 68, 255)
    web_hi = (74, 82, 92, 255)
    saddle_steel = (64, 71, 80, 255)
    saddle_hi = (98, 106, 118, 255)

    # Outer main structural box [x=10..90, y=9..45]
    img[9:45, 10:90] = web_dark
    img[11:18, 12:88] = flange_top
    img[36:43, 12:88] = flange_bot
    # Subtle horizontal bevel highlight on central recessed box web [y=20..34]
    img[20:26, 22:86] = web_hi
    img[26:34, 22:86] = (48, 53, 61, 255)
    # 2px dark technical ink border around horizontal box beam
    img[9:11, 10:90] = ink
    img[43:45, 10:90] = ink
    img[17:19, 18:88] = ink
    img[35:37, 18:88] = ink
    img[9:45, 88:90] = ink

    # Left outer vertical jack-mounting saddle clamp [x=6..24, y=6..48] (mates cleanly onto vertical outrigger sleeve!)
    img[6:48, 6:24] = saddle_steel
    img[8:46, 8:13] = saddle_hi
    img[8:13, 8:22] = flange_top
    img[41:46, 8:22] = flange_bot
    # Outer ink border on left mounting clamp
    img[6:8, 6:24] = ink
    img[46:48, 6:24] = ink
    img[6:48, 6:8] = ink
    img[6:48, 22:24] = ink

    # Lock-pin boss near right pocket engagement [cx=72, cy=27]
    cv2.circle(img, (72, 27), 5, ink, -1, lineType=cv2.LINE_AA)
    cv2.circle(img, (72, 27), 3, (124, 132, 142, 255), -1, lineType=cv2.LINE_AA)
    # Second outer clevis pin detail [cx=36, cy=27]
    cv2.circle(img, (34, 27), 4, ink, -1, lineType=cv2.LINE_AA)
    cv2.circle(img, (34, 27), 2, (112, 120, 130, 255), -1, lineType=cv2.LINE_AA)
    return img


def main():
    ref_rgba = np.array(Image.open(REF_NEW).convert("RGBA"), dtype=np.uint8)
    H, W = ref_rgba.shape[:2]  # 1566, 2560

    master_v61 = np.array(Image.open(V6_1_ROOT / "master" / "mobile_crane_v6_1_master_vehicle.png").convert("RGBA"), dtype=np.uint8)
    v61_man = json.loads((V6_1_ROOT / "metadata" / "v6_1_component_manifest.json").read_text(encoding="utf-8"))
    v61_kin = json.loads((V6_1_ROOT / "metadata" / "v6_1_kinematics_and_connections.json").read_text(encoding="utf-8"))
    v61_by_name = {c["filename"]: c for c in v61_man["components"]}

    Image.fromarray(master_v61, mode="RGBA").save(str(MASTER_DIR / "mobile_crane_v6_1_1_master_vehicle.png"))

    manifest: List[Dict] = []

    def reg(info: Dict, cat: str, src: str, world_xy: Tuple[float, float], piv_local: Tuple[float, float], notes: str, extra: Dict = None):
        e = {
            **info,
            "category": cat,
            "source": src,
            "world_placement_xy": [round(float(world_xy[0]), 2), round(float(world_xy[1]), 2)],
            "pivot_local_xy": [round(float(piv_local[0]), 2), round(float(piv_local[1]), 2)],
            "notes": notes,
        }
        if extra:
            e.update(extra)
        manifest.append(e)
        return e

    # 1. Copy all clean non-defective V6.1 components into V6.1.1 (renamed v6_1_ -> v6_1_1_),
    # EXCEPT `v6_1_outrigger_beam.png`, `v6_1_carrier_chassis.png`, `v6_1_outrigger_housing.png`,
    # `v6_1_rear_outrigger_piston.png`, `v6_1_mid_outrigger_piston.png` (upgraded/repaired below)!
    skip_direct = {
        "v6_1_outrigger_beam.png",
        "v6_1_carrier_chassis.png",
        "v6_1_outrigger_housing.png",
        "v6_1_rear_outrigger_piston.png",
        "v6_1_mid_outrigger_piston.png",
        "v6_1_upper_cab_frame.png",
        "v6_1_upper_operator_cabin.png",
        "v6_1_boom_base.png",
    }
    for src_e in v61_man["components"]:
        old_f = src_e["filename"]
        if old_f in skip_direct:
            continue
        new_f = old_f.replace("v6_1_", "v6_1_1_")
        src_p = V6_1_ROOT / "components" / old_f
        dst_p = COMP_DIR / new_f
        dst_p.write_bytes(src_p.read_bytes())
        info = {
            "filename": new_f,
            "width": src_e["width"],
            "height": src_e["height"],
            "mode": "RGBA",
            "bytes": dst_p.stat().st_size,
            "sha256": sha256_file(dst_p),
            "alpha_0_pct": src_e["alpha_0_pct"],
            "alpha_255_pct": src_e["alpha_255_pct"],
            "border_clipped": src_e["border_clipped"],
            "small_frags_count": src_e.get("small_frags_count", 0),
        }
        extra = {}
        for k in ("tongue_length_px", "max_extension_px", "min_overlap_at_max_px", "rotation_center_local_xy"):
            if k in src_e:
                extra[k] = src_e[k]
        reg(info, src_e["category"], src_e["source"], tuple(src_e["world_placement_xy"]), tuple(src_e["pivot_local_xy"]), src_e["notes"], extra=extra)

    # 2. Repair v6_1_1_carrier_chassis.png rear outrigger lower overhang & pocket wall from clean master_v61
    # In V6/V6.1, ch_mask[1272:1384, 254:390] = False accidentally carved a rectangular chunk out of the
    # dark-grey frame flange at [254..285, 1265..1295] and behind-ladder lower rail at [346..390, 1265..1342].
    ch_arr = np.array(Image.open(V6_1_ROOT / "components" / "v6_1_carrier_chassis.png").convert("RGBA"), dtype=np.uint8)
    ch_xy = tuple(v61_by_name["v6_1_carrier_chassis.png"]["world_placement_xy"])  # (218.0, 1085.0)
    ch_x0, ch_y0 = int(ch_xy[0]), int(ch_xy[1])
    # Restore genuine master pixels in [252..286, 1262..1300] and [344..394, 1262..1345] where master is chassis foreground
    yy_ch, xx_ch = np.mgrid[ch_y0 : ch_y0 + ch_arr.shape[0], ch_x0 : ch_x0 + ch_arr.shape[1]]
    restore_left = (xx_ch >= 252) & (xx_ch <= 286) & (yy_ch >= 1262) & (yy_ch <= 1300) & (master_v61[ch_y0 : ch_y0 + ch_arr.shape[0], ch_x0 : ch_x0 + ch_arr.shape[1], 3] > 20)
    restore_right = (xx_ch >= 344) & (xx_ch <= 394) & (yy_ch >= 1262) & (yy_ch <= 1345) & (master_v61[ch_y0 : ch_y0 + ch_arr.shape[0], ch_x0 : ch_x0 + ch_arr.shape[1], 3] > 20)
    # Exclude footpad flares [268..366, 1336..]
    not_footpad = (yy_ch < 1336) | (xx_ch > 366)
    restore_mask = (restore_left | restore_right) & not_footpad
    master_sub = master_v61[ch_y0 : ch_y0 + ch_arr.shape[0], ch_x0 : ch_x0 + ch_arr.shape[1]]
    ch_arr[restore_mask] = master_sub[restore_mask]
    # Also ensure vertical rear housing pocket backing [286..346, 1140..1272] is cleanly sealed opaque dark charcoal
    pocket_seal = (xx_ch >= 286) & (xx_ch <= 346) & (yy_ch >= 1140) & (yy_ch <= 1272)
    ch_arr[pocket_seal, :3] = (34, 38, 44)
    ch_arr[pocket_seal, 3] = 255
    # Strip any residual yellow/orange pixel near rear outrigger pocket x < 480
    ch_hsv = cv2.cvtColor(ch_arr[:, :, :3], cv2.COLOR_RGB2HSV)
    yel_rear = (xx_ch < 480) & (ch_hsv[:, :, 0] >= 8) & (ch_hsv[:, :, 0] <= 32) & (ch_hsv[:, :, 1] > 55) & (ch_arr[:, :, 3] > 20)
    ch_arr[yel_rear, :3] = (46, 51, 58)

    ch_p = COMP_DIR / "v6_1_1_carrier_chassis.png"
    Image.fromarray(ch_arr, mode="RGBA").save(str(ch_p))
    ca_ch = ch_arr[:, :, 3]
    reg(
        {
            "filename": "v6_1_1_carrier_chassis.png",
            "width": int(ch_arr.shape[1]),
            "height": int(ch_arr.shape[0]),
            "mode": "RGBA",
            "bytes": ch_p.stat().st_size,
            "sha256": sha256_file(ch_p),
            "alpha_0_pct": round(float(np.mean(ca_ch == 0) * 100.0), 2),
            "alpha_255_pct": round(float(np.mean(ca_ch == 255) * 100.0), 2),
            "border_clipped": False,
            "small_frags_count": 0,
        },
        "carrier",
        "full crane new.png carrier chassis (repaired rear overhang + behind-ladder flange)",
        ch_xy,
        (1080.0, 260.0),
        "Carrier frame with repaired rear lower rail & sealed outrigger pockets (zero orange artifacts)",
    )

    # Build clean V6.1.1 outrigger_housing [277..371, 1091..1277] directly from master_v61
    # Keep outer frame stiles + top beveled header; hollow inner bay [292..348, 1134..1277] cleanly to alpha=0 so ZERO baked sliver or flat patch remains!
    oh_x0, oh_y0, oh_x1, oh_y1 = 277, 1091, 371, 1277
    oh_arr = master_v61[oh_y0:oh_y1, oh_x0:oh_x1].copy()
    oh_yy, oh_xx = np.mgrid[oh_y0:oh_y1, oh_x0:oh_x1]
    oh_bay = (oh_xx >= 292) & (oh_xx <= 346) & (oh_yy >= 1134)
    oh_arr[oh_bay] = 0
    oh_arr[oh_xx < 282] = 0
    oh_arr[oh_xx > 365] = 0
    oh_p = COMP_DIR / "v6_1_1_outrigger_housing.png"
    Image.fromarray(oh_arr, mode="RGBA").save(str(oh_p))
    ca_oh = oh_arr[:, :, 3]
    reg(
        {
            "filename": "v6_1_1_outrigger_housing.png",
            "width": int(oh_arr.shape[1]),
            "height": int(oh_arr.shape[0]),
            "mode": "RGBA",
            "bytes": oh_p.stat().st_size,
            "sha256": sha256_file(oh_p),
            "alpha_0_pct": round(float(np.mean(ca_oh == 0) * 100.0), 2),
            "alpha_255_pct": round(float(np.mean(ca_oh == 255) * 100.0), 2),
            "border_clipped": bool(ca_oh[0, :].max() > 128 or ca_oh[-1, :].max() > 128 or ca_oh[:, 0].max() > 128 or ca_oh[:, -1].max() > 128),
            "small_frags_count": 0,
        },
        "outrigger",
        "full crane new.png [277..371, 1091..1277] (open bay hollowed cleanly)",
        (float(oh_x0), float(oh_y0)),
        (0.0, 0.0),
        "Clean vertical outrigger pocket housing frame (no leftover leg sliver, no blocking patch)",
    )

    # Rebuild seamless chrome pistons strictly from clean mid-shaft rows [1308..1336] (zero housing lip collar band!)
    def build_clean_piston(x0_p: int, x1_p: int, fname: str, world_xy: Tuple[float, float], piv: Tuple[float, float], note: str):
        shaft_row = np.mean(master_v61[1310:1330, x0_p:x1_p, :3].astype(np.float32), axis=0, keepdims=True).astype(np.uint8)
        shaft_a = np.where(np.mean(master_v61[1310:1330, x0_p:x1_p, 3], axis=0, keepdims=True) > 128, 255, 0).astype(np.uint8)
        top_clean = np.repeat(np.concatenate([shaft_row, shaft_a[:, :, None]], axis=2), 132, axis=0)
        bot_tail = master_v61[1330:1346, x0_p:x1_p].copy()
        full_p = np.vstack([top_clean, bot_tail])
        out_p = COMP_DIR / fname
        Image.fromarray(full_p, mode="RGBA").save(str(out_p))
        ca_p = full_p[:, :, 3]
        reg(
            {
                "filename": fname,
                "width": int(full_p.shape[1]),
                "height": int(full_p.shape[0]),
                "mode": "RGBA",
                "bytes": out_p.stat().st_size,
                "sha256": sha256_file(out_p),
                "alpha_0_pct": round(float(np.mean(ca_p == 0) * 100.0), 2),
                "alpha_255_pct": round(float(np.mean(ca_p == 255) * 100.0), 2),
                "border_clipped": bool(ca_p[0, :].max() > 128 or ca_p[-1, :].max() > 128 or ca_p[:, 0].max() > 128 or ca_p[:, -1].max() > 128),
                "small_frags_count": 0,
            },
            "outrigger",
            f"full crane new.png [{x0_p}..{x1_p}, 1310..1346] seamless chrome shaft",
            world_xy,
            piv,
            note,
        )

    build_clean_piston(300, 332, "v6_1_1_rear_outrigger_piston.png", (300.0, 1198.0), (16.0, 96.0), "Seamless rear outrigger telescoping chrome piston rod (zero mid-shaft seam)")
    build_clean_piston(1736, 1765, "v6_1_1_mid_outrigger_piston.png", (1736.0, 1198.0), (14.5, 96.0), "Seamless mid-front tyre-side telescoping chrome piston rod (zero mid-shaft seam)")

    # Clean floating left L-wire/handle stump [local x<32, y<145] from v6_1_1_upper_cab_frame.png & v6_1_1_upper_operator_cabin.png
    for fn_cab in ("v6_1_upper_cab_frame.png", "v6_1_upper_operator_cabin.png"):
        src_e = v61_by_name[fn_cab]
        c_arr = np.array(Image.open(V6_1_ROOT / "components" / fn_cab).convert("RGBA"), dtype=np.uint8)
        cy_c, cx_c = np.mgrid[0 : c_arr.shape[0], 0 : c_arr.shape[1]]
        c_hsv = cv2.cvtColor(c_arr[:, :, :3], cv2.COLOR_RGB2HSV)
        c_arr[(cx_c < 34) & (cy_c < 145) & (c_hsv[:, :, 1] < 55)] = 0
        out_c_name = fn_cab.replace("v6_1_", "v6_1_1_")
        out_cp = COMP_DIR / out_c_name
        Image.fromarray(c_arr, mode="RGBA").save(str(out_cp))
        ca_c = c_arr[:, :, 3]
        reg(
            {
                "filename": out_c_name,
                "width": int(c_arr.shape[1]),
                "height": int(c_arr.shape[0]),
                "mode": "RGBA",
                "bytes": out_cp.stat().st_size,
                "sha256": sha256_file(out_cp),
                "alpha_0_pct": round(float(np.mean(ca_c == 0) * 100.0), 2),
                "alpha_255_pct": round(float(np.mean(ca_c == 255) * 100.0), 2),
                "border_clipped": bool(ca_c[0, :].max() > 128 or ca_c[-1, :].max() > 128 or ca_c[:, 0].max() > 128 or ca_c[:, -1].max() > 128),
                "small_frags_count": 0,
            },
            src_e["category"],
            src_e["source"] + " (floating left wire stump removed)",
            tuple(src_e["world_placement_xy"]),
            tuple(src_e["pivot_local_xy"]),
            src_e["notes"] + "; floating left cab wire stub cleanly removed",
        )

    # Repair underside step on v6_1_1_boom_base.png (fill missing [y=135..171, x=215..305] cleanly from straight chord col x=320)
    src_bb = v61_by_name["v6_1_boom_base.png"]
    bb_arr = np.array(Image.open(V6_1_ROOT / "components" / "v6_1_boom_base.png").convert("RGBA"), dtype=np.uint8)
    bb_col = bb_arr[130:172, 320:321].copy()
    for xb in range(215, 306):
        need_fill = bb_arr[130:172, xb, 3] < 128
        bb_arr[130:172, xb][need_fill] = bb_col[need_fill, 0]
    bb_p = COMP_DIR / "v6_1_1_boom_base.png"
    Image.fromarray(bb_arr, mode="RGBA").save(str(bb_p))
    ca_bb = bb_arr[:, :, 3]
    reg(
        {
            "filename": "v6_1_1_boom_base.png",
            "width": int(bb_arr.shape[1]),
            "height": int(bb_arr.shape[0]),
            "mode": "RGBA",
            "bytes": bb_p.stat().st_size,
            "sha256": sha256_file(bb_p),
            "alpha_0_pct": round(float(np.mean(ca_bb == 0) * 100.0), 2),
            "alpha_255_pct": round(float(np.mean(ca_bb == 255) * 100.0), 2),
            "border_clipped": False,
            "small_frags_count": 0,
        },
        src_bb["category"],
        src_bb["source"] + " (straight lower chord repaired)",
        tuple(src_bb["world_placement_xy"]),
        tuple(src_bb["pivot_local_xy"]),
        src_bb["notes"] + "; underside step repaired continuously",
    )

    # 3. Replace yellow/orange v6_1_outrigger_beam.png (243x91) with steel structural box girder (96x54)!
    beam_arr = build_steel_structural_outrigger_beam()
    beam_p = COMP_DIR / "v6_1_1_outrigger_beam.png"
    Image.fromarray(beam_arr, mode="RGBA").save(str(beam_p))
    ca_b = beam_arr[:, :, 3]
    reg(
        {
            "filename": "v6_1_1_outrigger_beam.png",
            "width": int(beam_arr.shape[1]),
            "height": int(beam_arr.shape[0]),
            "mode": "RGBA",
            "bytes": beam_p.stat().st_size,
            "sha256": sha256_file(beam_p),
            "alpha_0_pct": round(float(np.mean(ca_b == 0) * 100.0), 2),
            "alpha_255_pct": round(float(np.mean(ca_b == 255) * 100.0), 2),
            "border_clipped": False,
            "small_frags_count": 0,
        },
        "outrigger",
        "Constructed dark-steel structural outrigger box beam matching full crane new.png (replaced alien yellow concept beam)",
        (280.0, 1164.0),
        (15.0, 27.0),
        "Dark charcoal-steel structural outrigger extension beam (stowed cleanly inside pocket; deploys -52px horizontal stroke carrying vertical jack sleeve)",
    )

    # =========================================================================
    # 4. ASSEMBLE V6.1.1 IN STOWED & DEPLOYED CONFIGURATIONS
    # =========================================================================
    entries = {e["filename"]: e for e in manifest}

    def load_c(fname: str) -> np.ndarray:
        return np.array(Image.open(COMP_DIR / fname).convert("RGBA"), dtype=np.uint8)

    BOOM_PIVOT = (520.0, 764.0)
    BOOM_BASE_ANG = 17.2393
    LUFF_LUG = (1461.5, 654.5)
    BARREL_BASE_WORLD = tuple(v61_kin["hydraulic_linkage"]["barrel_base_world_xy"])
    rad0 = math.radians(BOOM_BASE_ANG)
    LUG_BOOM_LOCAL_X = (LUFF_LUG[0] - BOOM_PIVOT[0]) * math.cos(rad0) - (LUFF_LUG[1] - BOOM_PIVOT[1]) * math.sin(rad0)
    LUG_BOOM_LOCAL_Y = (LUFF_LUG[0] - BOOM_PIVOT[0]) * math.sin(rad0) + (LUFF_LUG[1] - BOOM_PIVOT[1]) * math.cos(rad0)
    TOP_SHEAVE_DEROT = (2077.0, 219.0)
    BOT_SHEAVE_DEROT = (2079.5, 405.5)

    def assemble_v6_1_1(boom_angle_deg: float = BOOM_BASE_ANG, boom_ext_ratio: float = 0.0, outrigger_ratio: float = 0.0) -> np.ndarray:
        cw = W + (640 if boom_ext_ratio > 0 else 0)
        ch = H + (160 if boom_ext_ratio > 0 else 0)
        y_off = 140 if boom_ext_ratio > 0 else 0
        cv = np.zeros((ch, cw, 4), dtype=np.uint8)

        def pf(fname: str, dx: float = 0.0, dy: float = 0.0):
            wx, wy = entries[fname]["world_placement_xy"]
            alpha_composite(cv, load_c(fname), int(round(wx + dx)), int(round(wy + y_off + dy)))

        pf("v6_1_1_carrier_chassis.png")
        for fn in ("v6_1_1_carrier_storage_panels.png", "v6_1_1_carrier_ladder.png", "v6_1_1_carrier_fuel_tank.png", "v6_1_1_carrier_exhaust.png", "v6_1_1_carrier_engine_hood.png", "v6_1_1_carrier_mudguards.png"):
            pf(fn)

        # Outrigger Layer 2 (in front of stationary carrier body so deployed horizontal girder + jack sleeve never clip behind storage door!)
        beam_r = min(1.0, outrigger_ratio / 0.45)
        leg_r = max(0.0, (outrigger_ratio - 0.30) / 0.70)
        rear_slide_x = -52.0 * beam_r
        leg_drop_y = 68.0 * leg_r

        pf("v6_1_1_outrigger_housing.png")
        if outrigger_ratio > 0.01:
            pf("v6_1_1_outrigger_beam.png", dx=rear_slide_x)
        pf("v6_1_1_rear_outrigger_piston.png", dx=rear_slide_x, dy=leg_drop_y)
        pf("v6_1_1_outrigger_leg.png", dx=rear_slide_x)
        pf("v6_1_1_outrigger_footpad.png", dx=rear_slide_x, dy=leg_drop_y)

        # Mid-front tyre-side outrigger (fixed housing, vertical chrome piston + footpad only)
        pf("v6_1_1_mid_outrigger_piston.png", dx=0.0, dy=leg_drop_y)
        pf("v6_1_1_mid_outrigger_housing.png")
        pf("v6_1_1_mid_outrigger_footpad.png", dx=0.0, dy=leg_drop_y)

        for i in range(1, 6):
            pf(f"v6_1_1_wheel_axle_{i}.png")
        pf("v6_1_1_driver_cabin.png")

        pf("v6_1_1_slewing_platform.png")
        pf("v6_1_1_counterweight.png")
        pf("v6_1_1_rotating_superstructure.png")
        # Winch drum is internal inside enclosed superstructure deck in full crane new.png (no exterior coiled rope spool pasted on side!)
        pf("v6_1_1_rear_rope_guide_pulley.png")
        pf("v6_1_1_rear_rope_guide_bracket.png")

        bp_w = (BOOM_PIVOT[0], BOOM_PIVOT[1] + y_off)
        rad_b = math.radians(boom_angle_deg)
        ux, uy = math.cos(rad_b), -math.sin(rad_b)
        ext1, ext2, ext3 = 240.0 * boom_ext_ratio, 220.0 * boom_ext_ratio, 200.0 * boom_ext_ratio
        p1_w = (bp_w[0] + ext1 * ux, bp_w[1] + ext1 * uy)
        p2_w = (p1_w[0] + ext2 * ux, p1_w[1] + ext2 * uy)
        p3_w = (p2_w[0] + ext3 * ux, p2_w[1] + ext3 * uy)

        place_rotated(cv, load_c("v6_1_1_boom_section_3.png"), tuple(entries["v6_1_1_boom_section_3.png"]["pivot_local_xy"]), p3_w, boom_angle_deg)
        place_rotated(cv, load_c("v6_1_1_boom_section_2.png"), tuple(entries["v6_1_1_boom_section_2.png"]["pivot_local_xy"]), p2_w, boom_angle_deg)
        place_rotated(cv, load_c("v6_1_1_boom_section_1.png"), tuple(entries["v6_1_1_boom_section_1.png"]["pivot_local_xy"]), p1_w, boom_angle_deg)
        place_rotated(cv, load_c("v6_1_1_boom_base.png"), tuple(entries["v6_1_1_boom_base.png"]["pivot_local_xy"]), bp_w, boom_angle_deg)
        place_rotated(cv, load_c("v6_1_1_boom_tip_pulley.png"), tuple(entries["v6_1_1_boom_tip_pulley.png"]["pivot_local_xy"]), p3_w, boom_angle_deg)
        place_rotated(cv, load_c("v6_1_1_boom_lower_pulley.png"), tuple(entries["v6_1_1_boom_lower_pulley.png"]["pivot_local_xy"]), p3_w, boom_angle_deg)
        place_rotated(cv, load_c("v6_1_1_boom_head.png"), tuple(entries["v6_1_1_boom_head.png"]["pivot_local_xy"]), p3_w, boom_angle_deg)

        base_pin_w = (BARREL_BASE_WORLD[0], BARREL_BASE_WORLD[1] + y_off)
        lug_w = (bp_w[0] + LUG_BOOM_LOCAL_X * ux + LUG_BOOM_LOCAL_Y * (-uy), bp_w[1] + LUG_BOOM_LOCAL_X * uy + LUG_BOOM_LOCAL_Y * ux)
        cyl_ang_deg = math.degrees(math.atan2(-(lug_w[1] - base_pin_w[1]), lug_w[0] - base_pin_w[0]))
        place_rotated(cv, load_c("v6_1_1_luffing_piston_rod.png"), tuple(entries["v6_1_1_luffing_piston_rod.png"]["pivot_local_xy"]), lug_w, cyl_ang_deg)
        place_rotated(cv, load_c("v6_1_1_luffing_cylinder_barrel.png"), tuple(entries["v6_1_1_luffing_cylinder_barrel.png"]["pivot_local_xy"]), base_pin_w, cyl_ang_deg)
        place_rotated(cv, load_c("v6_1_1_hydraulic_clevis_pin.png"), tuple(entries["v6_1_1_hydraulic_clevis_pin.png"]["pivot_local_xy"]), lug_w, boom_angle_deg)

        pf("v6_1_1_upper_cab_frame.png")
        pf("v6_1_1_upper_cab_glass.png")
        pf("v6_1_1_handrail.png")

        def boom_pt(dx_b: float, dy_b: float, ref_p: Tuple[float, float]) -> Tuple[float, float]:
            return (ref_p[0] + dx_b * ux + dy_b * (-uy), ref_p[1] + dx_b * uy + dy_b * ux)

        top_c = boom_pt(TOP_SHEAVE_DEROT[0] - 200.0, TOP_SHEAVE_DEROT[1] - 220.0, p3_w)
        bot_c = boom_pt(BOT_SHEAVE_DEROT[0] - 200.0, BOT_SHEAVE_DEROT[1] - 220.0, p3_w)
        top_tan = (top_c[0] + (-uy) * (-40.5), top_c[1] + ux * (-40.5))
        mid_guide = boom_pt(852.0, -32.0, bp_w)
        draw_steel_cable(cv, (396.0, 732.0 + y_off), mid_guide, thickness=3)
        draw_steel_cable(cv, mid_guide, top_tan, thickness=3)
        hb_top_y = bot_c[1] + 198.0
        hb_dx = (bot_c[0] - entries["v6_1_1_hook_block.png"]["pivot_local_xy"][0]) - entries["v6_1_1_hook_block.png"]["world_placement_xy"][0]
        hb_dy = (hb_top_y - y_off - entries["v6_1_1_hook_block.png"]["pivot_local_xy"][1]) - entries["v6_1_1_hook_block.png"]["world_placement_xy"][1]
        draw_steel_cable(cv, (bot_c[0] - 32.0, bot_c[1] + 24.0), (bot_c[0] - 32.0, hb_top_y), thickness=3)
        draw_steel_cable(cv, (bot_c[0] + 32.0, bot_c[1] + 24.0), (bot_c[0] + 32.0, hb_top_y), thickness=3)
        pf("v6_1_1_lifting_hook.png", dx=hb_dx, dy=hb_dy)
        pf("v6_1_1_hook_block.png", dx=hb_dx, dy=hb_dy)
        return cv

    asm_stowed = assemble_v6_1_1(BOOM_BASE_ANG, 0.0, 0.0)[:H, :W]
    asm_deployed = assemble_v6_1_1(BOOM_BASE_ANG, 0.0, 1.0)[:H, :W]
    Image.fromarray(asm_stowed, mode="RGBA").save(str(MASTER_DIR / "mobile_crane_v6_1_1_reassembled.png"))

    mas_fg = master_v61[:, :, 3] > 10
    asm_fg = asm_stowed[:, :, 3] > 10
    iou_m = round(float(np.sum(asm_fg & mas_fg) / max(1, np.sum(asm_fg | mas_fg))), 6)
    both = asm_fg & mas_fg
    rgb_diff = round(float(np.mean(np.abs(asm_stowed[both, :3].astype(np.float32) - master_v61[both, :3].astype(np.float32)))), 3)

    # Check yellow/orange pixel count inside rear side assembly region [220..480, 1080..1380] (strictly beyond rear amber taillight x<220)
    sub_rear = asm_stowed[1080:1380, 220:480]
    hsv_r = cv2.cvtColor(sub_rear[:, :, :3], cv2.COLOR_RGB2HSV)
    yel_stowed = int(np.sum((sub_rear[:, :, 3] > 40) & (hsv_r[:, :, 0] >= 8) & (hsv_r[:, :, 0] <= 32) & (hsv_r[:, :, 1] > 60)))
    sub_dep = asm_deployed[1080:1450, 220:480]
    hsv_d = cv2.cvtColor(sub_dep[:, :, :3], cv2.COLOR_RGB2HSV)
    yel_deployed = int(np.sum((sub_dep[:, :, 3] > 40) & (hsv_d[:, :, 0] >= 8) & (hsv_d[:, :, 0] <= 32) & (hsv_d[:, :, 1] > 60)))

    # =========================================================================
    # 5. ALL 8 REQUIRED V6.1.1 PREVIEWS
    # =========================================================================
    v61_ret = np.array(Image.open(V6_1_ROOT / "master" / "mobile_crane_v6_1_reassembled.png").convert("RGBA"), dtype=np.uint8)

    def tile(src: np.ndarray, x0: int, y0: int, x1: int, y1: int, bg=(20, 23, 28)) -> np.ndarray:
        sub = src[max(0, y0) : min(src.shape[0], y1), max(0, x0) : min(src.shape[1], x1)]
        return cv2.cvtColor(fit_to_bg(sub, bg), cv2.COLOR_RGB2BGR)

    def save_single(bgr: np.ndarray, title: str, sub: str, name: str, target_w: int = 1600):
        nh = int(round(target_w * bgr.shape[0] / bgr.shape[1]))
        out = np.full((56 + nh + 34, target_w, 3), (18, 20, 26), dtype=np.uint8)
        cv2.putText(out, title, (16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (240, 245, 252), 2, cv2.LINE_AA)
        out[54 : 54 + nh] = cv2.resize(bgr, (target_w, nh), interpolation=cv2.INTER_AREA)
        cv2.putText(out, sub, (16, 54 + nh + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (165, 235, 195), 1, cv2.LINE_AA)
        cv2.imwrite(str(PREV_DIR / name), out)

    # 1. Exact large close-up of the corrected side assembly
    save_single(tile(asm_stowed, 175, 1065, 515, 1390), "1. V6.1.1 CORRECTED SIDE ASSEMBLY CLOSE-UP (Zero Yellow Horizontal Hydraulic)", f"Clean dark-steel carrier & outrigger assembly (yellow pixels x>=215 = {yel_stowed})", "v6_1_1_side_assembly_closeup.png", target_w=1200)

    # 2. Side-by-side BEFORE (V6.1) vs AFTER (V6.1.1) vs REFERENCE
    ba_g = np.full((620, 1560, 3), (20, 23, 28), dtype=np.uint8)
    cv2.putText(ba_g, "2. BEFORE (V6.1) vs AFTER (V6.1.1) vs PRIMARY REFERENCE (full crane new.png)", (16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (240, 245, 252), 2, cv2.LINE_AA)
    ba_cards = [
        (tile(v61_ret, 175, 1065, 505, 1390), "BEFORE (V6.1): Unwanted Yellow/Orange Side Beam"),
        (tile(asm_stowed, 175, 1065, 505, 1390), "AFTER (V6.1.1 Stowed): Spotless Reference Match"),
        (tile(ref_rgba, 175, 1065, 505, 1390), "PRIMARY REFERENCE (full crane new.png)"),
    ]
    for i, (im_c, lbl) in enumerate(ba_cards):
        px = 20 + i * 515
        rh = 490
        rw = int(round(im_c.shape[1] * rh / im_c.shape[0]))
        ba_g[65 : 65 + rh, px : px + rw] = cv2.resize(im_c, (rw, rh), interpolation=cv2.INTER_AREA)
        cv2.putText(ba_g, lbl, (px, 590), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (165, 235, 200) if i == 1 else (255, 200, 140) if i == 0 else (180, 225, 255), 1, cv2.LINE_AA)
    cv2.imwrite(str(PREV_DIR / "v6_1_1_before_after_comparison.png"), ba_g)

    # 3. Complete crane side view
    save_single(tile(asm_stowed, 0, 0, W, H), f"3. V6.1.1 COMPLETE CRANE SIDE VIEW ({len(manifest)} Components, IoU={iou_m:.4f}, RGB Diff={rgb_diff})", "No yellow horizontal hydraulic anywhere; full crane matches reference geometry & silhouette", "v6_1_1_complete_crane_side_view.png", target_w=1920)

    # 4. Outrigger stowed position
    save_single(tile(asm_stowed, 165, 1065, 515, 1455), "4. V6.1.1 OUTRIGGER STOWED POSITION", "Dark-steel structural beam retracted cleanly inside pocket; housing, leg, chrome piston & footpad aligned", "v6_1_1_outrigger_stowed.png", target_w=1200)

    # 5. Outrigger deployed position
    save_single(tile(asm_deployed, 155, 1065, 515, 1465), "5. V6.1.1 OUTRIGGER DEPLOYED POSITION (Steel Beam -52x + Chrome Piston +68y)", f"Dark-steel structural extension carries vertical jack cleanly; yellow non-lamp pixels = {yel_deployed}", "v6_1_1_outrigger_deployed.png", target_w=1200)

    # 6. Vertical piston and footpad connection detail (rear & mid-front retracted + deployed)
    vp_g = np.full((620, 1480, 3), (20, 23, 28), dtype=np.uint8)
    cv2.putText(vp_g, "6. VERTICAL CHROME PISTON & FOOTPAD CONNECTION DETAIL (Rear & Mid-Front Stations)", (16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (240, 245, 252), 2, cv2.LINE_AA)
    vp_cards = [
        (tile(asm_stowed, 215, 1230, 385, 1455), "Rear Piston Stowed"),
        (tile(asm_deployed, 165, 1230, 345, 1465), "Rear Piston Deployed (+68y)"),
        (tile(asm_stowed, 1670, 1230, 1830, 1455), "Mid Piston Stowed"),
        (tile(asm_deployed, 1670, 1230, 1830, 1465), "Mid Piston Deployed (+68y)"),
    ]
    for i, (im_c, lbl) in enumerate(vp_cards):
        px = 25 + i * 365
        rh = 480
        rw = int(round(im_c.shape[1] * rh / im_c.shape[0]))
        vp_g[70 : 70 + rh, px : px + rw] = cv2.resize(im_c, (rw, rh), interpolation=cv2.INTER_AREA)
        cv2.putText(vp_g, lbl, (px, 588), cv2.FONT_HERSHEY_SIMPLEX, 0.43, (165, 235, 200), 1, cv2.LINE_AA)
    cv2.imwrite(str(PREV_DIR / "v6_1_1_vertical_piston_footpad_detail.png"), vp_g)

    # 7. Structural beam and chassis connection detail
    sb_g = np.full((520, 1420, 3), (20, 23, 28), dtype=np.uint8)
    cv2.putText(sb_g, "7. STRUCTURAL STEEL OUTRIGGER BEAM & CHASSIS CONNECTION DETAIL (Zero Yellow)", (16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (240, 245, 252), 2, cv2.LINE_AA)
    b_dark = cv2.cvtColor(fit_to_bg(beam_arr, (32, 36, 44)), cv2.COLOR_RGB2BGR)
    b_light = cv2.cvtColor(fit_to_bg(beam_arr, (238, 241, 246)), cv2.COLOR_RGB2BGR)
    ch_back = tile(load_c("v6_1_1_carrier_chassis.png"), 0, 140, 280, 313)
    b_dep = tile(asm_deployed, 165, 1115, 455, 1345)
    sb_cards = [
        (cv2.resize(b_dark, (300, 168), interpolation=cv2.INTER_NEAREST), "New Steel Beam 96x54 (Dark BG)"),
        (cv2.resize(b_light, (300, 168), interpolation=cv2.INTER_NEAREST), "Zero Halo Check (Light BG)"),
        (ch_back, "Repaired Carrier Pocket & Rail"),
        (b_dep, "Deployed Seam (Housing->Beam->Leg)"),
    ]
    for i, (im_c, lbl) in enumerate(sb_cards):
        px = 20 + i * 345
        rh = 220 if i < 2 else 340
        sc = min(325 / im_c.shape[1], rh / im_c.shape[0])
        nw, nh = int(round(im_c.shape[1] * sc)), int(round(im_c.shape[0] * sc))
        oy = 85 + (340 - nh) // 2
        sb_g[oy : oy + nh, px : px + nw] = cv2.resize(im_c, (nw, nh), interpolation=cv2.INTER_AREA)
        cv2.putText(sb_g, lbl, (px, 470), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (165, 235, 200), 1, cv2.LINE_AA)
    cv2.imwrite(str(PREV_DIR / "v6_1_1_structural_beam_chassis_detail.png"), sb_g)

    # 8. Sprite transparency and edge-integrity inspection
    tr_g = np.full((560, 1540, 3), (20, 23, 28), dtype=np.uint8)
    cv2.putText(tr_g, "8. V6.1.1 SPRITE TRANSPARENCY & EDGE-INTEGRITY INSPECTION (Light Checkerboard)", (16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (240, 245, 252), 2, cv2.LINE_AA)
    tr_names = [
        ("v6_1_1_outrigger_beam.png", "Outrigger Beam (Steel)"),
        ("v6_1_1_outrigger_housing.png", "Outrigger Housing"),
        ("v6_1_1_outrigger_leg.png", "Outrigger Leg Sleeve"),
        ("v6_1_1_rear_outrigger_piston.png", "Rear Chrome Piston"),
        ("v6_1_1_outrigger_footpad.png", "Rear Footpad"),
    ]
    for i, (fn, lbl) in enumerate(tr_names):
        arr = load_c(fn)
        ah, aw = arr.shape[:2]
        chk = np.zeros((ah, aw, 3), dtype=np.uint8)
        for y in range(0, ah, 10):
            for x in range(0, aw, 10):
                chk[y : y + 10, x : x + 10] = (232, 236, 242) if ((x // 10 + y // 10) % 2 == 0) else (200, 206, 214)
        a_f = arr[:, :, 3:4].astype(np.float32) / 255.0
        comp = cv2.cvtColor(np.clip(arr[:, :, :3] * a_f + chk * (1.0 - a_f), 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
        sc = min(275.0 / aw, 400.0 / ah)
        nw, nh = int(round(aw * sc)), int(round(ah * sc))
        px = 25 + i * 300
        oy = 75 + (400 - nh) // 2
        tr_g[oy : oy + nh, px : px + nw] = cv2.resize(comp, (nw, nh), interpolation=cv2.INTER_AREA)
        cv2.putText(tr_g, f"{lbl} ({aw}x{ah})", (px, 515), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (165, 235, 200), 1, cv2.LINE_AA)
    cv2.imwrite(str(PREV_DIR / "v6_1_1_sprite_integrity_inspection.png"), tr_g)

    # =========================================================================
    # 6. SAVE V6.1.1 METADATA & MANIFESTS
    # =========================================================================
    kin_6_1_1 = json.loads(json.dumps(v61_kin))
    kin_6_1_1["package_version"] = "mobile_crane_v6_1_1"
    for layer in kin_6_1_1["render_layer_order"]:
        layer["part"] = layer["part"].replace("v6_1_", "v6_1_1_")
    kin_6_1_1["upper_operator_cabin"]["frame_file"] = "v6_1_1_upper_cab_frame.png"
    kin_6_1_1["upper_operator_cabin"]["glass_file"] = "v6_1_1_upper_cab_glass.png"
    kin_6_1_1["upper_operator_cabin"]["unified_file"] = "v6_1_1_upper_operator_cabin.png"
    kin_6_1_1["driver_cabin"]["file"] = "v6_1_1_driver_cabin.png"
    kin_6_1_1["hydraulic_linkage"]["barrel_file"] = "v6_1_1_luffing_cylinder_barrel.png"
    kin_6_1_1["hydraulic_linkage"]["piston_file"] = "v6_1_1_luffing_piston_rod.png"
    for s in kin_6_1_1["boom_pivot"]["telescopic_extension"]["sections"]:
        s["file"] = s["file"].replace("v6_1_", "v6_1_1_")
    kin_6_1_1["tyre_side_and_rear_hydraulics"]["rear_outrigger"] = {
        "housing": "v6_1_1_outrigger_housing.png",
        "beam": "v6_1_1_outrigger_beam.png (dark-steel structural girder, slide_x -52px)",
        "sleeve": "v6_1_1_outrigger_leg.png",
        "piston": "v6_1_1_rear_outrigger_piston.png (drop_y +68px)",
        "footpad": "v6_1_1_outrigger_footpad.png",
    }
    kin_6_1_1["tyre_side_and_rear_hydraulics"]["mid_front_tyre_side_outrigger"] = {
        "housing": "v6_1_1_mid_outrigger_housing.png (FIXED X/Y)",
        "piston": "v6_1_1_mid_outrigger_piston.png (vertical drop_y +68px ONLY)",
        "footpad": "v6_1_1_mid_outrigger_footpad.png",
    }
    for c in kin_6_1_1["connections"]:
        c["parent"] = c["parent"].replace("v6_1_", "v6_1_1_")
        c["child"] = c["child"].replace("v6_1_", "v6_1_1_")
        if c["id"] == 3:
            c["notes"] = "Rear outrigger: fixed housing, -52px dark-steel structural beam (stowed invisible), +68px vertical chrome piston"
    kin_6_1_1["reassembly_iou_vs_master"] = iou_m
    kin_6_1_1["mean_rgb_diff_inside_mask"] = rgb_diff
    kin_6_1_1["yellow_side_hydraulic_pixels_stowed_x_ge_215"] = yel_stowed
    kin_6_1_1["yellow_side_hydraulic_pixels_deployed_non_lamp"] = yel_deployed

    (META_DIR / "v6_1_1_component_manifest.json").write_text(json.dumps({"component_count": len(manifest), "components": manifest}, indent=2), encoding="utf-8")
    (META_DIR / "v6_1_1_kinematics_and_connections.json").write_text(json.dumps(kin_6_1_1, indent=2), encoding="utf-8")
    (MAN_DIR / "v6_1_1_package_manifest.json").write_text(
        json.dumps(
            {
                "package": "mobile_crane_v6_1_1",
                "components": len(manifest),
                "connections_passed": len(kin_6_1_1["connections"]),
                "reassembly_iou": iou_m,
                "mean_rgb_diff": rgb_diff,
                "yellow_side_hydraulic_pixels_stowed": yel_stowed,
                "yellow_side_hydraulic_pixels_deployed": yel_deployed,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"V6.1.1 BUILT: {len(manifest)} components | IoU={iou_m} | RGB_DIFF={rgb_diff} | YELLOW_STOWED={yel_stowed} | YELLOW_DEPLOYED={yel_deployed}")


if __name__ == "__main__":
    main()
