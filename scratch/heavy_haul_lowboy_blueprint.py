"""
Single-source-of-truth orthographic 2D side-elevation Heavy Haul Tractor + Lowboy Trailer
SVG illustration & kinematic geometry definitions (Phase 15.1.1 Correction).

Coordinate System:
  Master Canvas: 2800 x 1250 px (landscape, ground line at Y = 1090 px).
  Vehicle combination faces RIGHT (+X). Camera is 100% perpendicular 2D orthographic elevation.
  1:1 scale locked directly to circular wheels:
    - Tractor Rear Tandem Wheels (cutout_01): 378x377, R = 180.5 px
    - Tractor Front / Trailer Bogie Wheels (cutout_08): 285x285, R = 134.5 px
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
LOWBOY_DIR = ROOT / "output" / "prepared_sprites" / "heavy_haul_lowboy"

# Reused approved wheel source files from project
REAR_WHEEL_SRC = ROOT / "output" / "prepared_sprites" / "backhoe_loader" / "wheels" / "backhoe_loader_backhoe_loader_wheel_tyre_and_driving_animation_system_cutout_01.png"
FRONT_WHEEL_SRC = ROOT / "output" / "prepared_sprites" / "backhoe_loader" / "wheels" / "backhoe_loader_backhoe_loader_wheel_tyre_and_driving_animation_system_cutout_08.png"

MASTER_W = 2800
MASTER_H = 1250
Y_GROUND = 1090.0

# Exact wheel centers placing circular tyres tangentially on Y_GROUND = 1090.0
REAR_R = 180.5
FRONT_R = 134.5

# Tractor Axle Centers
TRACTOR_FRONT_AXLE = (2220.0, Y_GROUND - FRONT_R) # (2220.0, 955.5)
TRACTOR_REAR_AXLE_1 = (1560.0, Y_GROUND - REAR_R)  # (1560.0, 909.5)
TRACTOR_REAR_AXLE_2 = (1380.0, Y_GROUND - REAR_R)  # (1380.0, 909.5)

# Trailer Axle Bogie Centers (Tri-Axle Bogie)
TRAILER_AXLE_1 = (720.0, Y_GROUND - FRONT_R)      # (720.0, 955.5)
TRAILER_AXLE_2 = (540.0, Y_GROUND - FRONT_R)      # (540.0, 955.5)
TRAILER_AXLE_3 = (360.0, Y_GROUND - FRONT_R)      # (360.0, 955.5)

# Authoritative Kinematic Pins in Master Space (2800 x 1250)
PINS: Dict[str, Any] = {
    "ground_y": Y_GROUND,
    "tractor_front_axle": list(TRACTOR_FRONT_AXLE),
    "tractor_rear_axle_1": list(TRACTOR_REAR_AXLE_1),
    "tractor_rear_axle_2": list(TRACTOR_REAR_AXLE_2),
    "fifth_wheel_hitch": [1470.0, 840.0],

    "trailer_gooseneck_kingpin": [1470.0, 840.0],
    "trailer_axle_1": list(TRAILER_AXLE_1),
    "trailer_axle_2": list(TRAILER_AXLE_2),
    "trailer_axle_3": list(TRAILER_AXLE_3),

    # Lowboy Deck Attachment & Ramp Hinge
    "lowboy_deck_front": [1220.0, 960.0],
    "lowboy_deck_rear": [780.0, 960.0],
    "cargo_deck_anchor": [1000.0, 960.0],
    "trailer_ramp_hinge": [260.0, 980.0],

    # Ramp Hydraulics
    "trailer_ramp_cyl_base": [310.0, 930.0],
    "trailer_ramp_cyl_head": [210.0, 1020.0],
    "trailer_landing_leg_mount": [1210.0, 950.0],

    # Fixed Tractor Mounts
    "tractor_cabin_mount": [1880.0, 740.0],
    "tractor_counterweight_mount": [1270.0, 840.0],
    "tractor_fuel_tank_mount": [1780.0, 880.0],
    "tractor_exhaust_mount": [2060.0, 640.0],
    "tractor_headlights_mount": [2390.0, 770.0],
    "tractor_rear_lights_mount": [1290.0, 830.0],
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
    <linearGradient id="deckMetal" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#565E68"/>
      <stop offset="50%" stop-color="#3D434B"/>
      <stop offset="100%" stop-color="#272B31"/>
    </linearGradient>
    <linearGradient id="glassBlue" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#BEE6F8" stop-opacity="0.65"/>
      <stop offset="55%" stop-color="#8BC7E4" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#62A5C8" stop-opacity="0.65"/>
    </linearGradient>
    <linearGradient id="amberGlow" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFE066"/>
      <stop offset="45%" stop-color="#F59E0B"/>
      <stop offset="100%" stop-color="#B45309"/>
    </linearGradient>
  </defs>
"""


