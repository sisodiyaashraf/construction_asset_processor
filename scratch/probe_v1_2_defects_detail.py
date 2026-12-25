"""Detailed pixel-level inspection of Defect C (0/90/180 poses separated) & Defect A/B exact boundaries."""

import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_1_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_1"
OUT_DIR = ROOT / "scratch" / "phase17_1_3_probe"

comp_manifest = json.loads((V1_1_ROOT / "metadata" / "cement_mixer_component_manifest.json").read_text(encoding="utf-8"))
by_id = {e["component_id"]: e for e in comp_manifest["components"]}


def load(cid):
    e = by_id[cid]
    return np.array(Image.open(V1_1_ROOT / "components" / e["filename"]).convert("RGBA"), dtype=np.uint8), e


def alpha_composite(canvas, sprite, x, y):
    ch, cw = canvas.shape[:2]
    sh, sw = sprite.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(cw, x + sw), min(ch, y + sh)
    if x1 <= x0 or y1 <= y0:
        return
    sx0, sy0 = x0 - x, y0 - y
    sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
    sub = sprite[sy0:sy1, sx0:sx1]
    dst = canvas[y0:y1, x0:x1]
    sa = sub[:, :, 3:4].astype(np.float32) / 255.0
    da = dst[:, :, 3:4].astype(np.float32) / 255.0
    out_a = sa + da * (1.0 - sa)
    out_rgb = (sub[:, :, :3].astype(np.float32) * sa + dst[:, :, :3].astype(np.float32) * da * (1.0 - sa)) / np.maximum(out_a, 1e-5)
    dst[:, :, :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    dst[:, :, 3] = np.clip(out_a[:, :, 0] * 255.0, 0, 255).astype(np.uint8)


def place_rotated(canvas, sprite, pivot_local, target_world, angle_ccw_deg):
    sh, sw = sprite.shape[:2]
    pad = int(math.hypot(sw, sh)) + 16
    tmp = np.zeros((pad * 2, pad * 2, 4), dtype=np.uint8)
    cx_t, cy_t = pad, pad
    ox = int(round(cx_t - pivot_local[0]))
    oy = int(round(cy_t - pivot_local[1]))
    alpha_composite(tmp, sprite, ox, oy)
    M = cv2.getRotationMatrix2D((cx_t, cy_t), angle_ccw_deg, 1.0)
    rot = cv2.warpAffine(tmp, M, (pad * 2, pad * 2), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    alpha_composite(canvas, rot, int(round(target_world[0] - cx_t)), int(round(target_world[1] - cy_t)))


def over_checker(rgba, tile=6):
    h, w = rgba.shape[:2]
    yy, xx = np.indices((h, w))
    c = ((yy // tile) + (xx // tile)) % 2
    bg = np.empty((h, w, 3), dtype=np.float32)
    bg[c == 0] = (210, 214, 220)
    bg[c == 1] = (160, 166, 175)
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    return np.clip(a * rgba[:, :, :3].astype(np.float32) + (1.0 - a) * bg, 0, 255).astype(np.uint8)


ext_sp, ext_e = load("cmx_discharge_chute_extension")
main_sp, main_e = load("cmx_discharge_chute_main")
hinge_w = tuple(ext_e["attachment_world_xy"])  # (254.0, 807.0)
hinge_l = tuple(ext_e["pivot_local_xy"])       # (41.0, 100.0)
m_wx, m_wy = main_e["world_placement_xy"]      # (223, 678)
e_wx, e_wy = ext_e["world_placement_xy"]       # (213, 707)

# Render on a local 320x320 crop centered around (254, 807) in world coords -> x=[94..414], y=[647..967]
OX, OY = 94, 647
W_c, H_c = 320, 320

rows = []
for pose_deg in (0.0, 90.0, 180.0):
    c_main = np.zeros((H_c, W_c, 4), dtype=np.uint8)
    alpha_composite(c_main, main_sp, m_wx - OX, m_wy - OY)

    c_ext = np.zeros((H_c, W_c, 4), dtype=np.uint8)
    place_rotated(c_ext, ext_sp, hinge_l, (hinge_w[0] - OX, hinge_w[1] - OY), pose_deg)

    # Highlight yellow pixels inside c_ext!
    c_comb = np.zeros((H_c, W_c, 4), dtype=np.uint8)
    if pose_deg == 0.0:
        alpha_composite(c_comb, c_main, 0, 0)
        alpha_composite(c_comb, c_ext, 0, 0)
    else:
        alpha_composite(c_comb, c_ext, 0, 0)
        alpha_composite(c_comb, c_main, 0, 0)

    # Crop tight around hinge (254-OX=160, 807-OY=160) +- 65 px -> [95..225, 95..225]
    sub_m = over_checker(c_main[95:225, 95:225])
    sub_e = over_checker(c_ext[95:225, 95:225])
    sub_c = over_checker(c_comb[95:225, 95:225])

    # Also highlight where c_ext is NOT covered by c_main (alpha_ext > 20 & alpha_main < 200) AND yellow
    ext_exposed = (c_ext[95:225, 95:225, 3] > 20) & (c_main[95:225, 95:225, 3] < 200)
    hsv_e = cv2.cvtColor(c_ext[95:225, 95:225, :3], cv2.COLOR_RGB2HSV)
    ext_yel = ext_exposed & (hsv_e[:, :, 1] > 70)
    vis_mask = sub_c.copy()
    vis_mask[ext_yel] = (255, 0, 255)  # Magenta = exposed yellow strap pixels from cmx_discharge_chute_extension!

    panels = []
    for title, arr in [
        (f"{int(pose_deg)}d main only", sub_m),
        (f"{int(pose_deg)}d ext only", sub_e),
        (f"{int(pose_deg)}d combined", sub_c),
        (f"{int(pose_deg)}d exposed ext_yel (N={int(ext_yel.sum())})", vis_mask),
    ]:
        z = Image.fromarray(arr).resize((arr.shape[1] * 3, arr.shape[0] * 3), Image.Resampling.NEAREST)
        dz = ImageDraw.Draw(z)
        dz.text((4, 4), title, fill=(220, 0, 0))
        # hinge center at (160-95=65)*3 = 195
        dz.ellipse([195 - 4, 195 - 4, 195 + 4, 195 + 4], outline=(0, 255, 0), width=2)
        panels.append(np.array(z))
    rows.append(np.hstack(panels))

Image.fromarray(np.vstack(rows)).save(str(OUT_DIR / "probe_C_layer_breakdown.png"))
print("Saved breakdown to", OUT_DIR / "probe_C_layer_breakdown.png")
