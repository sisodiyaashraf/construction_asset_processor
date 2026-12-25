"""Exact geometric overlap check for Defect C across 0, 90, 180 deg around (254, 807)."""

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


ext_sp, ext_e = load("cmx_discharge_chute_extension")
main_sp, main_e = load("cmx_discharge_chute_main")
hx, hy = ext_e["attachment_world_xy"]  # 254.0, 807.0
e_wx, e_wy = ext_e["world_placement_xy"]  # 213, 707
m_wx, m_wy = main_e["world_placement_xy"]  # 223, 678

# Fit upper sleeve wall line of ext in local coords (excluding hinge bump around x=30..58, y=85..112):
# In 0 deg, the upper-left dark edge of grey sleeve runs near top-left; the LOWER-right dark edge
# (which becomes the UPPER sleeve lip when rotated 180 deg!) runs from (126, 36) down-left to (45, 90).
# Let's measure the bottom-right outer edge y(x) for x in [55..120]!
print("=== Ext bottom-right wall edge y_bottom(x) for x=55..120 ===")
pts_br = []
for ex in range(55, 121):
    ys = np.where(ext_sp[:, ex, 3] > 20)[0]
    if len(ys):
        pts_br.append((ex, int(ys.max())))
        if ex % 5 == 0:
            print(f"  local x={ex} (dx={ex - (hx - e_wx):+.0f}): y_bottom={int(ys.max())} (dy={int(ys.max()) - (hy - e_wy):+.0f})")

# Fit line y = a*x + b to bottom-right straight edge (x in 60..115)
xs_fit = np.array([p[0] for p in pts_br if 60 <= p[0] <= 115], dtype=np.float64)
ys_fit = np.array([p[1] for p in pts_br if 60 <= p[0] <= 115], dtype=np.float64)
slope, intercept = np.polyfit(xs_fit, ys_fit, 1)
print(f"Fitted bottom-right sleeve lip line (becomes UPPER sleeve lip at 180 deg): y = {slope:.4f}*x + {intercept:.2f}")
# Compute signed perpendicular distance BELOW this line for every pixel in hinge strap (local x=28..58, y=80..114)
# Since line normal pointing OUT (down-right) is ( -slope, +1 ) / norm:
norm = math.hypot(slope, 1.0)
print("Protrusion beyond fitted sleeve lip line (pixels down-right of line):")
for ey in range(86, 111):
    line_s = f"ey={ey:3d} (dy={ey-100:+3d}): "
    for ex in range(28, 57):
        if ext_sp[ey, ex, 3] > 20:
            dist = (ey - (slope * ex + intercept)) / norm
            # Also check if MAIN covers the 180-deg rotated position (-dx, -dy) -> world (hx - dx, hy - dy)
            dx = ex - 41
            dy = ey - 100
            mx180 = int(round((hx - dx) - m_wx))
            my180 = int(round((hy - dy) - m_wy))
            covered_180 = (0 <= my180 < main_sp.shape[0] and 0 <= mx180 < main_sp.shape[1] and main_sp[my180, mx180, 3] > 200)
            mx90 = int(round((hx + dy) - m_wx))
            my90 = int(round((hy - dx) - m_wy))
            covered_90 = (0 <= my90 < main_sp.shape[0] and 0 <= mx90 < main_sp.shape[1] and main_sp[my90, mx90, 3] > 200)
            if dist > 0.5 and (not covered_180 or not covered_90):
                line_s += "!"  # Protrudes outside sleeve line AND exposed in 90/180!
            elif dist > 0.5:
                line_s += "+"  # Protrudes outside sleeve line (covered by main)
            else:
                line_s += "."
        else:
            line_s += " "
    print(line_s)