def svg_pin(cx: float, cy: float, r_outer: float = 11.0, r_inner: float = 5.5) -> str:
    return (
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_outer:.1f}" fill="#4A535E" stroke="#181C22" stroke-width="2.6"/>'
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_inner:.1f}" fill="#9AA4B2" stroke="#181C22" stroke-width="1.8"/>'
    )


# -----------------------------------------------------------------------------
# INDIVIDUAL TRACTOR COMPONENT SVG FUNCTIONS
# -----------------------------------------------------------------------------

def svg_heavy_haul_chassis() -> str:
    return """
    <g id="heavy_haul_tractor_chassis">
      <path d="M 1250,840 L 2360,840 L 2410,870 L 2410,940 L 1250,940 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>
      <rect x="1270" y="852" width="1080" height="34" rx="5" fill="#2A3038" stroke="#181C22" stroke-width="2.6"/>
      <path d="M 1980,640 L 2080,640 L 2370,690 L 2410,730 L 2410,836 L 1980,836 Z"
            fill="url(#yel)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>
      <path d="M 2060,670 L 2340,705 L 2350,780 L 2060,780 Z"
            fill="#282D35" stroke="#181C22" stroke-width="2.6" stroke-linejoin="round"/>
      <line x1="2080" y1="690" x2="2330" y2="720" stroke="#5E6774" stroke-width="4" stroke-linecap="round"/>
      <line x1="2080" y1="710" x2="2330" y2="740" stroke="#5E6774" stroke-width="4" stroke-linecap="round"/>
      <line x1="2080" y1="730" x2="2330" y2="760" stroke="#5E6774" stroke-width="4" stroke-linecap="round"/>
      <circle cx="2220" cy="955.5" r="34" fill="#232830" stroke="#181C22" stroke-width="3"/>
      <circle cx="1560" cy="909.5" r="42" fill="#232830" stroke="#181C22" stroke-width="3"/>
      <circle cx="1380" cy="909.5" r="42" fill="#232830" stroke="#181C22" stroke-width="3"/>
    </g>
    """


def svg_heavy_haul_cabin() -> str:
    return """
    <g id="heavy_haul_driver_cabin">
      <rect x="1780" y="520" width="40" height="160" rx="6" fill="#2F3640" stroke="#181C22" stroke-width="2"/>
      <line x1="1980" y1="680" x2="1940" y2="560" stroke="#252A32" stroke-width="9" stroke-linecap="round"/>
      <circle cx="1930" cy="560" r="14" fill="#1C2026"/>
      <path d="M 1660,410 L 1820,410 L 1815,670 L 1660,670 Z" fill="url(#glassBlue)"/>
      <path d="M 1840,410 L 1970,410 L 2020,630 L 2010,670 L 1840,670 Z" fill="url(#glassBlue)"/>
      <polygon points="1685,416 1735,416 1680,660 1665,660" fill="#FFFFFF" fill-opacity="0.28"/>
      <polygon points="1860,416 1915,416 1865,665 1848,665" fill="#FFFFFF" fill-opacity="0.28"/>
      <path d="M 1600,380 L 2000,380 C 2015,380 2025,390 2020,406 L 2000,414 L 1610,414 C 1598,414 1590,396 1600,380 Z"
            fill="url(#yel)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>
      <path d="M 1610,675 L 2025,675 L 2035,745 L 1610,745 Z"
            fill="url(#yelWarm)" stroke="#181C22" stroke-width="3.6" stroke-linejoin="round"/>
      <path d="M 1630,410 L 1660,410 L 1655,675 L 1620,675 Z" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3"/>
      <rect x="1820" y="410" width="24" height="265" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3"/>
      <path d="M 1970,410 L 1995,410 L 2030,675 L 2000,675 Z" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3"/>
      <rect x="1850" y="635" width="36" height="15" rx="4" fill="#232830" stroke="#181C22" stroke-width="2.2"/>
    </g>
    """


