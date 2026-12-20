"""
Single-source-of-truth orthographic 2D side-elevation Mobile Crane V2
SVG illustration & kinematic geometry definitions (Phase 16.3).

Coordinate System:
  Master Canvas: 2800 x 1250 px (landscape, ground line at Y = 1090 px).
  Vehicle faces RIGHT (+X). Camera is 100% perpendicular 2D orthographic elevation.
  1:1 scale locked directly to circular wheels:
    - Rear Drive Wheels (cutout_01): 378x377, R = 180.5 px
    - Front Steering Wheels (cutout_08): 285x285, R = 134.5 px
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
CRANE_V2_DIR = ROOT / "output" / "prepared_sprites" / "mobile_crane_v2"

# Reused approved wheel source files from project
REAR_WHEEL_SRC = ROOT / "output" / "prepared_sprites" / "backhoe_loader" / "wheels" / "backhoe_loader_backhoe_loader_wheel_tyre_and_driving_animation_system_cutout_01.png"
FRONT_WHEEL_SRC = ROOT / "output" / "prepared_sprites" / "backhoe_loader" / "wheels" / "backhoe_loader_backhoe_loader_wheel_tyre_and_driving_animation_system_cutout_08.png"

MASTER_W = 2800
MASTER_H = 1250
Y_GROUND = 1090.0

REAR_R = 180.5
FRONT_R = 134.5

# 4-Axle Heavy Mobile Crane Carrier Axle Centers
CARRIER_AXLE_1 = (2160.0, Y_GROUND - FRONT_R) # (2160.0, 955.5)
CARRIER_AXLE_2 = (1860.0, Y_GROUND - FRONT_R) # (1860.0, 955.5)
CARRIER_AXLE_3 = (1260.0, Y_GROUND - REAR_R)  # (1260.0, 909.5)
CARRIER_AXLE_4 = (960.0, Y_GROUND - REAR_R)   # (960.0, 909.5)

# Authoritative Kinematic Pins in Master Space (2800 x 1250)
PINS: Dict[str, Any] = {
    "ground_y": Y_GROUND,
    "carrier_axle_1": list(CARRIER_AXLE_1),
    "carrier_axle_2": list(CARRIER_AXLE_2),
    "carrier_axle_3": list(CARRIER_AXLE_3),
    "carrier_axle_4": list(CARRIER_AXLE_4),

    # Slewing Ring & Superstructure
    "slew_ring_center": [1180.0, 780.0],
    "superstructure_deck_mount": [1180.0, 780.0],
    "superstructure_cab_mount": [1320.0, 720.0],
    "winch_drum_mount": [1050.0, 720.0],

    # Boom & Luffing Hydraulics
    "boom_pivot": [1120.0, 680.0],
    "luffing_cyl_base": [1240.0, 750.0],
    "luffing_cyl_head": [1520.0, 580.0],
    "boom_tip_pulley": [2150.0, 240.0],
    "fly_jib_mount": [2150.0, 240.0],
    "hook_block_sheave": [2150.0, 520.0],

    # Outrigger Stabilization System (Front & Rear Outriggers)
    "outrigger_front_beam": [1780.0, 880.0],
    "outrigger_front_leg": [1780.0, 930.0],
    "outrigger_front_foot": [1780.0, 1090.0],

    "outrigger_rear_beam": [860.0, 880.0],
    "outrigger_rear_leg": [860.0, 930.0],
    "outrigger_rear_foot": [860.0, 1090.0],

    # Fixed Carrier Cab Mount
    "carrier_cab_mount": [2240.0, 780.0],
}


SVG_DEFS = """
  <defs>
    <linearGradient id="yel" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFBC38"/>
      <stop offset="35%" stop-color="#F2A01B"/>
      <stop offset="100%" stop-color="#C87B0E"/>
    </linearGradient>
    <linearGradient id="yelWarm" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#FFC246"/>
      <stop offset="55%" stop-color="#EB9A19"/>
      <stop offset="100%" stop-color="#BA6F09"/>
    </linearGradient>
    <linearGradient id="darkSteel" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#4A535E"/>
      <stop offset="45%" stop-color="#323841"/>
      <stop offset="100%" stop-color="#22272E"/>
    </linearGradient>
    <linearGradient id="midSteel" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#707A87"/>
      <stop offset="50%" stop-color="#4F5762"/>
      <stop offset="100%" stop-color="#343A43"/>
    </linearGradient>
    <linearGradient id="chromeRod" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#B6C0CC"/>
      <stop offset="32%" stop-color="#F5F8FC"/>
      <stop offset="68%" stop-color="#B8C2CE"/>
      <stop offset="100%" stop-color="#7F8A97"/>
    </linearGradient>
    <linearGradient id="glassBlue" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#BEE6F8" stop-opacity="0.65"/>
      <stop offset="55%" stop-color="#8BC7E4" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#62A5C8" stop-opacity="0.65"/>
    </linearGradient>
  </defs>
