"""Single-source-of-truth orthographic 2D side-elevation Backhoe Loader
SVG illustration & kinematic geometry definitions (Phase 14.1).

Coordinate System:
  Master Canvas: 2400 x 1250 px (landscape, ground line at Y = 1090 px).
  Vehicle faces RIGHT (+X). Camera is 100% perpendicular 2D orthographic elevation.
  1:1 scale locked directly to the two approved circular wheels:
    - Rear wheel (cutout_01): 378x377, visible diameter 361 px (R = 180.5 px)
    - Front wheel (cutout_08): 285x285, visible diameter 269 px (R = 134.5 px)
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
BACKHOE_DIR = ROOT / "output" / "prepared_sprites" / "backhoe_loader"

REAR_WHEEL_SRC = BACKHOE_DIR / "game_ready" / "backhoe_loader_backhoe_loader_wheel_tyre_and_driving_animation_system_cutout_01.png"
FRONT_WHEEL_SRC = BACKHOE_DIR / "game_ready" / "backhoe_loader_backhoe_loader_wheel_tyre_and_driving_animation_system_cutout_08.png"

MASTER_W = 2400
MASTER_H = 1250
Y_GROUND = 1090.0

# Exact wheel centers placing both circular tyres tangentially on Y_GROUND = 1090.0
REAR_R = 180.5
FRONT_R = 134.5
REAR_AXLE = (980.0, Y_GROUND - REAR_R)    # (980.0, 909.5)
FRONT_AXLE = (1640.0, Y_GROUND - FRONT_R) # (1640.0, 955.5)

# Authoritative Kinematic Pins in Master Space (2400 x 1250)
PINS: Dict[str, Any] = {
    "ground_y": Y_GROUND,
    "rear_axle": list(REAR_AXLE),
    "front_axle": list(FRONT_AXLE),

    # Front Loader Linkage (smoothly aligned on right side of tractor hood)
    "front_arm_pivot": [1412.0, 682.0],        # Loader tower shoulder on chassis
    "front_bucket_pivot": [1968.0, 982.0],     # Nose pin at front arm tip (rest lip >= 48px clear of Y_GROUND)
    "front_lift_cyl_base": [1436.0, 886.0],    # Lower chassis loader bracket
    "front_lift_cyl_head": [1732.0, 810.0],    # Underside mid-arm clevis (moves with front_arm)
    "front_bucket_cyl_base": [1588.0, 712.0],  # Upper loader arm bracket (moves with front_arm)
    "front_bucket_cyl_head": [1952.0, 872.0],  # Upper bucket horn (moves with front_bucket)

    # Rear Excavator Linkage (stowed cleanly above Y_GROUND >= 145px on aft kingpost)
    "rear_boom_pivot": [654.0, 878.0],         # Swing post pivot clearly aft of counterweight & stabilizer
    "rear_dipper_pivot": [448.0, 434.0],       # Outer gooseneck tip of boom
    "rear_bucket_pivot": [314.0, 784.0],       # Bottom stick pin (dipper tip; bucket well clear >= 150px)
    "rear_boom_cyl_base": [696.0, 766.0],      # Upper kingpost clevis
    "rear_boom_cyl_head": [520.0, 588.0],      # Boom lower spine clevis
    "rear_dipper_cyl_base": [572.0, 588.0],    # Upper boom spine bracket
    "rear_dipper_cyl_head": [464.0, 348.0],    # Dipper top horn above rear_dipper_pivot
    "rear_bucket_cyl_base": [384.0, 488.0],    # Front face of upper dipper stick
    "rear_bucket_cyl_head": [362.0, 720.0],    # Bucket linkage horn above rear_bucket_pivot

    # Stabilizer Vertical Outrigger Assembly (stowed cleanly vertical behind rear mudflap; deploys linearly downward to Y_GROUND)
    "stabilizer_mount": [752.0, 770.0],        # Rear outrigger housing top mount on chassis kingpost
    "stabilizer_cyl_base": [752.0, 778.0],     # Top clevis of vertical stabilizer jack cylinder
    "stabilizer_cyl_head": [752.0, 996.0],     # Lower footpad yoke clevis at stowed height (pad bottom at 1030, +60px deploy stroke -> 1090)
    "stabilizer_stowed_y_offset": 0.0,
    "stabilizer_deploy_stroke_px": 60.0,

    # Fixed Exterior Mounts (master pixels)
    "counterweight_mount": [712.0, 840.0],
    "cabin_mount": [1108.0, 756.0],
    "front_mudguard_mount": [1640.0, 955.5],
    "rear_mudguard_mount": [980.0, 909.5],
    "headlights_mount": [1828.0, 742.0],
    "rear_lights_mount": [888.0, 718.0],
    "roof_beacon_mount": [1268.0, 362.0],
    "exhaust_pipe_mount": [1515.0, 678.0],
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
    <linearGradient id="bucketMetal" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#6B737E"/>
      <stop offset="50%" stop-color="#4B525B"/>
      <stop offset="100%" stop-color="#31363E"/>
    </linearGradient>
    <linearGradient id="glassBlue" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#BEE6F8" stop-opacity="0.60"/>
      <stop offset="55%" stop-color="#8BC7E4" stop-opacity="0.52"/>
      <stop offset="100%" stop-color="#62A5C8" stop-opacity="0.62"/>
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


def svg_main_chassis() -> str:
    # Continuous dark steel lower tractor chassis + steps + side fuel tank + rear kingpost frame + yellow-orange sloped front hood
    return """
    <g id="main_chassis">
      <!-- Rear Kingpost Turret & Outrigger Bracket Box (extends cleanly aft to hold boom swing ears at x=654) -->
      <path d="M 634,838 L 694,748 L 792,748 L 832,824 L 832,938 L 634,938 L 616,896 L 616,856 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.6" stroke-linejoin="round"/>
      <!-- Vertical Outrigger Channel Sleeve & Guide Rail at x=730..774 -->
      <rect x="726" y="758" width="52" height="196" rx="6" fill="#282E36" stroke="#181C22" stroke-width="3"/>
      <rect x="734" y="768" width="36" height="24" rx="4" fill="url(#midSteel)" stroke="#181C22" stroke-width="2"/>
      <!-- Kingpost Upper Boom Cylinder Bracket & Lower Swing Boss -->
      <rect x="668" y="742" width="56" height="46" rx="8" fill="url(#midSteel)" stroke="#181C22" stroke-width="3"/>
      <circle cx="654" cy="878" r="24" fill="url(#midSteel)" stroke="#181C22" stroke-width="3.2"/>

      <!-- Main Tractor Chassis Bridge (Rear Kingpost -> Mid Deck -> Front Bumper) -->
      <path d="M 768,842 L 1322,842 L 1340,774 L 1720,788 L 1790,828 L 1805,942 L 1545,942 L 1532,968 L 1368,968 L 1340,940 L 1110,940 L 1090,964 L 870,964 L 826,938 L 768,938 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>
      <!-- Structural Side Rail & Bolts -->
      <rect x="815" y="838" width="940" height="34" rx="5" fill="#2A3038" stroke="#181C22" stroke-width="2.6"/>
      <circle cx="885" cy="855" r="3.5" fill="#7D8794"/>
      <circle cx="1145" cy="855" r="3.5" fill="#7D8794"/>
      <circle cx="1370" cy="855" r="3.5" fill="#7D8794"/>
      <circle cx="1510" cy="855" r="3.5" fill="#7D8794"/>
      <circle cx="1715" cy="855" r="3.5" fill="#7D8794"/>

      <!-- Mid-Frame Battery/Fuel Tank & Cab Entry Steps (between Rear & Front Tyres) -->
      <rect x="1192" y="846" width="218" height="122" rx="10" fill="#2D333C" stroke="#181C22" stroke-width="3.4"/>
      <rect x="1206" y="862" width="112" height="16" rx="4" fill="#5D6673" stroke="#181C22" stroke-width="2.2"/>
      <rect x="1206" y="914" width="112" height="18" rx="4" fill="#5D6673" stroke="#181C22" stroke-width="2.2"/>
      <rect x="1206" y="950" width="112" height="14" rx="3" fill="#464E59" stroke="#181C22" stroke-width="2"/>
      <rect x="1328" y="862" width="72" height="94" rx="8" fill="#3A414C" stroke="#181C22" stroke-width="2.4"/>
      <rect x="1348" y="852" width="22" height="12" rx="3" fill="#747E8C" stroke="#181C22" stroke-width="2"/>

      <!-- Front Loader Tower Upright Bracket -->
      <path d="M 1358,844 L 1384,650 L 1448,650 L 1480,790 L 1480,844 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.4" stroke-linejoin="round"/>
      <path d="M 1396,672 L 1438,672 L 1456,775 L 1384,775 Z" fill="#232830" stroke="#181C22" stroke-width="2"/>
      <!-- Lower Lift Cylinder Lug Boss on Chassis -->
      <path d="M 1408,864 L 1460,868 L 1456,906 L 1408,900 Z" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.8" stroke-linejoin="round"/>

      <!-- Sloped Yellow-Orange Front Engine Hood / Cowling -->
      <path d="M 1388,656 L 1448,656 L 1796,708 L 1828,744 L 1828,832 L 1468,832 L 1434,768 Z"
            fill="url(#yel)" stroke="#181C22" stroke-width="3.6" stroke-linejoin="round"/>
      <!-- Hood Side Louver Vent Panel -->
      <path d="M 1492,692 L 1738,722 L 1748,794 L 1484,794 Z"
            fill="#282D35" stroke="#181C22" stroke-width="2.6" stroke-linejoin="round"/>
      <line x1="1508" y1="712" x2="1720" y2="736" stroke="#5E6774" stroke-width="4" stroke-linecap="round"/>
      <line x1="1506" y1="732" x2="1722" y2="754" stroke="#5E6774" stroke-width="4" stroke-linecap="round"/>
      <line x1="1504" y1="752" x2="1724" y2="770" stroke="#5E6774" stroke-width="4" stroke-linecap="round"/>
      <line x1="1502" y1="772" x2="1726" y2="784" stroke="#5E6774" stroke-width="4" stroke-linecap="round"/>

      <!-- Black Front Grille Nose Cap & Heavy Bumper Bar -->
      <path d="M 1784,710 L 1828,742 L 1834,856 L 1776,856 L 1776,724 Z"
            fill="#262B33" stroke="#181C22" stroke-width="3.2" stroke-linejoin="round"/>
      <path d="M 1768,856 L 1848,856 L 1848,930 L 1756,930 L 1756,872 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.4" stroke-linejoin="round"/>
      <rect x="1844" y="886" width="18" height="22" rx="5" fill="#4E5663" stroke="#181C22" stroke-width="2.4"/>

      <!-- Axle Hub Backing Plates -->
      <circle cx="980" cy="909.5" r="42" fill="#232830" stroke="#181C22" stroke-width="3"/>
      <circle cx="1640" cy="955.5" r="34" fill="#232830" stroke="#181C22" stroke-width="3"/>
      """ + svg_pin(654, 878, 13, 6.5) + svg_pin(696, 766, 11, 5.5) + svg_pin(752, 778, 10, 5) + svg_pin(1412, 682, 13, 6.5) + svg_pin(1436, 886, 11, 5.5) + """
    </g>
    """


def svg_counterweight() -> str:
    # Separate cast-iron / yellow rear ballast block bolted cleanly to rear frame shoulder (clear of boom pivot x=654 and stabilizer x=752)
    return """
    <g id="counterweight">
      <path d="M 670,836 L 732,836 L 732,934 L 672,934 L 656,906 L 656,860 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.2" stroke-linejoin="round"/>
      <rect x="676" y="848" width="46" height="44" rx="5" fill="url(#yelWarm)" stroke="#181C22" stroke-width="2.4"/>
      <rect x="676" y="900" width="46" height="24" rx="4" fill="#242931" stroke="#181C22" stroke-width="2"/>
      <circle cx="686" cy="860" r="3.8" fill="#181C22"/>
      <circle cx="712" cy="860" r="3.8" fill="#181C22"/>
    </g>
    """


def svg_driver_cabin() -> str:
    # Modern enclosed backhoe loader operator cabin matching reference styling:
    # Refined rounded roof profile, angled front windshield & rear quarter glass, pale-blue tinted glazing,
    # dark structural pillars (A, B, C pillars), door handle, side mirror, lower yellow skirt over rear mudguard.
    return """
    <g id="driver_cabin">
      <!-- Operator Seat & Steering Console Silhouette Inside Cab -->
      <path d="M 1038,530 L 1068,530 L 1078,684 L 1120,684 L 1122,735 L 1028,735 Z" fill="#2D333C" stroke="#181C22" stroke-width="2.2"/>
      <line x1="1282" y1="696" x2="1244" y2="574" stroke="#252A32" stroke-width="9" stroke-linecap="round"/>
      <circle cx="1232" cy="574" r="14" fill="#1C2026"/>
      <circle cx="974" cy="616" r="7" fill="#181C22"/>

      <!-- Large Pale-Blue Tinted Glazing (Front Windshield, Door Windows, Rear Quarter Glass) -->
      <path d="M 944,420 L 1122,420 L 1118,682 L 944,682 Z" fill="url(#glassBlue)"/>
      <path d="M 1144,420 L 1282,420 L 1332,646 L 1324,692 L 1144,692 Z" fill="url(#glassBlue)"/>

      <!-- Glass Specular Glare Highlights -->
      <polygon points="972,426 1024,426 966,672 952,672" fill="#FFFFFF" fill-opacity="0.28"/>
      <polygon points="1164,426 1224,426 1172,680 1152,680" fill="#FFFFFF" fill-opacity="0.28"/>

      <!-- Modern Refined Rounded Roof Canopy (yellow-orange) -->
      <path d="M 890,388 L 1314,388 C 1328,388 1338,398 1332,416 L 1312,424 L 908,424 C 894,424 884,406 890,388 Z"
            fill="url(#yel)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>
      <path d="M 912,420 L 1310,420 L 1322,426 L 900,426 Z" fill="#F5BA4E"/>

      <!-- Lower Yellow Cab Body Skirt contoured over rear mudguard -->
      <path d="M 902,690 L 1338,690 L 1356,772 L 1206,772 L 1188,750 C 1118,694 992,694 902,732 Z"
            fill="url(#yelWarm)" stroke="#181C22" stroke-width="3.6" stroke-linejoin="round"/>
      <path d="M 1172,698 L 1310,698 L 1306,746 L 1192,746 Z" fill="url(#glassBlue)" stroke="#181C22" stroke-width="2.4"/>

      <!-- Dark Structural A, B, and C Pillars and Window Frames -->
      <path d="M 920,420 L 948,420 L 944,692 L 906,692 Z" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3"/>
      <rect x="1120" y="420" width="26" height="272" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3"/>
      <path d="M 1278,420 L 1304,420 L 1350,692 L 1318,692 Z" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3"/>

      <!-- Outer Frame & Door Seam Lines -->
      <rect x="944" y="420" width="176" height="262" fill="none" stroke="#181C22" stroke-width="2.8"/>
      <polygon points="1146,420 1280,420 1324,690 1146,690" fill="none" stroke="#181C22" stroke-width="2.8"/>

      <!-- Door Handle -->
      <rect x="1152" y="646" width="38" height="16" rx="5" fill="#232830" stroke="#181C22" stroke-width="2.4"/>
      <line x1="1160" y1="654" x2="1182" y2="654" stroke="#7D8794" stroke-width="2.4"/>

      <!-- Side Rearview Mirror Mounted on A-Pillar -->
      <path d="M 1316,464 L 1338,464 L 1354,580 L 1332,580" fill="none" stroke="#181C22" stroke-width="6" stroke-linecap="round"/>
      <rect x="1316" y="446" width="34" height="58" rx="6" fill="#2B313A" stroke="#181C22" stroke-width="2.6"/>
      <rect x="1320" y="450" width="8" height="50" rx="3" fill="#DDE4EE"/>
      <line x1="1294" y1="440" x2="1332" y2="440" stroke="#181C22" stroke-width="5" stroke-linecap="round"/>
    </g>
    """


def svg_rear_mudguard() -> str:
    return """
    <g id="rear_mudguard">
      <path d="M 758,892 A 224,224 0 0 1 1198,872 L 1168,872 A 196,196 0 0 0 788,892 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.2" stroke-linejoin="round"/>
      <path d="M 758,864 A 232,232 0 0 1 1192,840 L 1198,872 A 224,224 0 0 0 758,892 Z"
            fill="url(#yel)" stroke="#181C22" stroke-width="3.2" stroke-linejoin="round"/>
      <path d="M 758,892 L 786,892 L 782,952 L 750,952 Z"
            fill="#22272E" stroke="#181C22" stroke-width="2.6" stroke-linejoin="round"/>
    </g>
    """


def svg_front_mudguard() -> str:
    return """
    <g id="front_mudguard">
      <path d="M 1476,928 A 164,164 0 0 1 1788,904 L 1762,906 A 146,146 0 0 0 1502,928 Z"
            fill="#282E36" stroke="#181C22" stroke-width="3.2" stroke-linejoin="round"/>
      <path d="M 1472,914 A 174,174 0 0 1 1794,890 L 1788,906 A 164,164 0 0 0 1476,928 Z"
            fill="url(#yel)" stroke="#181C22" stroke-width="2.8" stroke-linejoin="round"/>
      <rect x="1752" y="886" width="18" height="10" rx="2" fill="#F59E0B" stroke="#181C22" stroke-width="1.6"/>
      <path d="M 1476,928 L 1500,928 L 1496,978 L 1472,978 Z"
            fill="#20242B" stroke="#181C22" stroke-width="2.4" stroke-linejoin="round"/>
    </g>
    """


def svg_front_loader_arm() -> str:
    return """
    <g id="front_loader_arm">
      <path d="M 1392,664 C 1414,648 1448,656 1494,672 L 1712,732 C 1746,742 1776,766 1806,798 L 1988,966 C 1998,982 1988,1004 1966,1004 L 1938,1000 L 1732,824 C 1712,806 1682,792 1648,782 L 1418,710 C 1394,702 1386,682 1392,664 Z"
            fill="url(#yelWarm)" stroke="#181C22" stroke-width="3.6" stroke-linejoin="round"/>
      <path d="M 1448,682 L 1692,750 L 1768,808 L 1932,962 L 1906,962 L 1748,814 L 1680,762 L 1444,694 Z"
            fill="#DC8C12" stroke="#181C22" stroke-width="1.8"/>
      <path d="M 1554,704 L 1612,684 L 1624,724 L 1574,734 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="2.8" stroke-linejoin="round"/>
      <path d="M 1708,786 L 1756,808 L 1738,834 L 1694,806 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="2.8" stroke-linejoin="round"/>
      """ + svg_pin(1412, 682, 13, 6.5) + svg_pin(1588, 712, 10, 5) + svg_pin(1732, 810, 10, 5) + svg_pin(1968, 982, 12, 6) + """
    </g>
    """


def svg_front_loader_bucket() -> str:
    # Deep, substantial front loader scoop matching heavy-duty construction loader proportions.
    # Curved rear wall & bottom shell, raised side plates, reinforced top torque box, dark steel wear lip & cutting teeth.
    return """
    <g id="front_loader_bucket">
      <!-- Upper Cylinder & Pivot Mounting Clevis Horns (dark steel) -->
      <path d="M 1932,848 L 1980,844 L 1996,926 L 1948,942 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.2" stroke-linejoin="round"/>
      <circle cx="1952" cy="872" r="5" fill="#7D8794"/>

      <!-- Deep Curved Main Loader Bucket Shell (yellow-orange) -->
      <path d="M 1954,884 L 2024,884 C 2056,884 2078,898 2110,936 L 2228,1008 C 2244,1018 2248,1044 2232,1046 L 1968,1046 C 1938,1046 1930,1020 1938,988 L 1954,884 Z"
            fill="url(#yel)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>

      <!-- Heavy Reinforced Top Spill Guard / Torque Tube (dark steel) -->
      <path d="M 1946,876 L 2030,876 L 2026,904 L 1944,904 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.0" stroke-linejoin="round"/>

      <!-- Side Plate Gusset & Inner Bucket Shadow -->
      <path d="M 1970,916 L 2020,914 L 2118,1016 L 2068,1016 Z"
            fill="#C97B0E" stroke="#181C22" stroke-width="2.2" stroke-linejoin="round"/>
      <path d="M 1964,930 C 1980,950 2000,980 2030,1014 L 1968,1014 Z"
            fill="#282E35" fill-opacity="0.35"/>

      <!-- Heavy Steel Cutting Lip & Bottom Wear Plate -->
      <path d="M 1962,1024 L 2234,1024 L 2280,1044 L 2236,1050 L 1958,1050 Z"
            fill="url(#bucketMetal)" stroke="#181C22" stroke-width="3.2" stroke-linejoin="round"/>

      <!-- 4 Heavy Dark Steel Cutting Teeth along front lip -->
      <polygon points="2230,1020 2296,1042 2234,1048" fill="#464E59" stroke="#181C22" stroke-width="2.6" stroke-linejoin="round"/>
      <polygon points="2214,1020 2280,1042 2218,1048" fill="#464E59" stroke="#181C22" stroke-width="2.6" stroke-linejoin="round"/>
      <polygon points="2198,1020 2264,1042 2202,1048" fill="#464E59" stroke="#181C22" stroke-width="2.6" stroke-linejoin="round"/>
      <polygon points="2182,1020 2248,1042 2186,1048" fill="#464E59" stroke="#181C22" stroke-width="2.6" stroke-linejoin="round"/>

      """ + svg_pin(1952, 872, 11, 5.5) + svg_pin(1968, 982, 13, 6.5) + """
    </g>
    """


def svg_rear_boom() -> str:
    return """
    <g id="rear_boom">
      <path d="M 632,894 C 622,812 606,718 552,604 C 514,522 466,466 432,448 C 422,426 442,408 466,416 C 522,444 584,516 626,612 C 668,704 680,804 680,888 C 674,908 642,910 632,894 Z"
            fill="url(#yelWarm)" stroke="#181C22" stroke-width="3.6" stroke-linejoin="round"/>
      <path d="M 644,862 C 636,786 620,704 574,606 C 538,534 494,480 462,456 L 480,442 C 518,470 562,526 596,600 C 640,698 656,782 664,862 Z"
            fill="#C97B0E" stroke="#181C22" stroke-width="2"/>
      <path d="M 538,566 L 586,564 L 592,608 L 548,608 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="2.8" stroke-linejoin="round"/>
      <path d="M 504,578 L 540,562 L 546,608 L 508,608 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="2.8" stroke-linejoin="round"/>
      """ + svg_pin(654, 878, 13, 6.5) + svg_pin(520, 588, 10, 5) + svg_pin(572, 588, 10, 5) + svg_pin(448, 434, 12, 6) + """
    </g>
    """


def svg_rear_dipper() -> str:
    return """
    <g id="rear_dipper">
      <path d="M 440,336 C 458,326 480,336 482,360 L 472,450 L 338,796 C 326,812 296,804 298,780 L 402,438 L 424,352 Z"
            fill="url(#yel)" stroke="#181C22" stroke-width="3.6" stroke-linejoin="round"/>
      <path d="M 440,454 L 410,466 L 320,758 L 342,760 Z" fill="#C97B0E" stroke="#181C22" stroke-width="1.8"/>
      <path d="M 366,472 L 410,474 L 402,514 L 364,504 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="2.8" stroke-linejoin="round"/>
      <path d="M 324,720 L 366,732 L 348,768 L 314,756 Z"
            fill="#4A535E" stroke="#181C22" stroke-width="2.4" stroke-linejoin="round"/>
      """ + svg_pin(464, 348, 10, 5) + svg_pin(448, 434, 12, 6) + svg_pin(384, 488, 10, 5) + svg_pin(314, 784, 12, 6) + """
    </g>
    """


def svg_rear_bucket() -> str:
    # Deep curved excavator digging bucket matching backhoe digging scoop:
    # Deep backplate & curved bottom shell, yellow-orange side plate, dark steel side cutters,
    # 4 prominent sharp dark steel digging teeth extending from the cutting edge lip.
    return """
    <g id="rear_bucket">
      <!-- Upper Hanger Clevis Brackets & Linkage Horns (dark steel) -->
      <path d="M 294,760 L 358,698 L 388,718 L 334,802 L 290,788 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.2" stroke-linejoin="round"/>

      <!-- Deep Curved Main Digging Scoop Shell (dark bucket metal) -->
      <path d="M 306,780 C 246,798 214,848 224,904 C 234,942 274,954 326,928 L 414,846 L 396,822 L 328,796 Z"
            fill="url(#bucketMetal)" stroke="#181C22" stroke-width="3.8" stroke-linejoin="round"/>

      <!-- Reinforced Yellow-Orange Side Shell Plate -->
      <path d="M 296,796 C 254,812 236,854 246,892 C 258,920 302,920 348,884 L 338,806 Z"
            fill="url(#yelWarm)" stroke="#181C22" stroke-width="2.8" stroke-linejoin="round"/>
      <path d="M 276,826 C 256,842 248,868 256,890 C 266,904 290,904 324,878 Z"
            fill="#282E35" fill-opacity="0.30"/>

      <!-- Heavy Steel Cutting Lip & Side Cutters -->
      <polygon points="330,926 422,842 440,864 348,948" fill="#464E59" stroke="#181C22" stroke-width="2.8" stroke-linejoin="round"/>

      <!-- 4 Prominent Sharp Digging Teeth along cutting lip -->
      <polygon points="418,838 464,818 430,860" fill="#323841" stroke="#181C22" stroke-width="2.6" stroke-linejoin="round"/>
      <polygon points="396,858 442,838 408,880" fill="#323841" stroke="#181C22" stroke-width="2.6" stroke-linejoin="round"/>
      <polygon points="374,878 420,858 386,900" fill="#323841" stroke="#181C22" stroke-width="2.6" stroke-linejoin="round"/>
      <polygon points="352,898 398,878 364,920" fill="#323841" stroke="#181C22" stroke-width="2.6" stroke-linejoin="round"/>

      """ + svg_pin(362, 720, 10, 5) + svg_pin(314, 784, 12, 6) + """
    </g>
    """


def svg_stabilizer_leg() -> str:
    # Vertical industrial stabilizer outrigger slider & wide pad (tucked safely at y=1030 at rest -> 60px clear; drops to y=1090 flat on road when deployed!)
    return """
    <g id="stabilizer_leg">
      <!-- Vertical Inner Outrigger Box Beam -->
      <path d="M 734,872 L 770,872 L 772,1004 L 732,1004 Z"
            fill="url(#yelWarm)" stroke="#181C22" stroke-width="3.4" stroke-linejoin="round"/>
      <!-- Lower Clevis Saddle -->
      <rect x="730" y="982" width="44" height="24" rx="4" fill="url(#darkSteel)" stroke="#181C22" stroke-width="2.6"/>
      <!-- Wide Pivoting Stabilizer Ground Footpad -->
      <path d="M 712,1006 L 792,1006 L 798,1024 L 706,1024 Z"
            fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.2" stroke-linejoin="round"/>
      <rect x="710" y="1022" width="84" height="8" rx="2" fill="#1C2026" stroke="#181C22" stroke-width="2"/>
      """ + svg_pin(752, 888, 10, 5) + svg_pin(752, 996, 9, 4.5) + """
    </g>
    """


def svg_details() -> Dict[str, str]:
    return {
        "headlights": """
        <g id="headlights">
          <path d="M 1814,724 L 1846,728 L 1848,766 L 1814,766 Z" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3" stroke-linejoin="round"/>
          <rect x="1834" y="732" width="12" height="26" rx="3" fill="#F2F6FC" stroke="#181C22" stroke-width="2"/>
          <rect x="1822" y="728" width="12" height="8" rx="2" fill="#F59E0B" stroke="#181C22" stroke-width="1.6"/>
        </g>
        """,
        "rear_lights": """
        <g id="rear_lights">
          <rect x="876" y="688" width="24" height="62" rx="5" fill="#232830" stroke="#181C22" stroke-width="2.8"/>
          <rect x="880" y="694" width="14" height="22" rx="3" fill="#EF4444" stroke="#181C22" stroke-width="1.6"/>
          <rect x="880" y="720" width="14" height="22" rx="3" fill="#F59E0B" stroke="#181C22" stroke-width="1.6"/>
        </g>
        """,
        "roof_beacon": """
        <g id="roof_beacon">
          <rect x="1246" y="376" width="44" height="18" rx="4" fill="url(#darkSteel)" stroke="#181C22" stroke-width="2.8"/>
          <path d="M 1252,376 L 1258,346 C 1261,340 1275,340 1278,346 L 1284,376 Z"
                fill="url(#amberGlow)" stroke="#181C22" stroke-width="2.8" stroke-linejoin="round"/>
          <ellipse cx="1264" cy="356" rx="4" ry="8" fill="#FFFBEB" fill-opacity="0.65"/>
        </g>
        """,
        "exhaust_pipe": """
        <g id="exhaust_pipe">
          <path d="M 1502,684 L 1528,684 L 1528,554 L 1502,554 Z" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3.2"/>
          <path d="M 1508,554 L 1508,494 C 1508,474 1498,464 1482,456 L 1474,474 C 1486,478 1492,486 1492,498 L 1492,554 Z"
                fill="url(#midSteel)" stroke="#181C22" stroke-width="3" stroke-linejoin="round"/>
          <rect x="1498" y="616" width="34" height="12" rx="3" fill="#5D6673" stroke="#181C22" stroke-width="2"/>
          <rect x="1498" y="568" width="34" height="12" rx="3" fill="#5D6673" stroke="#181C22" stroke-width="2"/>
        </g>
        """,
    }


def make_hydraulic_pair_svgs(barrel_len: float, piston_len: float, radius: float = 13.0) -> Tuple[str, str]:
    r_c = max(6.5, radius * 0.62)
    r_rod = max(5.5, radius * 0.48)
    yc = 36.0

    bw = int(math.ceil(barrel_len + 56))
    bh = 72
    x0 = 24.0
    x1 = x0 + barrel_len
    barrel_svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{bw}" height="{bh}" viewBox="0 0 {bw} {bh}">
      {SVG_DEFS}
      <rect x="{x0:.1f}" y="{yc - r_c*1.1:.1f}" width="22" height="{r_c*2.2:.1f}" rx="4" fill="#232830" stroke="#181C22" stroke-width="2.6"/>
      <circle cx="{x0:.1f}" cy="{yc:.1f}" r="{r_c*1.15:.1f}" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.8"/>
      <circle cx="{x0:.1f}" cy="{yc:.1f}" r="{r_c*0.52:.1f}" fill="#A4AEB9" stroke="#181C22" stroke-width="1.8"/>
      <rect x="{x0 + 16:.1f}" y="{yc - radius:.1f}" width="{barrel_len - 22:.1f}" height="{radius*2:.1f}" rx="4" fill="url(#darkSteel)" stroke="#181C22" stroke-width="3"/>
      <line x1="{x0 + 20:.1f}" y1="{yc - radius*0.55:.1f}" x2="{x1 - 12:.1f}" y2="{yc - radius*0.55:.1f}" stroke="#75808E" stroke-width="3" stroke-linecap="round"/>
      <rect x="{x1 - 14:.1f}" y="{yc - radius*1.18:.1f}" width="18" height="{radius*2.36:.1f}" rx="3" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.8"/>
    </svg>"""

    pw = int(math.ceil(piston_len + 56))
    ph = 72
    px_end = 20.0 + piston_len
    piston_svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{pw}" height="{ph}" viewBox="0 0 {pw} {ph}">
      {SVG_DEFS}
      <rect x="16.0" y="{yc - r_rod:.1f}" width="{piston_len - 6:.1f}" height="{r_rod*2:.1f}" rx="3" fill="url(#chromeRod)" stroke="#181C22" stroke-width="2.6"/>
      <rect x="{px_end - 22:.1f}" y="{yc - r_c*1.05:.1f}" width="22" height="{r_c*2.1:.1f}" rx="4" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.6"/>
      <circle cx="{px_end:.1f}" cy="{yc:.1f}" r="{r_c*1.1:.1f}" fill="url(#midSteel)" stroke="#181C22" stroke-width="2.8"/>
      <circle cx="{px_end:.1f}" cy="{yc:.1f}" r="{r_c*0.5:.1f}" fill="#B4BEC9" stroke="#181C22" stroke-width="1.8"/>
    </svg>"""

    return barrel_svg, piston_svg


HYDRAULIC_SPECS: List[Dict[str, Any]] = [
    {"prefix": "front_lift", "folder": "hydraulics", "base": PINS["front_lift_cyl_base"], "head": PINS["front_lift_cyl_head"], "barrel_len": 215.0, "piston_len": 240.0, "radius": 13.5},
    {"prefix": "front_bucket", "folder": "hydraulics", "base": PINS["front_bucket_cyl_base"], "head": PINS["front_bucket_cyl_head"], "barrel_len": 250.0, "piston_len": 255.0, "radius": 12.0},
    {"prefix": "rear_boom", "folder": "hydraulics", "base": PINS["rear_boom_cyl_base"], "head": PINS["rear_boom_cyl_head"], "barrel_len": 175.0, "piston_len": 215.0, "radius": 13.5},
    {"prefix": "rear_dipper", "folder": "hydraulics", "base": PINS["rear_dipper_cyl_base"], "head": PINS["rear_dipper_cyl_head"], "barrel_len": 175.0, "piston_len": 205.0, "radius": 13.0},
    {"prefix": "rear_bucket", "folder": "hydraulics", "base": PINS["rear_bucket_cyl_base"], "head": PINS["rear_bucket_cyl_head"], "barrel_len": 165.0, "piston_len": 205.0, "radius": 11.5},
    {"prefix": "stabilizer", "folder": "stabilizers", "base": PINS["stabilizer_cyl_base"], "head": PINS["stabilizer_cyl_head"], "barrel_len": 158.0, "piston_len": 195.0, "radius": 11.0},
]


def ensure_qt_app() -> None:
    if QGuiApplication.instance() is None:
        QGuiApplication([])


def render_svg_to_rgba(svg_text: str, w: int, h: int, supersample: int = 2) -> np.ndarray:
    ensure_qt_app()
    sw, sh = w * supersample, h * supersample
    qimg = QImage(sw, sh, QImage.Format.Format_ARGB32_Premultiplied)
    qimg.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(svg_text.encode("utf-8")))
    painter = QPainter(qimg)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer.render(painter, QRectF(0, 0, sw, sh))
    painter.end()

    qrgba = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = qrgba.bits()
    arr = np.frombuffer(ptr, dtype=np.uint8, count=sh * sw * 4).reshape((sh, sw, 4)).copy()
    if supersample > 1:
        arr = np.array(Image.fromarray(arr, mode="RGBA").resize((w, h), Image.Resampling.LANCZOS))
    zero_m = arr[:, :, 3] == 0
    arr[zero_m, :3] = 0
    return arr


def wrap_master_svg_group(inner_svg: str, w: int = MASTER_W, h: int = MASTER_H) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">{SVG_DEFS}{inner_svg}</svg>'


def alpha_composite(canvas: np.ndarray, sprite: np.ndarray, x: int, y: int) -> None:
    ch, cw = canvas.shape[:2]
    sh, sw = sprite.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(cw, x + sw), min(ch, y + sh)
    if x1 <= x0 or y1 <= y0:
        return
    sx0, sy0 = x0 - x, y0 - y
    sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
    sub = sprite[sy0:sy1, sx0:sx1]
    a = sub[:, :, 3:4].astype(np.float32) / 255.0
    fg = sub[:, :, :3].astype(np.float32)
    dst = canvas[y0:y1, x0:x1, :3].astype(np.float32)
    if canvas.shape[2] == 4:
        da = canvas[y0:y1, x0:x1, 3:4].astype(np.float32) / 255.0
        out_a = a + da * (1.0 - a)
        safe_a = np.maximum(out_a, 1e-5)
        out_rgb = (a * fg + da * (1.0 - a) * dst) / safe_a
        canvas[y0:y1, x0:x1, :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
        canvas[y0:y1, x0:x1, 3:4] = np.clip(out_a * 255.0, 0, 255).astype(np.uint8)
    else:
        canvas[y0:y1, x0:x1, :3] = np.clip(a * fg + (1.0 - a) * dst, 0, 255).astype(np.uint8)


def place_hydraulic_pair(
    canvas: np.ndarray,
    barrel_rgba: np.ndarray,
    piston_rgba: np.ndarray,
    base_pin_world: Tuple[float, float],
    head_pin_world: Tuple[float, float],
    barrel_len: float,
    piston_len: float,
) -> None:
    bx, by = base_pin_world
    hx, hy = head_pin_world
    dx = hx - bx
    dy = hy - by
    ang_deg = math.degrees(math.atan2(dy, dx))

    def draw_rotated(sprite: np.ndarray, local_piv: Tuple[float, float], target_world: Tuple[float, float]) -> None:
        h, w = sprite.shape[:2]
        diag = int(math.ceil(math.hypot(w, h))) + 20
        pad = np.zeros((diag, diag, 4), dtype=np.uint8)
        ox = (diag - w) // 2
        oy = (diag - h) // 2
        pad[oy : oy + h, ox : ox + w] = sprite
        px, py = ox + local_piv[0], oy + local_piv[1]
        rot_pil = Image.fromarray(pad, mode="RGBA").rotate(-ang_deg, resample=Image.Resampling.BICUBIC, center=(px, py))
        rot = np.array(rot_pil, dtype=np.uint8)
        tx = int(round(target_world[0] - px))
        ty = int(round(target_world[1] - py))
        alpha_composite(canvas, rot, tx, ty)

    draw_rotated(piston_rgba, (20.0 + piston_len, 36.0), (hx, hy))
    draw_rotated(barrel_rgba, (24.0, 36.0), (bx, by))