def svg_heavy_haul_counterweight() -> str:
    return """
    <g id="heavy_haul_counterweight">
      <rect x="1255" y="820" width="60" height="50" rx="6" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3"/>
      <rect x="1265" y="830" width="40" height="30" rx="4" fill="#E5A93C" stroke="#181C22" stroke-width="2"/>
    </g>
    """


def svg_heavy_haul_front_mudguard() -> str:
    return """
    <g id="heavy_haul_front_mudguard">
      <path d="M 2060,920 A 160,160 0 0 1 2380,900 L 2350,902 A 140,140 0 0 0 2085,920 Z"
            fill="url(#yel)" stroke="#181C22" stroke-width="3"/>
    </g>
    """


def svg_heavy_haul_rear_mudguard() -> str:
    return """
    <g id="heavy_haul_rear_mudguard">
      <path d="M 1240,880 A 240,240 0 0 1 1700,870 L 1670,870 A 210,210 0 0 0 1265,880 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.2"/>
    </g>
    """


def svg_heavy_haul_fuel_tank() -> str:
    return """
    <g id="heavy_haul_fuel_tank">
      <rect x="1680" y="855" width="180" height="60" rx="10" fill="#353C46" stroke="#181C22" stroke-width="3"/>
      <rect x="1700" y="865" width="140" height="40" rx="6" fill="#4B5360" stroke="#181C22" stroke-width="2"/>
    </g>
    """


def svg_heavy_haul_exhaust_stack() -> str:
    return """
    <g id="heavy_haul_exhaust_stack">
      <rect x="2050" y="440" width="18" height="240" rx="4" fill="url(#chromeRod)" stroke="#181C22" stroke-width="2.8"/>
      <path d="M 2050,440 L 2075,410 L 2085,415 L 2068,440 Z" fill="url(#chromeRod)" stroke="#181C22" stroke-width="2"/>
    </g>
    """


def svg_heavy_haul_headlights() -> str:
    return """
    <g id="heavy_haul_headlights">
      <rect x="2380" y="750" width="40" height="30" rx="4" fill="url(#darkSteel)" stroke="#181C22" stroke-width="2.6"/>
      <rect x="2395" y="755" width="20" height="20" rx="3" fill="#F2F6FC" stroke="#181C22" stroke-width="2"/>
    </g>
    """


def svg_heavy_haul_rear_lights() -> str:
    return """
    <g id="heavy_haul_rear_lights">
      <rect x="1275" y="810" width="15" height="45" rx="3" fill="#232830" stroke="#181C22" stroke-width="2"/>
      <rect x="1278" y="814" width="9" height="16" rx="2" fill="#EF4444" stroke="#181C22" stroke-width="1.4"/>
      <rect x="1278" y="834" width="9" height="16" rx="2" fill="#F59E0B" stroke="#181C22" stroke-width="1.4"/>
    </g>
    """


def svg_heavy_haul_side_mirror() -> str:
    return """
    <g id="heavy_haul_side_mirror">
      <path d="M 2010,450 L 2030,450 L 2045,560 L 2025,560" fill="none" stroke="#181C22" stroke-width="6" stroke-linecap="round"/>
      <rect x="2010" y="435" width="32" height="54" rx="6" fill="#2B313A" stroke="#181C22" stroke-width="2.6"/>
      <rect x="2014" y="440" width="8" height="44" rx="3" fill="#DDE4EE"/>
    </g>
    """


def svg_fifth_wheel() -> str:
    return """
    <g id="heavy_haul_fifth_wheel">
      <path d="M 1410,830 L 1530,830 L 1545,850 L 1395,850 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.4" stroke-linejoin="round"/>
      <ellipse cx="1470" cy="830" rx="36" ry="8" fill="#1C2026" stroke="#181C22" stroke-width="2"/>
      """ + svg_pin(1470, 840, 11, 5.5) + """
    </g>
    """