"""


def svg_pin(cx: float, cy: float, r_outer: float = 11.0, r_inner: float = 5.5) -> str:
    return (
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_outer:.1f}" fill="#4A535E" stroke="#181C22" stroke-width="2.6"/>'
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_inner:.1f}" fill="#9AA4B2" stroke="#181C22" stroke-width="1.8"/>'
    )


# -----------------------------------------------------------------------------
# INDIVIDUAL TARGETED COMPONENT SVG FUNCTIONS
# -----------------------------------------------------------------------------

def svg_crane_superstructure_v2() -> str:
    # Stage 1: Clean, complete orthographic side-view superstructure & slewing ring deck
    return """
    <g id="crane_superstructure_v2">
      <!-- Slewing Ring Turntable Bearing Plate -->
      <path d="M 1060,776 L 1300,776 L 1320,796 L 1040,796 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.4" stroke-linejoin="round"/>
      <rect x="1080" y="784" width="200" height="12" rx="3" fill="#252A32" stroke="#181C22" stroke-width="1.8"/>

      <!-- Revolving Upper Carriage Deck & Rear Ballast Mount -->
      <path d="M 980,670 L 1110,670 L 1340,710 L 1340,776 L 980,776 Z"
            fill="url(#yelWarm)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>

      <!-- Rear Counterweight Blocks Stacked on Superstructure Rear Deck -->
      <rect x="990" y="680" width="110" height="86" rx="6" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3"/>
      <rect x="1000" y="690" width="90" height="24" rx="3" fill="url(#yel)" stroke="#181C22" stroke-width="2"/>
      <rect x="1000" y="722" width="90" height="34" rx="3" fill="#363C46" stroke="#181C22" stroke-width="2"/>

      <!-- Main Boom Foot Pivot Clevis Ear & Luffing Cylinder Lower Mount Lug -->
      <circle cx="1120" cy="680" r="22" fill="url(#midSteel)" stroke="#181C22" stroke-width="3.2"/>
      <path d="M 1220,735 L 1260,735 L 1250,765 L 1210,765 Z" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.6"/>

      """ + svg_pin(1180, 780, 12, 6) + svg_pin(1120, 680, 13, 6.5) + svg_pin(1240, 750, 10, 5) + """
    </g>
    """


def svg_crane_luffing_cylinder() -> str:
    # Stage 2A: Main Luffing Hydraulic Cylinder Barrel Body
    return """
    <g id="crane_luffing_cylinder">
      <path d="M 1230,735 L 1420,642 L 1432,668 L 1242,761 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.4" stroke-linejoin="round"/>
      <rect x="1225" y="735" width="28" height="28" rx="6" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.2"/>
      """ + svg_pin(1240, 750, 10, 5) + """
    </g>
    """


def svg_crane_luffing_piston_rod() -> str:
    # Stage 2B: Extending Chrome Luffing Piston Rod
    return """
    <g id="crane_luffing_piston_rod">
      <path d="M 1410,646 L 1515,595 L 1525,615 L 1420,666 Z"
            fill="url(#chromeRod)" stroke="#181C22" stroke-width="2.6" stroke-linejoin="round"/>
      <circle cx="1520" cy="580" r="10" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.2"/>
      """ + svg_pin(1520, 580, 9, 4.5) + """
    </g>
    """


def svg_crane_winch_drum() -> str:
    # Stage 3: Main Hoist Winch Drum with Central Axle & Winding Surface
    return """
    <g id="crane_winch_drum">
      <rect x="1030" y="690" width="46" height="52" rx="8" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.2"/>
      <line x1="1040" y1="698" x2="1040" y2="734" stroke="#D97706" stroke-width="4"/>
      <line x1="1048" y1="698" x2="1048" y2="734" stroke="#D97706" stroke-width="4"/>
      <line x1="1056" y1="698" x2="1056" y2="734" stroke="#D97706" stroke-width="4"/>
      <line x1="1064" y1="698" x2="1064" y2="734" stroke="#D97706" stroke-width="4"/>
      <circle cx="1053" cy="716" r="8" fill="url(#midSteel)" stroke="#181C22" stroke-width="2"/>
    </g>
    """


def svg_crane_outrigger_beam() -> str:
    # Stage 4A: Horizontal Telescopic Extender Beam
    return """
    <g id="crane_outrigger_beam">
      <rect x="1740" y="865" width="120" height="30" rx="5" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.2"/>
      <rect x="1750" y="872" width="100" height="16" rx="3" fill="url(#midSteel)" stroke="#181C22" stroke-width="2"/>
      """ + svg_pin(1780, 880, 9, 4.5) + """
    </g>
    """


def svg_crane_outrigger_leg() -> str:
    # Stage 4B: Vertical Stabilizer Support Leg
    return """
    <g id="crane_outrigger_leg">
      <rect x="1766" y="890" width="28" height="170" rx="4" fill="url(#yelWarm)" stroke="#181C22" stroke-width="3.4"/>
      <rect x="1772" y="900" width="16" height="150" rx="2" fill="url(#chromeRod)" stroke="#181C22" stroke-width="1.8"/>
      """ + svg_pin(1780, 930, 9, 4.5) + """
    </g>
    """


def svg_crane_outrigger_foot() -> str:
    # Stage 4C: Separate Ground Footpad Component resting flat on Y_GROUND = 1090.0
    return """
    <g id="crane_outrigger_foot">
      <path d="M 1735,1065 L 1825,1065 L 1835,1090 L 1725,1090 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.4" stroke-linejoin="round"/>
      <rect x="1730" y="1086" width="100" height="8" rx="2" fill="#1C2026" stroke="#181C22" stroke-width="1.8"/>
      """ + svg_pin(1780, 1070, 8, 4) + """
    </g>
    """


def svg_crane_carrier_chassis() -> str:
    # Heavy Mobile Crane 4-Axle Carrier Chassis Frame
    return """
    <g id="crane_carrier_chassis">
      <path d="M 820,840 L 2410,840 L 2450,870 L 2450,940 L 820,940 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>
      <rect x="840" y="852" width="1580" height="34" rx="5" fill="#2A3038" stroke="#181C22" stroke-width="2.6"/>

      <!-- Front Driver Cab & Grille Nose -->
      <path d="M 2210,720 L 2350,720 L 2450,770 L 2450,936 L 2210,936 Z"
            fill="url(#yel)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>
      <path d="M 2260,735 L 2430,775 L 2435,840 L 2260,840 Z" fill="url(#glassBlue)" stroke="#181C22" stroke-width="2.6"/>

      <!-- Carrier Axle Backing Plates -->
      <circle cx="2160" cy="955.5" r="34" fill="#232830" stroke="#181C22" stroke-width="3"/>
      <circle cx="1860" cy="955.5" r="34" fill="#232830" stroke="#181C22" stroke-width="3"/>
      <circle cx="1260" cy="909.5" r="42" fill="#232830" stroke="#181C22" stroke-width="3"/>
      <circle cx="960" cy="909.5" r="42" fill="#232830" stroke="#181C22" stroke-width="3"/>
    </g>
    """


def svg_crane_telescopic_boom() -> str:
    # 4-Section Telescopic Main Boom
    return """
    <g id="crane_telescopic_boom">
      <path d="M 1110,660 L 2140,210 L 2170,240 L 1140,700 Z"
            fill="url(#yelWarm)" stroke="#181C22" stroke-width="4.0" stroke-linejoin="round"/>
      <path d="M 1360,550 L 2155,218 L 2165,232 L 1370,570 Z" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.4"/>
      <circle cx="2150" cy="240" r="16" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.8"/>
      """ + svg_pin(1120, 680, 13, 6.5) + svg_pin(2150, 240, 11, 5.5) + """
    </g>
    """


def svg_crane_hook_block() -> str:
    # Multi-sheave heavy lifting hook block suspended on hoist cable
    return """
    <g id="crane_hook_block">
      <!-- Suspended Cable Line -->
      <line x1="2150" y1="240" x2="2150" y2="480" stroke="#D97706" stroke-width="3.2" stroke-dasharray="6,4"/>

      <!-- Sheave Block Frame -->
      <rect x="2126" y="480" width="48" height="58" rx="8" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.2"/>
      <circle cx="2150" cy="500" r="12" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.2"/>

      <!-- Heavy Forged Lifting Hook -->
      <path d="M 2150,538 C 2130,550 2120,575 2135,595 C 2150,610 2180,600 2175,580 L 2155,580 C 2155,590 2142,592 2140,584 C 2138,576 2145,562 2150,550 Z"
            fill="url(#midSteel)" stroke="#181C22" stroke-width="3.0" stroke-linejoin="round"/>
    </g>
    """


def wrap_master_svg_group(inner_xml: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg width="{MASTER_W}" height="{MASTER_H}" viewBox="0 0 {MASTER_W} {MASTER_H}" xmlns="http://www.w3.org/2000/svg">
{SVG_DEFS}
{inner_xml}
</svg>"""


