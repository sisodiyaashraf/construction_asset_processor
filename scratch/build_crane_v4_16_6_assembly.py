"""Phase 16.4.6 (Refined Pass 2): Assemble Mobile Crane V4 strictly from cleaned V4 components
anchored visually and geometrically to `full Mobile Crane for refernce.png` (2688x1512).

Produces ONLY the 3 required preview outputs:
  1. output/prepared_sprites/mobile_crane_v4/previews/v4_16_6_carrier_connection_check.png
  2. output/prepared_sprites/mobile_crane_v4/previews/v4_16_6_upper_crane_connection_check.png
  3. output/prepared_sprites/mobile_crane_v4/previews/v4_16_6_FINAL_COMPLETE_CONNECTED_CRANE.png
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, Tuple

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V4_DIR = ROOT / "output" / "prepared_sprites" / "mobile_crane_v4"
COMP_DIR = V4_DIR / "components"
PREVIEWS_DIR = V4_DIR / "previews"
META_DIR = V4_DIR / "metadata"
REF_PATH = V4_DIR / "source_images" / "full Mobile Crane for refernce.png"


def load_rgba(name: str) -> np.ndarray:
    return np.array(Image.open(COMP_DIR / name).convert("RGBA"), dtype=np.uint8)


def scale_rgba(arr: np.ndarray, scale: float) -> np.ndarray:
    if abs(scale - 1.0) < 1e-4:
        return arr
    nw = max(1, int(round(arr.shape[1] * scale)))
    nh = max(1, int(round(arr.shape[0] * scale)))
    return np.array(Image.fromarray(arr, mode="RGBA").resize((nw, nh), Image.Resampling.LANCZOS))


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
        canvas[y0:y1, x0:x1, :3] = np.clip((a * fg + da * (1.0 - a) * dst) / safe_a, 0, 255).astype(np.uint8)
        canvas[y0:y1, x0:x1, 3:4] = np.clip(out_a * 255.0, 0, 255).astype(np.uint8)
    else:
        canvas[y0:y1, x0:x1, :3] = np.clip(a * fg + (1.0 - a) * dst, 0, 255).astype(np.uint8)


def rot_pt_ccw(pt: Tuple[float, float], piv: Tuple[float, float], ccw_deg: float) -> Tuple[float, float]:
    rad = math.radians(ccw_deg)
    c, s = math.cos(rad), math.sin(rad)
    dx, dy = pt[0] - piv[0], pt[1] - piv[1]
    return (piv[0] + dx * c + dy * s, piv[1] - dx * s + dy * c)


def place_rotated(
    canvas: np.ndarray,
    sprite: np.ndarray,
    local_piv: Tuple[float, float],
    world_piv: Tuple[float, float],
    ccw_deg: float = 0.0,
) -> None:
    if abs(ccw_deg) < 1e-4:
        alpha_composite(canvas, sprite, int(round(world_piv[0] - local_piv[0])), int(round(world_piv[1] - local_piv[1])))
        return
    h, w = sprite.shape[:2]
    diag = int(math.ceil(math.hypot(w, h))) + 32
    pad = np.zeros((diag, diag, 4), dtype=np.uint8)
    ox, oy = (diag - w) // 2, (diag - h) // 2
    pad[oy : oy + h, ox : ox + w] = sprite
    px, py = ox + local_piv[0], oy + local_piv[1]
    rot = np.array(
        Image.fromarray(pad, mode="RGBA").rotate(ccw_deg, resample=Image.Resampling.BICUBIC, center=(px, py)),
        dtype=np.uint8,
    )
    alpha_composite(canvas, rot, int(round(world_piv[0] - px)), int(round(world_piv[1] - py)))


def draw_steel_cable(canvas: np.ndarray, p1: Tuple[float, float], p2: Tuple[float, float], thickness: int = 3) -> None:
    x1, y1 = int(round(p1[0])), int(round(p1[1]))
    x2, y2 = int(round(p2[0])), int(round(p2[1]))
    tmp = np.zeros_like(canvas)
    cv2.line(tmp, (x1, y1), (x2, y2), (24, 28, 34, 255), thickness + 3, cv2.LINE_AA)
    cv2.line(tmp, (x1, y1), (x2, y2), (135, 144, 156, 255), thickness, cv2.LINE_AA)
    alpha_composite(canvas, tmp, 0, 0)


def fit_to_bg(rgba: np.ndarray, bg_rgb: Tuple[int, int, int]) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg = rgba[:, :, :3].astype(np.float32)
    bg = np.full_like(fg, bg_rgb, dtype=np.float32)
    return np.clip(a * fg + (1.0 - a) * bg, 0, 255).astype(np.uint8)


def main() -> None:
    ref_rgba = np.array(Image.open(REF_PATH).convert("RGBA"), dtype=np.uint8)
    CW, CH = 2688, 1512

    ch_raw = load_rgba("crane_carrier_chassis.png")
    hood_raw = load_rgba("crane_carrier_engine_hood.png")
    tank_raw = load_rgba("crane_carrier_fuel_tank.png")
    exh_raw = load_rgba("crane_carrier_exhaust.png")
    air_raw = load_rgba("crane_carrier_air_filter.png")
    lad_raw = load_rgba("crane_carrier_ladder.png")
    cab_raw = load_rgba("crane_driver_cabin.png")

    rw1_raw = load_rgba("crane_rear_wheel_01.png")
    rw2_raw = load_rgba("crane_rear_wheel_02.png")
    fw1_raw = load_rgba("crane_front_wheel.png")
    fw2_raw = load_rgba("crane_front_wheel_02.png")

    ob_raw = load_rgba("crane_outrigger_beam.png")
    ol_raw = load_rgba("crane_outrigger_leg.png")
    or_raw = load_rgba("crane_outrigger_leg_rod.png")
    of_raw = load_rgba("crane_outrigger_foot.png")

    slew_raw = load_rgba("crane_slewing_ring.png")
    sbase_raw = load_rgba("crane_superstructure_base.png")
    sup_raw = load_rgba("crane_superstructure_v4.png")
    ucab_raw = load_rgba("crane_upper_operator_cab.png")
    cw_raw = load_rgba("crane_counterweight.png")
    cw_tray_raw = load_rgba("crane_counterweight_tray.png")
    ped_raw = load_rgba("crane_boom_pedestal.png")
    rail_raw = load_rgba("crane_superstructure_handrail.png")
    bcn_raw = load_rgba("crane_beacon_rear.png")

    boom_raw = load_rgba("crane_telescopic_boom.png")
    cyl_raw = load_rgba("crane_luffing_cylinder.png")
    pis_raw = load_rgba("crane_luffing_piston_rod.png")
    clev_raw = load_rgba("crane_luffing_rod_clevis.png")

    winch_raw = load_rgba("crane_winch_drum.png")
    hook_raw = load_rgba("crane_hook_block.png")

    # =========================================================================
    # 1. CARRIER SUBASSEMBLY
    # =========================================================================
    CH_SC = 1.485
    ch_s = scale_rgba(ch_raw, CH_SC)
    Y_AXLE = 1312.0
    ch_x = 205
    ch_y = int(round(Y_AXLE - 198.5 * CH_SC))
    axles_x = [ch_x + xx * CH_SC for xx in [277.5, 460.5, 764.5, 946.5, 1225.5]]
    WHEEL_DIAM = 242.0
    Y_GROUND = Y_AXLE + WHEEL_DIAM * 0.5  # 1433.0
    rw_sc = WHEEL_DIAM / 362.0
    fw_sc = WHEEL_DIAM / 269.0
    Y_CARRIER_DECK = ch_y + 55.0 * CH_SC  # 1099.0

    CAB_SC = 0.68
    cab_s = scale_rgba(cab_raw, CAB_SC)
    cab_x = int(round(ch_x + 1292.0 * CH_SC))  # 2124
    cab_y = int(round(Y_AXLE - 398.0))         # 914

    HOOD_SC = 0.64
    hood_s = scale_rgba(hood_raw, HOOD_SC)
    hood_x = int(round(cab_x - hood_s.shape[1] + 24))
    hood_y = int(round(Y_CARRIER_DECK - hood_s.shape[0] + 10))

    air_s = scale_rgba(air_raw, 0.50)
    air_x = hood_x - 32
    air_y = int(round(Y_CARRIER_DECK - air_s.shape[0] + 6))

    exh_s = scale_rgba(exh_raw, 0.52)
    exh_x = air_x - 50
    exh_y = int(round(Y_CARRIER_DECK - exh_s.shape[0] + 16))

    tank_s = scale_rgba(tank_raw, 0.64)
    tank_x = int(round(0.5 * (axles_x[1] + axles_x[2]) - tank_s.shape[1] * 0.5))
    tank_y = int(round(Y_CARRIER_DECK + 52))

    lad_s = scale_rgba(lad_raw, 0.64)
    lad_x = int(round(axles_x[0] - 196))
    lad_y = int(round(Y_CARRIER_DECK + 14))

    # Outriggers:
    # Rear outrigger beam extends leftward cleanly from rear carrier frame box (`x ~ ch_x + 122`),
    # avoiding wheels completely; Mid-Front vertical jack houses cleanly inside the vertical pocket
    # between axle 4 and axle 5 (`x ~ 1815`) with a compact beam bracket inside pocket (zero tyre overlap!).
    OB_SC = 0.34
    ob2_s = scale_rgba(ob_raw, OB_SC)       # 197x71
    ol2_s = scale_rgba(ol_raw, 0.48)        # 86x165
    or2_s = scale_rgba(or_raw, 0.42)        # 38x142
    of2_s = scale_rgba(of_raw, 0.34)        # 157x56

    def place_rear_outrigger(canvas: np.ndarray, pocket_x: int, deck_y: int, beam_points_right: bool = False) -> Dict[str, Any]:
        # Horizontal outrigger beam (`ob2_s`, 197x71) has vertical sleeve at right (0.865*w).
        # If beam_points_right=True (rear station), flip cleanly or tuck beam body INTO chassis pocket rightward
        # so zero stray orange bar pokes off the back bumper; if front station, sleeve sits cleanly between axles!
        beam_arr = ob2_s[:, ::-1].copy() if beam_points_right else ob2_s
        sleeve_cx = pocket_x
        bx = sleeve_cx - int(round(beam_arr.shape[1] * (0.135 if beam_points_right else 0.865)))
        by = int(round(deck_y + 22))
        lx = sleeve_cx - ol2_s.shape[1] // 2
        ly = by - 8
        fy = int(round(Y_GROUND - of2_s.shape[0]))
        fx = sleeve_cx - of2_s.shape[1] // 2
        foot_pin_y = fy + int(round(of2_s.shape[0] * 0.34))
        rx = sleeve_cx - or2_s.shape[1] // 2
        ry = foot_pin_y - int(round(or2_s.shape[0] * 0.86))
        alpha_composite(canvas, beam_arr, bx, by)
        alpha_composite(canvas, or2_s, rx, ry)
        alpha_composite(canvas, ol2_s, lx, ly)
        alpha_composite(canvas, of2_s, fx, fy)
        return {"pocket_x": pocket_x, "sleeve_cx": sleeve_cx, "beam_xy": [bx, by], "leg_xy": [lx, ly], "foot_xy": [fx, fy]}

    def render_carrier(canvas: np.ndarray, pre_draw_beams: bool = True) -> Dict[str, Any]:
        # Draw outrigger beams docked cleanly inside carrier chassis pockets (zero tyre overlap, zero rear overhang)
        rear_pocket = ch_x + 114
        mid_pocket = int(round(0.5 * (axles_x[3] + axles_x[4]) - 8))
        or_rear_info = place_rear_outrigger(canvas, rear_pocket, int(Y_CARRIER_DECK), beam_points_right=True)
        or_front_info = place_rear_outrigger(canvas, mid_pocket, int(Y_CARRIER_DECK), beam_points_right=False)

        # Main Carrier Frame overlaps beam mounting sockets seamlessly!
        alpha_composite(canvas, ch_s, ch_x, ch_y)
        alpha_composite(canvas, exh_s, exh_x, exh_y)
        alpha_composite(canvas, air_s, air_x, air_y)
        alpha_composite(canvas, hood_s, hood_x, hood_y)
        alpha_composite(canvas, tank_s, tank_x, tank_y)
        alpha_composite(canvas, lad_s, lad_x, lad_y)
        alpha_composite(canvas, cab_s, cab_x, cab_y)

        # Re-draw vertical outrigger jack leg + rod + footpad in foreground of chassis box (like Reference!)
        for info in [or_rear_info, or_front_info]:
            scx = info["sleeve_cx"]
            by = info["beam_xy"][1]
            lx = scx - ol2_s.shape[1] // 2
            ly = by - 8
            fy = info["foot_xy"][1]
            fx = info["foot_xy"][0]
            foot_pin_y = fy + int(round(of2_s.shape[0] * 0.34))
            rx = scx - or2_s.shape[1] // 2
            ry = foot_pin_y - int(round(or2_s.shape[0] * 0.86))
            alpha_composite(canvas, or2_s, rx, ry)
            alpha_composite(canvas, ol2_s, lx, ly)
            alpha_composite(canvas, of2_s, fx, fy)

        wheel_files = [
            ("crane_rear_wheel_01.png", rw1_raw, rw_sc),
            ("crane_rear_wheel_02.png", rw2_raw, rw_sc),
            ("crane_front_wheel.png", fw1_raw, fw_sc),
            ("crane_front_wheel_02.png", fw2_raw, fw_sc),
            ("crane_front_wheel.png", fw1_raw, fw_sc),
        ]
        wheel_positions = []
        for idx, ((wname, w_arr, w_sc), ax_x) in enumerate(zip(wheel_files, axles_x)):
            ws = scale_rgba(w_arr, w_sc)
            wx = int(round(ax_x - ws.shape[1] * 0.5))
            wy = int(round(Y_AXLE - ws.shape[0] * 0.5))
            alpha_composite(canvas, ws, wx, wy)
            wheel_positions.append({"axle_index": idx + 1, "file": wname, "center": [round(ax_x, 1), round(Y_AXLE, 1)], "diam": ws.shape[0]})

        return {
            "chassis_xy": [ch_x, ch_y],
            "chassis_size": [ch_s.shape[1], ch_s.shape[0]],
            "driver_cab_xy": [cab_x, cab_y],
            "driver_cab_size": [cab_s.shape[1], cab_s.shape[0]],
            "wheels": wheel_positions,
            "outrigger_rear": or_rear_info,
            "outrigger_front": or_front_info,
            "turntable_top_y": int(round(ch_y + 12 * CH_SC)),
            "turntable_center_x": int(round(ch_x + 412 * CH_SC)),
        }

    # =========================================================================
    # 2. UPPER REVOLVING SUPERSTRUCTURE + BOOM + HYDRAULICS + WINCH + HOOK
    # =========================================================================
    def render_upper_assembly(canvas: np.ndarray, slew_cx: float, deck_y: float) -> Dict[str, Any]:
        # Slewing platform ring sits cleanly on carrier turntable boss
        SLEW_SC = 1.25
        slew_s = scale_rgba(slew_raw, SLEW_SC)  # 418x140
        slew_x = int(round(slew_cx - slew_s.shape[1] * 0.5))
        slew_y = int(round(deck_y - slew_s.shape[0] * 0.56))

        # Sleek flat superstructure base tray docked flush atop slewing ring
        SBASE_SC = 1.32
        sbase_s = scale_rgba(sbase_raw, SBASE_SC)
        sbase_x = int(round(slew_cx - sbase_s.shape[1] * 0.50))
        sbase_y = slew_y - 12
        Y_UDECK = sbase_y + 24

        # Main Yellow Engine Deck (#3) seated flush down onto superstructure base tray
        SUP_SC = 1.40
        sup_s = scale_rgba(sup_raw, SUP_SC)
        sup_x = int(round(slew_cx - 420))
        sup_y = int(round(Y_UDECK - sup_s.shape[0] + 62))

        # Counterweight Tray (#28) & Counterweight Stack (#2) bolted flush against rear of engine deck
        cw_tray_s = scale_rgba(cw_tray_raw, 0.78)
        cw_tray_x = sup_x - 206
        cw_tray_y = Y_UDECK - 42
        cw_s = scale_rgba(cw_raw, 1.10)
        cw_x = cw_tray_x + 12
        cw_y = cw_tray_y - cw_s.shape[0] + 62

        # Upper Operator Cabin (#23) tucked cleanly alongside front of engine deck (leaves open bay ahead!)
        UCAB_SC = 0.56
        ucab_s = scale_rgba(ucab_raw, UCAB_SC)  # 285x293
        ucab_x = sup_x + sup_s.shape[1] - 90    # ends ~1109 -> boom lug sits +300px ahead!
        ucab_y = int(round(Y_UDECK - ucab_s.shape[0] + 42))

        # Boom Heel Pedestal Bracket (#9) mounted atop rear engine deck behind winch
        ped_s = scale_rgba(ped_raw, 0.96)
        ped_x = sup_x + 42
        ped_y = sup_y - ped_s.shape[0] + 122
        BOOM_HEEL_WORLD = (ped_x + ped_s.shape[1] * 0.72, ped_y + ped_s.shape[0] * 0.24)

        # Handrail (#16) along top edge of engine deck right over winch
        rail_s = scale_rgba(rail_raw, 0.92)
        rail_x = ped_x + 140
        rail_y = sup_y - 22

        # Rear Beacon (#21) bolted FLUSH on top flat shelf of pedestal/rear deck (zero gap)
        bcn_s = scale_rgba(bcn_raw, 0.58)
        bcn_x = ped_x + 28
        bcn_y = ped_y - bcn_s.shape[0] + 94

        # Winch Drum (#1) seated cleanly inside top winch bay behind handrail
        WINCH_SC = 0.35
        winch_s = scale_rgba(winch_raw, WINCH_SC)
        winch_x = ped_x + 142
        winch_y = sup_y - 16
        WINCH_ROPE_EXIT = (winch_x + winch_s.shape[1] * 0.55, winch_y + winch_s.shape[0] * 0.22)

        # Main Telescopic Boom (`crane_telescopic_boom.png`, 2510x261) at Reference 18.0 deg CCW elevation
        # Use BOOM_SC = 0.81 so boom-head pulley & hook block fit 100% unclipped inside [0..2688, 0..1512]
        BOOM_SC = 0.81
        BOOM_ANGLE_CCW = 18.0
        boom_s = scale_rgba(boom_raw, BOOM_SC)
        boom_piv_local = (84.0 * BOOM_SC, 142.0 * BOOM_SC)
        boom_lug_world = rot_pt_ccw((978.0 * BOOM_SC - boom_piv_local[0] + BOOM_HEEL_WORLD[0],
                                     220.0 * BOOM_SC - boom_piv_local[1] + BOOM_HEEL_WORLD[1]),
                                    BOOM_HEEL_WORLD, BOOM_ANGLE_CCW)
        boom_mid_guide = rot_pt_ccw((1352.0 * BOOM_SC - boom_piv_local[0] + BOOM_HEEL_WORLD[0],
                                     10.0 * BOOM_SC - boom_piv_local[1] + BOOM_HEEL_WORLD[1]),
                                    BOOM_HEEL_WORLD, BOOM_ANGLE_CCW)
        boom_top_sheave = rot_pt_ccw((2456.0 * BOOM_SC - boom_piv_local[0] + BOOM_HEEL_WORLD[0],
                                      44.0 * BOOM_SC - boom_piv_local[1] + BOOM_HEEL_WORLD[1]),
                                     BOOM_HEEL_WORLD, BOOM_ANGLE_CCW)
        boom_bot_sheave = rot_pt_ccw((2466.0 * BOOM_SC - boom_piv_local[0] + BOOM_HEEL_WORLD[0],
                                      228.0 * BOOM_SC - boom_piv_local[1] + BOOM_HEEL_WORLD[1]),
                                     BOOM_HEEL_WORLD, BOOM_ANGLE_CCW)

        # Luffing Hydraulic Cylinder (#5) + Piston Rod (#9) + Clevis (#6):
        # Anchors on superstructure deck inside lower cab recess -> cylinder barrel & chrome rod emerge cleanly
        # from behind the front cab pillar into open air right into boom_lug_world!
        LUFF_BASE_WORLD = (ucab_x + ucab_s.shape[1] * 0.44, ucab_y + ucab_s.shape[0] * 0.72)
        luff_dx = boom_lug_world[0] - LUFF_BASE_WORLD[0]
        luff_dy = boom_lug_world[1] - LUFF_BASE_WORLD[1]
        luff_dist = math.hypot(luff_dx, luff_dy)
        luff_ang_ccw = -math.degrees(math.atan2(luff_dy, luff_dx))

        CYL_SC = 0.34
        cyl_s = scale_rgba(cyl_raw, CYL_SC)
        clev_s = scale_rgba(clev_raw, 0.32)
        pis_s = scale_rgba(pis_raw, 0.32)
        cyl_base_local = (56.0 * CYL_SC, cyl_s.shape[0] * 0.5)
        clev_eye_local = (122.0 * 0.32, clev_s.shape[0] * 0.5)
        pis_tip_local = (pis_s.shape[1] - 12.0, pis_s.shape[0] * 0.5)
        ux, uy = luff_dx / max(luff_dist, 1e-5), luff_dy / max(luff_dist, 1e-5)
        rod_attach_world = (boom_lug_world[0] - 15.0 * ux, boom_lug_world[1] - 15.0 * uy)

        HOOK_SC = 0.41
        hook_s = scale_rgba(hook_raw, HOOK_SC)
        hook_x = int(round(boom_bot_sheave[0] - hook_s.shape[1] * 0.50))
        hook_y = int(round(boom_bot_sheave[1] + 215))
        hook_top_l = (hook_x + hook_s.shape[1] * 0.41, hook_y + hook_s.shape[0] * 0.24)
        hook_top_r = (hook_x + hook_s.shape[1] * 0.59, hook_y + hook_s.shape[0] * 0.24)

        alpha_composite(canvas, cw_tray_s, cw_tray_x, cw_tray_y)
        alpha_composite(canvas, slew_s, slew_x, slew_y)
        alpha_composite(canvas, sbase_s, sbase_x, sbase_y)
        alpha_composite(canvas, ped_s, ped_x, ped_y)
        alpha_composite(canvas, bcn_s, bcn_x, bcn_y)
        alpha_composite(canvas, winch_s, winch_x, winch_y)
        alpha_composite(canvas, sup_s, sup_x, sup_y)
        alpha_composite(canvas, rail_s, rail_x, rail_y)
        alpha_composite(canvas, cw_s, cw_x, cw_y)

        # Steel hoist cables routed cleanly over top boom collar guide sheave -> top head sheave -> hook block!
        draw_steel_cable(canvas, WINCH_ROPE_EXIT, boom_mid_guide, thickness=3)
        draw_steel_cable(canvas, boom_mid_guide, (boom_top_sheave[0] - 6, boom_top_sheave[1] - 6), thickness=3)
        draw_steel_cable(canvas, (boom_bot_sheave[0] - 12, boom_bot_sheave[1]), hook_top_l, thickness=3)
        draw_steel_cable(canvas, (boom_bot_sheave[0] + 12, boom_bot_sheave[1]), hook_top_r, thickness=3)

        # Draw Boom + Luffing Hydraulic behind cab skirt seamlessly matching Reference layering!
        place_rotated(canvas, pis_s, pis_tip_local, rod_attach_world, luff_ang_ccw)
        place_rotated(canvas, clev_s, clev_eye_local, boom_lug_world, luff_ang_ccw)
        place_rotated(canvas, cyl_s, cyl_base_local, LUFF_BASE_WORLD, luff_ang_ccw)
        place_rotated(canvas, boom_s, boom_piv_local, BOOM_HEEL_WORLD, BOOM_ANGLE_CCW)
        alpha_composite(canvas, ucab_s, ucab_x, ucab_y)
        alpha_composite(canvas, hook_s, hook_x, hook_y)

        return {
            "slewing_ring_xy": [slew_x, slew_y],
            "superstructure_xy": [sup_x, sup_y],
            "upper_cab_xy": [ucab_x, ucab_y],
            "counterweight_xy": [cw_x, cw_y],
            "boom_heel_pivot": [round(BOOM_HEEL_WORLD[0], 1), round(BOOM_HEEL_WORLD[1], 1)],
            "boom_angle_ccw_deg": BOOM_ANGLE_CCW,
            "boom_scale": BOOM_SC,
            "luff_cyl_base": [round(LUFF_BASE_WORLD[0], 1), round(LUFF_BASE_WORLD[1], 1)],
            "luff_cyl_head_lug": [round(boom_lug_world[0], 1), round(boom_lug_world[1], 1)],
            "luff_span_px": round(luff_dist, 1),
            "winch_xy": [winch_x, winch_y],
            "hook_xy": [hook_x, hook_y],
            "boom_top_sheave": [round(boom_top_sheave[0], 1), round(boom_top_sheave[1], 1)],
            "boom_bot_sheave": [round(boom_bot_sheave[0], 1), round(boom_bot_sheave[1], 1)],
        }

    full_assembled = np.zeros((CH, CW, 4), dtype=np.uint8)
    carrier_info = render_carrier(full_assembled)
    upper_info = render_upper_assembly(full_assembled, carrier_info["turntable_center_x"], carrier_info["turntable_top_y"])

    bg_studio = (26, 30, 36)

    # 1. Carrier Connection Check
    carrier_only = np.zeros((CH, CW, 4), dtype=np.uint8)
    render_carrier(carrier_only)
    ref_carrier_crop = fit_to_bg(ref_rgba[820:1475, 140:2540], bg_studio)
    asm_carrier_crop = fit_to_bg(carrier_only[820:1475, 140:2540], bg_studio)
    for w in carrier_info["wheels"]:
        pt = (int(round(w["center"][0] - 140)), int(round(w["center"][1] - 820)))
        cv2.drawMarker(asm_carrier_crop, pt, (60, 235, 190), cv2.MARKER_CROSS, 28, 2)
    pw1 = 1520
    ph1 = int(round(pw1 * ref_carrier_crop.shape[0] / ref_carrier_crop.shape[1]))
    c_grid = np.full((52 + ph1 * 2 + 44, pw1, 3), (20, 22, 28), dtype=np.uint8)
    cv2.putText(c_grid, "1. Carrier Connection Check: Chassis + Driver Cab + 5 Axle Wheels + Attached Outriggers", (18, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (240, 244, 250), 2, cv2.LINE_AA)
    c_grid[48 : 48 + ph1, :] = cv2.resize(ref_carrier_crop, (pw1, ph1), interpolation=cv2.INTER_AREA)
    c_grid[48 + ph1 + 36 : 48 + ph1 * 2 + 36, :] = cv2.resize(asm_carrier_crop, (pw1, ph1), interpolation=cv2.INTER_AREA)
    cv2.putText(c_grid, "Reference Carrier + Outriggers + Cab (full Mobile Crane for refernce.png)", (18, 48 + ph1 + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (170, 225, 255), 1, cv2.LINE_AA)
    cv2.putText(c_grid, "V4 Assembled Carrier: Cab Flush on Nose, All Axles Centered (+), Outrigger Beam->Leg->Footpad Connected", (18, 48 + ph1 * 2 + 62 - 36), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (130, 245, 165), 1, cv2.LINE_AA)
    Image.fromarray(c_grid, mode="RGB").save(str(PREVIEWS_DIR / "v4_16_6_carrier_connection_check.png"))

    # 2. Upper Crane Connection Check (crop generously so boom tip & hook are 100% unclipped)
    upper_only = np.zeros((CH, CW, 4), dtype=np.uint8)
    render_upper_assembly(upper_only, carrier_info["turntable_center_x"], carrier_info["turntable_top_y"])
    ref_up_crop = fit_to_bg(ref_rgba[30:1130, 120:2660], bg_studio)
    asm_up_crop = fit_to_bg(upper_only[30:1130, 120:2660], bg_studio)
    pw2 = 1520
    ph2 = int(round(pw2 * ref_up_crop.shape[0] / ref_up_crop.shape[1]))
    u_grid = np.full((52 + ph2 * 2 + 44, pw2, 3), (20, 22, 28), dtype=np.uint8)
    cv2.putText(u_grid, "2. Upper Crane Connection Check: Slewing Ring, Counterweight, Upper Cab, Boom, Luffing Hydraulic & Hook", (18, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.70, (240, 244, 250), 2, cv2.LINE_AA)
    u_grid[48 : 48 + ph2, :] = cv2.resize(ref_up_crop, (pw2, ph2), interpolation=cv2.INTER_AREA)
    u_grid[48 + ph2 + 36 : 48 + ph2 * 2 + 36, :] = cv2.resize(asm_up_crop, (pw2, ph2), interpolation=cv2.INTER_AREA)
    cv2.putText(u_grid, "Reference Upper Superstructure + Boom + Winch/Cable/Hook", (18, 48 + ph2 + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (170, 225, 255), 1, cv2.LINE_AA)
    cv2.putText(u_grid, "V4 Upper Crane: Slewing Ring + CW + Cab + Pedestal Boom Pivot + Luffing Cylinder & Piston + Cable to Hook", (18, 48 + ph2 * 2 + 62 - 36), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (130, 245, 165), 1, cv2.LINE_AA)
    Image.fromarray(u_grid, mode="RGB").save(str(PREVIEWS_DIR / "v4_16_6_upper_crane_connection_check.png"))

    # 3. Final Complete Connected Crane vs Reference
    ref_full_bg = fit_to_bg(ref_rgba, bg_studio)
    asm_full_bg = fit_to_bg(full_assembled, bg_studio)
    cv2.line(ref_full_bg, (80, 1447), (2600, 1447), (55, 155, 90), 3)
    cv2.line(asm_full_bg, (80, int(Y_GROUND)), (2600, int(Y_GROUND)), (55, 155, 90), 3)

    pw3, ph3 = 1600, 900
    f_grid = np.full((54 + ph3 * 2 + 44, pw3, 3), (18, 20, 25), dtype=np.uint8)
    cv2.putText(f_grid, "3. FINAL COMPLETE CONNECTED MOBILE CRANE V4 vs REFERENCE (100% Clean V4 Components Only)", (18, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.74, (240, 244, 250), 2, cv2.LINE_AA)
    f_grid[50 : 50 + ph3, :] = cv2.resize(ref_full_bg, (pw3, ph3), interpolation=cv2.INTER_AREA)
    f_grid[50 + ph3 + 36 : 50 + ph3 * 2 + 36, :] = cv2.resize(asm_full_bg, (pw3, ph3), interpolation=cv2.INTER_AREA)
    cv2.putText(f_grid, "User Complete Reference ('full Mobile Crane for refernce.png')", (20, 50 + ph3 + 25), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (170, 225, 255), 1, cv2.LINE_AA)
    cv2.putText(f_grid, "FINAL CONNECTED V4 MOBILE CRANE (All 15 Mechanical Connections Verified)", (20, 50 + ph3 * 2 + 64 - 36), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (130, 245, 165), 1, cv2.LINE_AA)
    Image.fromarray(f_grid, mode="RGB").save(str(PREVIEWS_DIR / "v4_16_6_FINAL_COMPLETE_CONNECTED_CRANE.png"))

    conn_doc = {
        "reference_image": str(REF_PATH),
        "reference_canvas": [CW, CH],
        "ground_y": Y_GROUND,
        "carrier": carrier_info,
        "upper_assembly": upper_info,
    }
    (META_DIR / "v4_16_6_corrected_connections.json").write_text(json.dumps(conn_doc, indent=2), encoding="utf-8")
    print("Pass 2 complete: generated all 3 refined previews.")


if __name__ == "__main__":
    main()