def svg_heavy_haul_air_tanks() -> str:
    return """
    <g id="heavy_haul_air_tanks">
      <rect x="1540" y="855" width="110" height="34" rx="10" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.6"/>
    </g>
    """


# -----------------------------------------------------------------------------
# INDIVIDUAL LOWBOY TRAILER COMPONENT SVG FUNCTIONS
# -----------------------------------------------------------------------------

def svg_lowboy_main_frame() -> str:
    return """
    <g id="lowboy_trailer_main_frame">
      <path d="M 260,930 L 1220,930 L 1220,990 L 260,990 Z"
            fill="url(#deckMetal)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>
    </g>
    """


def svg_lowboy_gooseneck() -> str:
    return """
    <g id="lowboy_trailer_gooseneck">
      <path d="M 1470,840 C 1470,780 1380,750 1300,810 L 1220,960 L 1260,960 L 1330,830 C 1390,785 1450,810 1470,840 Z"
            fill="url(#yelWarm)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>
      <path d="M 1315,820 L 1370,800 L 1430,830 Z" fill="url(#darkSteel)" stroke="#181C22" stroke-width="2.6"/>
      """ + svg_pin(1470, 840, 12, 6) + """
    </g>
    """


def svg_lowboy_deck() -> str:
    return """
    <g id="lowboy_trailer_deck">
      <path d="M 780,960 L 1220,960 L 1220,990 L 780,990 Z"
            fill="url(#deckMetal)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>
      <line x1="800" y1="965" x2="1200" y2="965" stroke="#687280" stroke-width="2.2" stroke-dasharray="8,6"/>
      <line x1="800" y1="975" x2="1200" y2="975" stroke="#687280" stroke-width="2.2" stroke-dasharray="8,6"/>
      <rect x="830" y="964" width="16" height="22" rx="3" fill="url(#darkSteel)" stroke="#181C22" stroke-width="1.8"/>
      <rect x="930" y="964" width="16" height="22" rx="3" fill="url(#darkSteel)" stroke="#181C22" stroke-width="1.8"/>
      <rect x="1030" y="964" width="16" height="22" rx="3" fill="url(#darkSteel)" stroke="#181C22" stroke-width="1.8"/>
      <rect x="1130" y="964" width="16" height="22" rx="3" fill="url(#darkSteel)" stroke="#181C22" stroke-width="1.8"/>
    </g>
    """


def svg_lowboy_landing_leg() -> str:
    return """
    <g id="lowboy_trailer_landing_leg">
      <rect x="1195" y="960" width="30" height="110" rx="4" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3"/>
      <rect x="1185" y="1060" width="50" height="16" rx="3" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.6"/>
    </g>
    """


def svg_lowboy_axle_bogie() -> str:
    return """
    <g id="lowboy_trailer_axle_bogie">
      <path d="M 260,930 L 780,930 L 780,970 L 260,970 Z"
            fill="url(#yelWarm)" stroke="#181C22" stroke-width="3.6" stroke-linejoin="round"/>
      <circle cx="720" cy="955.5" r="32" fill="#232830" stroke="#181C22" stroke-width="3"/>
      <circle cx="540" cy="955.5" r="32" fill="#232830" stroke="#181C22" stroke-width="3"/>
      <circle cx="360" cy="955.5" r="32" fill="#232830" stroke="#181C22" stroke-width="3"/>
    </g>
    """


def svg_lowboy_mudguard() -> str:
    return """
    <g id="lowboy_trailer_mudguard">
      <path d="M 240,920 A 280,280 0 0 1 800,920 L 770,920 A 250,250 0 0 0 270,920 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.2"/>
    </g>
    """


# INDEPENDENT SEPARATED RAMPS & HYDRAULICS
def svg_lowboy_ramp_left() -> str:
    # Outer Left Rear Ramp (Stowed Upright 90 deg)
    return """
    <g id="lowboy_trailer_ramp_left">
      <path d="M 245,760 L 265,760 L 265,980 L 245,980 Z"
            fill="url(#deckMetal)" stroke="#181C22" stroke-width="3.4" stroke-linejoin="round"/>
      <line x1="255" y1="780" x2="255" y2="960" stroke="#FFBC38" stroke-width="3" stroke-dasharray="10,8"/>
      <rect x="235" y="750" width="40" height="14" rx="3" fill="url(#darkSteel)" stroke="#181C22" stroke-width="2"/>
      """ + svg_pin(260, 980, 11, 5.5) + """
    </g>
    """


