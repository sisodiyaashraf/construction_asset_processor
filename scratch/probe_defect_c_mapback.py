"""Map exposed yellow pixels in 90d & 180d directly back to source (ex, ey) in cmx_discharge_chute_extension.png."""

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

ext_e = by_id["cmx_discharge_chute_extension"]
main_e = by_id["cmx_discharge_chute_main"]
ext_sp = np.array(Image.open(V1_1_ROOT / "components" / ext_e["filename"]).convert("RGBA"), dtype=np.uint8)
main_sp = np.array(Image.open(V1_1_ROOT / "components" / main_e["filename"]).convert("RGBA"), dtype=np.uint8)

hx, hy = ext_e["attachment_world_xy"]  # 254.0, 807.0
e_wx, e_wy = ext_e["world_placement_xy"]  # 213, 707
m_wx, m_wy = main_e["world_placement_xy"]  # 223, 678

# Fit sleeve line y = -0.8348*x + 141.45
# Also check for EVERY pixel (ex, ey) of the yellow strap (x=30..58, y=85..112):
# 1) Needed at 0 deg? (i.e. NOT covered by opaque main_sp? wait at 0 deg ext is IN FRONT of main,
#    so any hole in main must be covered by ext; elsewhere main has yellow strap underneath!)
# 2) Exposed at 90 deg or 180 deg? (i.e. NOT covered by opaque main_sp at rotated pos)
hsv_ext = cv2.cvtColor(ext_sp[:, :, :3], cv2.COLOR_RGB2HSV)

print("Map of yellow strap (ex=32..56, ey=88..108):")
print("  'M' = needed at 0 deg (main is transparent/dark-edge beneath)")
print("  'X' = NOT needed at 0 deg AND exposed at 180 or 90 deg")
print("  'B' = needed at 0 deg AND exposed at 180 or 90 deg")
print("  '.' = covered by main at 0, 90, and 180 deg (or grey sleeve)")
for ey in range(88, 109):
    s = f"ey={ey:3d}: "
    for ex in range(32, 57):
        if ext_sp[ey, ex, 3] <= 20:
            s += " "
            continue
        is_yel_or_edge = (hsv_ext[ey, ex, 1] > 60) or (max(ext_sp[ey, ex, :3]) < 70)
        dx = ex - 41
        dy = ey - 100
        # Check 0 deg: is main transparent there?
        mx0 = int(round(hx + dx - m_wx))
        my0 = int(round(hy + dy - m_wy))
        main_ok_0 = (0 <= my0 < main_sp.shape[0] and 0 <= mx0 < main_sp.shape[1] and main_sp[my0, mx0, 3] > 200)
        # Check 90 deg CCW: (+dy, -dx)
        mx90 = int(round(hx + dy - m_wx))
        my90 = int(round(hy - dx - m_wy))
        main_ok_90 = (0 <= my90 < main_sp.shape[0] and 0 <= mx90 < main_sp.shape[1] and main_sp[my90, mx90, 3] > 200)
        # Check 180 deg: (-dx, -dy)
        mx180 = int(round(hx - dx - m_wx))
        my180 = int(round(hy - dy - m_wy))
        main_ok_180 = (0 <= my180 < main_sp.shape[0] and 0 <= mx180 < main_sp.shape[1] and main_sp[my180, mx180, 3] > 200)

        needed_0 = not main_ok_0
        exposed_90_180 = (not main_ok_90) or (not main_ok_180)
        if ey > -0.8348 * ex + 141.45 - 0.5:
            pass
        if not (hsv_ext[ey, ex, 1] > 60 or (ex >= 37 and ey >= 90)):
            s += "g"
        elif needed_0 and exposed_90_180:
            s += "B"
        elif exposed_90_180:
            s += "X"
        elif needed_0:
            s += "M"
        else:
            s += "."
    print(s)
