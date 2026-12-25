"""Exact numeric pixel audit of Defect A, B, and C regions."""

import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_1_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_1"
comp_manifest = json.loads((V1_1_ROOT / "metadata" / "cement_mixer_component_manifest.json").read_text(encoding="utf-8"))
by_id = {e["component_id"]: e for e in comp_manifest["components"]}


def load(cid):
    e = by_id[cid]
    return np.array(Image.open(V1_1_ROOT / "components" / e["filename"]).convert("RGBA"), dtype=np.uint8), e


# --- Defect A: check HSV / connected region of grey fragment on cmx_drum_rear_support ---
rs_sp, rs_e = load("cmx_drum_rear_support")
hsv_rs = cv2.cvtColor(rs_sp[:, :, :3], cv2.COLOR_RGB2HSV)
# Find bounding box of grey fragment at local y < 140, x > 70, low saturation
fg = rs_sp[:, :, 3] > 5
# Notice dark border pixels also have low saturation, so print columns x=75..140 across y=75..142
print("=== Defect A: cmx_drum_rear_support rows y=76..140, x=75..138 (S=sat, V=val, A=alpha) ===")
for y in range(76, 141, 2):
    row_str = f"y={y:3d}: "
    for x in range(76, 138, 2):
        r, g, b, a = rs_sp[y, x]
        s = hsv_rs[y, x, 1]
        v = hsv_rs[y, x, 2]
        if a <= 10:
            ch = "."
        elif v < 60:
            ch = "#"  # black outline
        elif s >= 90 and r > b + 20:
            ch = "Y"  # yellow/brown saddle
        else:
            ch = "G"  # grey steel!
        row_str += ch
    print(row_str)

# --- Defect B: check cmx_chute_hydraulic_piston top wisp ---
pis_sp, pis_e = load("cmx_chute_hydraulic_piston")
print("\n=== Defect B: cmx_chute_hydraulic_piston ASCII map (57x44) ===")
for y in range(pis_sp.shape[0]):
    row_str = f"y={y:2d}: "
    for x in range(pis_sp.shape[1]):
        r, g, b, a = pis_sp[y, x]
        if a <= 10:
            ch = "."
        elif max(r, g, b) < 70:
            ch = "#"  # dark ink/outline
        else:
            ch = "S"  # silver/grey interior
        row_str += ch
    if "#" in row_str or "S" in row_str:
        print(row_str)

# --- Defect C: check ext & main around hinge (254, 807) ---
ext_sp, ext_e = load("cmx_discharge_chute_extension")
main_sp, main_e = load("cmx_discharge_chute_main")
hx, hy = int(round(ext_e["attachment_world_xy"][0])), int(round(ext_e["attachment_world_xy"][1]))
m_wx, m_wy = main_e["world_placement_xy"]
e_wx, e_wy = ext_e["world_placement_xy"]
print(f"\n=== Defect C around world hinge ({hx},{hy}): dx in [-20..+18], dy in [-18..+12] ===")
for dy in range(-18, 12):
    wy = hy + dy
    r_main = ""
    r_ext = ""
    for dx in range(-20, 18):
        wx = hx + dx
        # main
        mx, my = wx - m_wx, wy - m_wy
        if 0 <= my < main_sp.shape[0] and 0 <= mx < main_sp.shape[1] and main_sp[my, mx, 3] > 20:
            r, g, b, _ = main_sp[my, mx]
            if max(r, g, b) < 65:
                r_main += "#"
            elif r > int(b) + 45:
                r_main += "Y"
            else:
                r_main += "G"
        else:
            r_main += "."
        # ext
        ex, ey = wx - e_wx, wy - e_wy
        if 0 <= ey < ext_sp.shape[0] and 0 <= ex < ext_sp.shape[1] and ext_sp[ey, ex, 3] > 20:
            r, g, b, _ = ext_sp[ey, ex]
            if max(r, g, b) < 65:
                r_ext += "#"
            elif r > int(b) + 45:
                r_ext += "Y"
            else:
                r_ext += "G"
        else:
            r_ext += "."
    mark = ">" if dy == 0 else " "
    print(f"{mark}dy={dy:3d} | MAIN: {r_main} | EXT: {r_ext}")
