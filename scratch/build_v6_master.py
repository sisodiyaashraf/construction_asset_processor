import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

REF_NEW = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane\full crane new.png")
V6_ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\mobile_crane_v6")
MASTER_DIR = V6_ROOT / "master"
PREV_DIR = V6_ROOT / "previews"
META_DIR = V6_ROOT / "metadata"
for d in (MASTER_DIR, PREV_DIR, META_DIR, V6_ROOT / "components", V6_ROOT / "manifests", V6_ROOT / "reports"):
    d.mkdir(parents=True, exist_ok=True)


def fit_to_bg(rgba: np.ndarray, bg_rgb) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg = rgba[:, :, :3].astype(np.float32)
    bg = np.full_like(fg, bg_rgb, dtype=np.float32)
    return np.clip(a * fg + (1.0 - a) * bg, 0, 255).astype(np.uint8)


def main():
    rgb = np.array(Image.open(REF_NEW).convert("RGB"), dtype=np.uint8)
    H, W = rgb.shape[:2]  # 1566, 2560

    # Background studio navy-charcoal measured: (19.5, 22.0, 27.0)
    bg_ref = np.array([19.5, 22.0, 27.0], dtype=np.float32)
    rgb_f = rgb.astype(np.float32)
    dist_bg = np.linalg.norm(rgb_f - bg_ref, axis=2)

    # Edge-connected flood-fill strictly across smooth dark studio background
    seed_bg = (dist_bg < 9.5).astype(np.uint8)
    seed_bg[:74, :] = 1
    seed_bg[1505:, :] = 1
    seed_bg[1375:1505, 2380:2530] = 1

    n, lbl, _, _ = cv2.connectedComponentsWithStats(seed_bg, connectivity=4)
    ext_lbl = int(lbl[200, 100])
    bg_mask = (lbl == ext_lbl).copy()

    # Add verified open-air enclosed studio cutouts (between hoist wires, under boom top/bot, cab step, ladder rungs, cab shoulder)
    open_air_seeds = [
        (880, 800),   # giant triangle between boom, luffing rod, cab roof & saddle (cc 768)
        (1092, 784),  # open gap under cab roof handrail left (cc 1104)
        (1150, 783),  # open gap under cab roof handrail right (cc 1096)
        (760, 640),   # left wire/boom gap
        (1460, 430),  # right wire/boom gap
        (2370, 500),  # between vertical twin hoist ropes
        (2168, 1334), # under front cab step frame
        (2080, 250),  # boom top collar guard opening
        (2165, 224),  # between inner tip collar & head bracket (cc 190)
        (1925, 300),  # upper wire gap before collar
        (2242, 207),  # top wire/head gap
        (2196, 218),  # between inner tip brackets
        (942, 868),   # small gap behind upper cab mirror
    ]
    for sx, sy in open_air_seeds:
        lid = int(lbl[sy, sx])
        if lid != 0 and lid != ext_lbl:
            bg_mask |= (lbl == lid)

    # Also force banner/footer/sparkle/border regions 100% background
    bg_mask[:74, :] = True
    bg_mask[1505:, :] = True
    bg_mask[1375:1505, 2380:2530] = True
    bg_mask[:, :80] = True
    bg_mask[:, 2480:] = True

    # Smooth 2px studio-matte boundary alpha transition & un-premultiply edge glow cleanly
    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[:, :, :3] = rgb
    rgba[:, :, 3] = np.where(bg_mask, 0, 255).astype(np.uint8)

    # Inspect 1-2px outer rim of foreground adjacent to bg_mask for soft antialiased edge matte
    bg_dil = cv2.dilate(bg_mask.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    rim = bg_dil & (~bg_mask)
    # Soft matte estimate where rim pixel is dark blend of crane outline and bg_ref
    rim_dist = dist_bg[rim]
    rim_alpha = np.clip((rim_dist - 2.5) / 14.0, 0.25, 1.0)
    # Recover clean foreground color by un-premultiplying bg_ref where rim_alpha < 0.99
    rim_rgb = (rgb_f[rim] - (1.0 - rim_alpha[:, None]) * bg_ref[None, :]) / rim_alpha[:, None]
    rgba[rim, :3] = np.clip(rim_rgb, 0, 255).astype(np.uint8)
    rgba[rim, 3] = np.clip(rim_alpha * 255.0, 0, 255).astype(np.uint8)

    # Keep interior ground shadow off tyres (strip tiny outer low-alpha fringe >1px beyond ground line y=1443)
    rgba[1444:, :, :] = 0

    # =========================================================================
    # STAGE 9 CLEANUP ON MASTER: Remove faint black/grey hydraulic ghost crossing upper cab window glass!
    # =========================================================================
    # Front glass quadrilateral in full crane new.png sits inside x in [1095..1238], y in [785..926]
    # Look at zoom_v6_hyd_cab.png:
    # - Window interior glass color (clean unobstructed glass left/bottom-right of ghost barrel): ~ [125, 145, 152] / [145, 165, 172]
    # - The faint diagonal cylinder shadow crosses inside x in [1095..1225], y in [805..915] above steering wheel [1155..1210, 865..915]!
    # Clean strictly translucent neutral/darker pixels matching diagonal ghost band while preserving:
    #   1) Black window borders & outer pillars (V < 75 or bright orange frame)
    #   2) Steering wheel & dash [x>=1140, y>=865] (we preserve dark steering rim & dash cleanly!)
    #   3) Clean light glass highlight pixels (keep diagonal glare highlight bright)
    sub_win = rgba[788:924, 1094:1232].copy()
    wy_g, wx_g = np.mgrid[788:924, 1094:1232]
    # Clean uniform cab window interior above armrest/steering wheel (y=796..870, x=1101..1202) and along diagonal reflection cleanly
    sub_hsv = cv2.cvtColor(sub_win[:, :, :3], cv2.COLOR_RGB2HSV)
    # Border rubber gasket is very dark (max RGB < 64), orange pillar has S>60, dash/wheel below y=860 has max RGB < 96
    is_pillar = np.max(sub_win[:, :, :3], axis=2) < 62
    is_orange = (sub_hsv[:, :, 0] >= 8) & (sub_hsv[:, :, 0] <= 28) & (sub_hsv[:, :, 1] > 55)
    is_dash_or_wheel = (wy_g >= 862) & (np.max(sub_win[:, :, :3], axis=2) < 98)
    # Any darkened glass pixel inside cylinder ghost corridor (`V < 142` inside x=1102..1202, y=795..875) OR right edge ghost (`x=1195..1212, y=795..845`)
    line_y = 798.0 + (878.0 - 798.0) * (1218.0 - wx_g) / (1218.0 - 1096.0)
    in_corridor = (np.abs(wy_g - line_y) <= 32.0) | ((wx_g >= 1150) & (wx_g <= 1206) & (wy_g >= 795) & (wy_g <= 838))
    darkened_glass = (sub_hsv[:, :, 2] < 144) & (sub_win[:, :, 2] >= sub_win[:, :, 0] - 4)
    frame_protect = cv2.dilate((is_pillar | is_orange | is_dash_or_wheel).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    ghost_repair = in_corridor & darkened_glass & (~frame_protect) & (wx_g >= 1102) & (wx_g <= 1212) & (wy_g >= 795) & (wy_g <= 892)
    win_clean_rgb = cv2.inpaint(sub_win[:, :, :3], ghost_repair.astype(np.uint8) * 255, 11, cv2.INPAINT_TELEA)
    # Blend subtly toward clean uniform glass tone [146, 169, 174] so no blotchy dark spot remains
    clean_glass_tone = np.array([144.0, 167.0, 172.0], dtype=np.float32)
    repaired_f = win_clean_rgb[ghost_repair].astype(np.float32)
    rgba[788:924, 1094:1232, :3][ghost_repair] = np.clip(0.55 * repaired_f + 0.45 * clean_glass_tone, 0, 255).astype(np.uint8)

    # Also clean left rear quarter window [1028..1085, 800..895] where cylinder corner barely touched at bottom-right!
    sub_rw = rgba[798:898, 1026:1090].copy()
    rwy, rwx = np.mgrid[798:898, 1026:1090]
    rline_y = 878.0 + (908.0 - 878.0) * (1096.0 - rwx) / 70.0
    rw_ghost = (np.abs(rwy - rline_y) <= 22.0) & (rwx >= 1062) & (rwx <= 1084) & (rwy >= 860) & (np.max(sub_rw[:, :, :3], axis=2) >= 70) & (np.max(sub_rw[:, :, :3], axis=2) < 125)
    rw_clean = cv2.inpaint(sub_rw[:, :, :3], rw_ghost.astype(np.uint8) * 255, 5, cv2.INPAINT_TELEA)
    rgba[798:898, 1026:1090, :3][rw_ghost] = rw_clean[rw_ghost]

    # Zero RGB strictly where alpha == 0
    rgba[rgba[:, :, 3] <= 3] = 0
    rgba[rgba[:, :, 3] == 0, :3] = 0

    # Keep ONLY the single main connected vehicle body (>= 10,000 px), removing any stray y=74 banner line
    n_fg, lbl_fg, st_fg, _ = cv2.connectedComponentsWithStats((rgba[:, :, 3] > 3).astype(np.uint8), connectivity=8)
    if n_fg > 1:
        main_id = 1 + int(np.argmax([st_fg[i, cv2.CC_STAT_AREA] for i in range(1, n_fg)]))
        dil_main = cv2.dilate((lbl_fg == main_id).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
        rgba[~dil_main] = 0

    master_path = MASTER_DIR / "mobile_crane_v6_master_vehicle.png"
    Image.fromarray(rgba, mode="RGBA").save(str(master_path))

    # Create comparison preview: v6_master_reference_comparison.png (Light & Dark & Reference side-by-side)
    pw, ph, pad = 1600, 978, 36
    ref_bgr = cv2.imread(str(REF_NEW))
    m_dark = cv2.cvtColor(fit_to_bg(rgba, (20, 23, 28)), cv2.COLOR_RGB2BGR)
    m_light = cv2.cvtColor(fit_to_bg(rgba, (242, 244, 248)), cv2.COLOR_RGB2BGR)

    c_img = np.full((60 + ph * 3 + pad * 3, pw, 3), (18, 20, 26), dtype=np.uint8)
    cv2.putText(c_img, "STAGE 2 MASTER COMPARISON: full crane new.png vs Clean Transparent V6 Master (Dark & Light)", (18, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (240, 245, 252), 2, cv2.LINE_AA)
    c_img[56 : 56 + ph] = cv2.resize(ref_bgr, (pw, ph), interpolation=cv2.INTER_AREA)
    cv2.putText(c_img, "1. Primary User Reference ('full crane new.png' - opaque bg + banner + BR sparkle)", (18, 56 + ph + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (170, 225, 255), 1, cv2.LINE_AA)
    c_img[56 + ph + pad : 56 + ph * 2 + pad] = cv2.resize(m_dark, (pw, ph), interpolation=cv2.INTER_AREA)
    cv2.putText(c_img, "2. V6 Clean RGBA Master on Dark Studio (Zero Banner, Zero Sparkle, Clean Cab Glass)", (18, 56 + ph * 2 + pad + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (140, 245, 175), 1, cv2.LINE_AA)
    c_img[56 + ph * 2 + pad * 2 : 56 + ph * 3 + pad * 2] = cv2.resize(m_light, (pw, ph), interpolation=cv2.INTER_AREA)
    cv2.putText(c_img, "3. V6 Clean RGBA Master on Light Studio (Zero Dark Matte Halo, Genuine Transparent Alpha)", (18, 56 + ph * 3 + pad * 2 + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (255, 225, 140), 1, cv2.LINE_AA)
    cv2.imwrite(str(PREV_DIR / "v6_master_reference_comparison.png"), c_img)

    # Also save 2x zoomed check of cleaned cab window
    win_chk = cv2.resize(cv2.cvtColor(fit_to_bg(rgba[750:960, 1000:1360], (24, 28, 34)), cv2.COLOR_RGB2BGR), (720, 420), interpolation=cv2.INTER_NEAREST)
    cv2.imwrite(r"scratch\v6_study\master_cab_glass_check.png", win_chk)

    al = rgba[:, :, 3]
    ys, xs = np.where(al > 0)
    print(f"V6 MASTER SAVED: {W}x{H} bbox={[int(xs.min()), int(ys.min()), int(xs.max())+1, int(ys.max())+1]} a0={round(100*float((al==0).mean()),2)}% a255={round(100*float((al==255).mean()),2)}%")


if __name__ == "__main__":
    main()