def svg_lowboy_ramp_right() -> str:
    # Inner Right Rear Ramp (Stowed Upright 90 deg)
    return """
    <g id="lowboy_trailer_ramp_right">
      <path d="M 255,760 L 275,760 L 275,980 L 255,980 Z"
            fill="url(#deckMetal)" stroke="#181C22" stroke-width="3.4" stroke-linejoin="round"/>
      <line x1="265" y1="780" x2="265" y2="960" stroke="#FFBC38" stroke-width="3" stroke-dasharray="10,8"/>
      <rect x="245" y="750" width="40" height="14" rx="3" fill="url(#darkSteel)" stroke="#181C22" stroke-width="2"/>
      """ + svg_pin(260, 980, 11, 5.5) + """
    </g>
    """


def svg_lowboy_ramp_cylinder() -> str:
    # Ramp Hydraulic Actuator Cylinder Barrel
    return """
    <g id="lowboy_trailer_ramp_cylinder">
      <rect x="270" y="915" width="70" height="24" rx="6" fill="url(#darkSteel)" stroke="#181C22" stroke-width="2.6"/>
      """ + svg_pin(310, 930, 9, 4.5) + """
    </g>
    """


def svg_lowboy_ramp_piston() -> str:
    # Ramp Hydraulic Piston Rod
    return """
    <g id="lowboy_trailer_ramp_piston">
      <rect x="200" y="1010" width="60" height="14" rx="4" fill="url(#chromeRod)" stroke="#181C22" stroke-width="2.2"/>
      """ + svg_pin(210, 1020, 8, 4) + """
    </g>
    """


def svg_lowboy_tail_lights() -> str:
    return """
    <g id="lowboy_trailer_tail_lights">
      <rect x="245" y="940" width="16" height="38" rx="4" fill="#232830" stroke="#181C22" stroke-width="2"/>
      <rect x="248" y="944" width="10" height="14" rx="2" fill="#EF4444" stroke="#181C22" stroke-width="1.4"/>
      <rect x="248" y="960" width="10" height="14" rx="2" fill="#F59E0B" stroke="#181C22" stroke-width="1.4"/>
    </g>
    """


# -----------------------------------------------------------------------------
# CARGO SVG FUNCTIONS
# -----------------------------------------------------------------------------

def svg_cargo_steel_beams() -> str:
    return """
    <g id="cargo_steel_beams">
      <rect x="820" y="850" width="360" height="34" rx="4" fill="#3B424C" stroke="#181C22" stroke-width="3"/>
      <rect x="820" y="886" width="360" height="34" rx="4" fill="#4B5360" stroke="#181C22" stroke-width="3"/>
      <rect x="820" y="922" width="360" height="34" rx="4" fill="#3B424C" stroke="#181C22" stroke-width="3"/>
      <line x1="880" y1="846" x2="880" y2="960" stroke="#F59E0B" stroke-width="5"/>
      <line x1="1120" y1="846" x2="1120" y2="960" stroke="#F59E0B" stroke-width="5"/>
    </g>
    """


def svg_cargo_concrete_pipe() -> str:
    return """
    <g id="cargo_concrete_pipe">
      <ellipse cx="1000" cy="870" rx="140" ry="85" fill="#8892A0" stroke="#181C22" stroke-width="4"/>
      <ellipse cx="1000" cy="870" rx="105" ry="62" fill="#586270" stroke="#181C22" stroke-width="3"/>
      <ellipse cx="1000" cy="870" rx="90" ry="52" fill="#28303C" stroke="#181C22" stroke-width="2"/>
      <path d="M 880,950 L 910,960 L 870,960 Z" fill="#D97706" stroke="#181C22" stroke-width="2"/>
      <path d="M 1120,950 L 1130,960 L 1090,960 Z" fill="#D97706" stroke="#181C22" stroke-width="2"/>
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
    rgba = np.dstack([r, g, b, a])
    return rgba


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
