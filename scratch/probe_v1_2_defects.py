"""Probe exact pixel geometry for Phase 17.1.3 Defects A, B, and C from V1.1."""

import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_1_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_1"
OUT_DIR = ROOT / "scratch" / "phase17_1_3_probe"
OUT_DIR.mkdir(parents=True, exist_ok=True)

comp_manifest = json.loads((V1_1_ROOT / "metadata" / "cement_mixer_component_manifest.json").read_text(encoding="utf-8"))
entries = comp_manifest["components"]
by_id = {e["component_id"]: e for e in entries}
master = np.array(Image.open(V1_1_ROOT / "master" / "cement_mixer_truck_master.png").convert("RGBA"), dtype=np.uint8)


def load_comp(cid):
    e = by_id[cid]
    arr = np.array(Image.open(V1_1_ROOT / "components" / e["filename"]).convert("RGBA"), dtype=np.uint8)
    return arr, tuple(e["world_placement_xy"]), e


def checker(h, w, tile=8):
    yy, xx = np.indices((h, w))
    c = ((yy // tile) + (xx // tile)) % 2
    bg = np.empty((h, w, 3), dtype=np.uint8)
    bg[c == 0] = (210, 214, 220)
    bg[c == 1] = (160, 166, 175)
    return bg


def over_checker(rgba):
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    bg = checker(rgba.shape[0], rgba.shape[1]).astype(np.float32)
    return np.clip(a * rgba[:, :, :3].astype(np.float32) + (1.0 - a) * bg, 0, 255).astype(np.uint8)


# ---------------------------------------------------------
# Probe A: cmx_drum_rear_support
# ---------------------------------------------------------
rs_arr, (rs_wx, rs_wy), rs_e = load_comp("cmx_drum_rear_support")
print(f"Defect A: cmx_drum_rear_support size={rs_arr.shape[1]}x{rs_arr.shape[0]}, world_xy=({rs_wx},{rs_wy}), bbox=[{rs_wx}..{rs_wx+rs_arr.shape[1]}, {rs_wy}..{rs_wy+rs_arr.shape[0]}]")
m_crop_a = master[rs_wy - 20 : rs_wy + rs_arr.shape[0] + 20, rs_wx - 20 : rs_wx + rs_arr.shape[1] + 20]
rs_chk = over_checker(rs_arr)
m_chk = over_checker(m_crop_a)

# Highlight top-right region of rs_arr where grey fragment sits (local y < 140, x > 65)
scale_a = 3
vis_rs = Image.fromarray(rs_chk).resize((rs_chk.shape[1] * scale_a, rs_chk.shape[0] * scale_a), Image.Resampling.NEAREST)
d_a = ImageDraw.Draw(vis_rs)
for gx in range(0, rs_chk.shape[1], 20):
    d_a.line([(gx * scale_a, 0), (gx * scale_a, vis_rs.height)], fill=(0, 255, 255), width=1)
    d_a.text((gx * scale_a + 2, 2), f"{gx}/{rs_wx+gx}", fill=(255, 0, 0))
for gy in range(0, rs_chk.shape[0], 20):
    d_a.line([(0, gy * scale_a), (vis_rs.width, gy * scale_a)], fill=(0, 255, 255), width=1)
    d_a.text((2, gy * scale_a + 2), f"{gy}/{rs_wy+gy}", fill=(255, 0, 0))
vis_rs.save(str(OUT_DIR / "probe_A_rear_support_grid.png"))

vis_m_a = Image.fromarray(m_chk).resize((m_chk.shape[1] * scale_a, m_chk.shape[0] * scale_a), Image.Resampling.NEAREST)
vis_m_a.save(str(OUT_DIR / "probe_A_master_region.png"))

# Also find exact pixels of grey sliver in rs_arr
hsv_rs = cv2.cvtColor(rs_arr[:, :, :3], cv2.COLOR_RGB2HSV)
fg_rs = rs_arr[:, :, 3] > 5
top_right = fg_rs & (np.arange(rs_arr.shape[0])[:, None] < 130) & (np.arange(rs_arr.shape[1])[None, :] > 70)
low_sat = top_right & (hsv_rs[:, :, 1] < 85)
ys_g, xs_g = np.where(low_sat)
if len(xs_g):
    print(f"Defect A low-sat pixels in top-right (y<130, x>70): local x=[{xs_g.min()}..{xs_g.max()}], y=[{ys_g.min()}..{ys_g.max()}], count={len(xs_g)}")

# ---------------------------------------------------------
# Probe B: cmx_chute_hydraulic_piston
# ---------------------------------------------------------
pis_arr, (pis_wx, pis_wy), _ = load_comp("cmx_chute_hydraulic_piston")
bar_arr, (bar_wx, bar_wy), _ = load_comp("cmx_chute_hydraulic_barrel")
print(f"Defect B: cmx_chute_hydraulic_piston size={pis_arr.shape[1]}x{pis_arr.shape[0]}, world_xy=({pis_wx},{pis_wy})")
print(f"Defect B: cmx_chute_hydraulic_barrel size={bar_arr.shape[1]}x{bar_arr.shape[0]}, world_xy=({bar_wx},{bar_wy})")
scale_b = 12
pis_chk = over_checker(pis_arr)
vis_pis = Image.fromarray(pis_chk).resize((pis_chk.shape[1] * scale_b, pis_chk.shape[0] * scale_b), Image.Resampling.NEAREST)
d_b = ImageDraw.Draw(vis_pis)
for gx in range(0, pis_chk.shape[1], 5):
    d_b.line([(gx * scale_b, 0), (gx * scale_b, vis_pis.height)], fill=(0, 220, 220), width=1)
    d_b.text((gx * scale_b + 1, 1), f"{gx}", fill=(255, 0, 0))
for gy in range(0, pis_chk.shape[0], 5):
    d_b.line([(0, gy * scale_b), (vis_pis.width, gy * scale_b)], fill=(0, 220, 220), width=1)
    d_b.text((1, gy * scale_b + 1), f"{gy}", fill=(255, 0, 0))
vis_pis.save(str(OUT_DIR / "probe_B_piston_12x_grid.png"))

# ---------------------------------------------------------
# Probe C: cmx_discharge_chute_extension + 0/90/180 zoom
# ---------------------------------------------------------
ext_arr, (ext_wx, ext_wy), ext_e = load_comp("cmx_discharge_chute_extension")
main_arr, (main_wx, main_wy), main_e = load_comp("cmx_discharge_chute_main")
print(f"Defect C: cmx_discharge_chute_extension size={ext_arr.shape[1]}x{ext_arr.shape[0]}, world_xy=({ext_wx},{ext_wy}), pivot_local={ext_e['pivot_local_xy']}, att_world={ext_e['attachment_world_xy']}")
print(f"Defect C: cmx_discharge_chute_main size={main_arr.shape[1]}x{main_arr.shape[0]}, world_xy=({main_wx},{main_wy}), pivot_local={main_e['pivot_local_xy']}, att_world={main_e['attachment_world_xy']}")

scale_c = 5
ext_chk = over_checker(ext_arr)
vis_ext = Image.fromarray(ext_chk).resize((ext_chk.shape[1] * scale_c, ext_chk.shape[0] * scale_c), Image.Resampling.NEAREST)
d_c = ImageDraw.Draw(vis_ext)
for gx in range(0, ext_chk.shape[1], 15):
    d_c.line([(gx * scale_c, 0), (gx * scale_c, vis_ext.height)], fill=(0, 220, 220), width=1)
    d_c.text((gx * scale_c + 2, 2), f"{gx}/{ext_wx+gx}", fill=(255, 0, 0))
for gy in range(0, ext_chk.shape[0], 15):
    d_c.line([(0, gy * scale_c), (vis_ext.width, gy * scale_c)], fill=(0, 220, 220), width=1)
    d_c.text((2, gy * scale_c + 2), f"{gy}/{ext_wy+gy}", fill=(255, 0, 0))
# Mark hinge point
hx_l, hy_l = ext_e["pivot_local_xy"]
d_c.ellipse([hx_l * scale_c - 6, hy_l * scale_c - 6, hx_l * scale_c + 6, hy_l * scale_c + 6], outline=(0, 255, 0), width=3)
vis_ext.save(str(OUT_DIR / "probe_C_extension_5x_grid.png"))

# Also crop 6x junction of 06 (0 deg), 07b (90 deg), 07 (180 deg) from V1.1 previews around chute mouth!
p06 = np.array(Image.open(V1_1_ROOT / "previews" / "06_discharge_chute_retracted.png"))
p07b = np.array(Image.open(V1_1_ROOT / "previews" / "07b_discharge_chute_intermediate.png"))
p07 = np.array(Image.open(V1_1_ROOT / "previews" / "07_discharge_chute_extended.png"))
# Notice previews 06/07b/07 were cropped from [240:1080, 60:860]. World (254,807) -> crop (194, 567)
cx, cy = 194, 567
crops = []
for lbl, im_p in [("0 deg (06)", p06), ("90 deg (07b)", p07b), ("180 deg (07)", p07)]:
    sub = im_p[cy - 90 : cy + 90, cx - 120 : cx + 90]
    sub_z = Image.fromarray(sub).resize((sub.shape[1] * 4, sub.shape[0] * 4), Image.Resampling.NEAREST)
    dz = ImageDraw.Draw(sub_z)
    dz.text((10, 10), lbl, fill=(255, 220, 100))
    # Draw circle at hinge (120*4, 90*4)
    dz.ellipse([120*4 - 5, 90*4 - 5, 120*4 + 5, 90*4 + 5], outline=(0, 255, 100), width=2)
    crops.append(np.array(sub_z))
Image.fromarray(np.hstack(crops)).save(str(OUT_DIR / "probe_C_poses_4x_junction.png"))
print("Saved probes to", OUT_DIR)