def render_svg_to_rgba(svg_text: str, width: int, height: int) -> np.ndarray:
    app = QGuiApplication.instance() or QGuiApplication([])
    renderer = QSvgRenderer(QByteArray(svg_text.encode("utf-8")))
    img = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    renderer.render(painter, QRectF(0, 0, width, height))
    painter.end()

    ptr = img.bits()
    if hasattr(ptr, "setsize"):
        ptr.setsize(img.sizeInBytes())
    arr = np.frombuffer(ptr, dtype=np.uint8).reshape((height, width, 4)).copy()
    b, g, r, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
    mask = a > 0
    b[mask] = np.clip((b[mask].astype(np.uint16) * 255) // a[mask], 0, 255).astype(np.uint8)
    g[mask] = np.clip((g[mask].astype(np.uint16) * 255) // a[mask], 0, 255).astype(np.uint8)
    r[mask] = np.clip((r[mask].astype(np.uint16) * 255) // a[mask], 0, 255).astype(np.uint8)
    return np.dstack([r, g, b, a])


def alpha_composite(bottom_rgba: np.ndarray, top_rgba: np.ndarray) -> np.ndarray:
    out = bottom_rgba.copy()
    a_top = top_rgba[:, :, 3:4].astype(np.float32) / 255.0
    a_bot = out[:, :, 3:4].astype(np.float32) / 255.0
    a_out = a_top + a_bot * (1.0 - a_top)
    mask = a_out[:, :, 0] > 0
    for c in range(3):
        c_top = top_rgba[:, :, c:c+1].astype(np.float32)
        c_bot = out[:, :, c:c+1].astype(np.float32)
        out[:, :, c:c+1][mask] = np.clip(
            (a_top * c_top + a_bot * c_bot * (1.0 - a_top))[mask] / a_out[mask], 0, 255
        )
    out[:, :, 3:4] = np.clip(a_out * 255.0, 0, 255).astype(np.uint8)
    return out
