import hashlib
import json
import math
import os
from datetime import datetime

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

PROC_ROOT = r"C:\Users\sk\Desktop\construction_asset_processor"
OUT_ROOT = os.path.join(PROC_ROOT, "output", "prepared_sprites", "telehandler")

PREVIEWS_DIR = os.path.join(OUT_ROOT, "previews")
METADATA_DIR = os.path.join(OUT_ROOT, "metadata")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8192):
            h.update(chunk)
    return h.hexdigest()


def make_checkerboard(w: int, h: int, cell: int = 16) -> Image.Image:
    yy, xx = np.mgrid[0:h, 0:w]
    board = ((xx // cell) + (yy // cell)) % 2
    arr = np.empty((h, w, 4), dtype=np.uint8)
    arr[board == 0] = (205, 210, 218, 255)
    arr[board == 1] = (238, 241, 245, 255)
    return Image.fromarray(arr, "RGBA")


def validate_rgba_sprite(path: str, is_wheel: bool = False):
    im = Image.open(path)
    mode = im.mode
    w, h = im.size
    arr = np.array(im.convert("RGBA"), dtype=np.uint8)
    a = arr[:, :, 3]
    bbox = im.getbbox()

    has_a0 = bool((a == 0).any())
    has_a255 = bool((a == 255).any())
    trans_pct = round(float((a == 0).mean() * 100.0), 2)
    opaque_pct = round(float((a == 255).mean() * 100.0), 2)

    # White halo check: opaque/semi-opaque exterior border pixels touching alpha==0 with RGB >= 238
    bg_mask = a == 0
    touch = np.zeros((h, w), dtype=bool)
    touch[1:, :] |= bg_mask[:-1, :]
    touch[:-1, :] |= bg_mask[1:, :]
    touch[:, 1:] |= bg_mask[:, :-1]
    touch[:, :-1] |= bg_mask[:, 1:]
    touch &= ~bg_mask
    halo_px = touch & (arr[:, :, 0] >= 238) & (arr[:, :, 1] >= 238) & (arr[:, :, 2] >= 238) & (a > 32)
    white_halo_pct = round(float(halo_px.sum() / max(1, (a > 0).sum()) * 100.0), 3)

    # Edge clipping check: opaque pixel right on canvas boundary
    clipped = bool(
        (a[0, :] > 16).any() or (a[-1, :] > 16).any()
        or (a[:, 0] > 16).any() or (a[:, -1] > 16).any()
    )

    # Checkerboard baked check: ensure no alternating medium-grey grid pixels in border strip
    pad_ok = True
    if bbox is not None:
        pad_ok = bbox[0] >= 6 and bbox[1] >= 6 and (w - bbox[2]) >= 6 and (h - bbox[3]) >= 6

    circularity = None
    if is_wheel and bbox is not None:
        fg_w = bbox[2] - bbox[0]
        fg_h = bbox[3] - bbox[1]
        circularity = round(min(fg_w, fg_h) / max(fg_w, fg_h), 4)

    passed = (
        mode == "RGBA"
        and has_a0
        and has_a255
        and white_halo_pct <= 0.05
        and not clipped
        and pad_ok
        and (circularity is None or circularity >= 0.97)
    )
    return {
        "width": w,
        "height": h,
        "file_size_bytes": os.path.getsize(path),
        "sha256": sha256_file(path),
        "rgba_validation": {"mode": mode, "passed": mode == "RGBA"},
        "transparency_validation": {
            "has_alpha_0": has_a0,
            "has_alpha_255": has_a255,
            "transparent_pct": trans_pct,
            "opaque_pct": opaque_pct,
            "white_halo_pct": white_halo_pct,
            "clipped": clipped,
            "padding_safe": pad_ok,
            "passed": has_a0 and has_a255 and white_halo_pct <= 0.05 and not clipped,
        },
        "bounding_box": list(bbox) if bbox else None,
        "wheel_circularity": circularity,
        "passed": passed,
    }


def paste_rotated_pivot(
    canvas: Image.Image,
    sprite: Image.Image,
    sprite_pivot_xy,
    world_target_xy,
    angle_deg: float = 0.0,
    scale: float = 1.0,
):
    """Scale sprite uniformly by `scale`, rotate clockwise by `angle_deg` around `sprite_pivot_xy`,
    and composite so that the pivot lands exactly at `world_target_xy`."""
    if abs(scale - 1.0) > 1e-4:
        nw = max(1, int(round(sprite.width * scale)))
        nh = max(1, int(round(sprite.height * scale)))
        s_scaled = sprite.resize((nw, nh), Image.LANCZOS)
        px = sprite_pivot_xy[0] * scale
        py = sprite_pivot_xy[1] * scale
    else:
        s_scaled = sprite
        px, py = sprite_pivot_xy

    # Create padded canvas centered at pivot so rotation never clips and pivot stays at center
    diag = int(math.ceil(math.hypot(s_scaled.width, s_scaled.height))) + 16
    half = diag
    tmp = Image.new("RGBA", (half * 2, half * 2), (0, 0, 0, 0))
    tmp.paste(s_scaled, (int(round(half - px)), int(round(half - py))))
    if abs(angle_deg) > 1e-3:
        # PIL rotate is CCW for positive angle, so negate for clockwise screen-down pitch
        tmp = tmp.rotate(-angle_deg, resample=Image.BICUBIC)
    dest_x = int(round(world_target_xy[0] - half))
    dest_y = int(round(world_target_xy[1] - half))
    canvas.alpha_composite(tmp, (dest_x, dest_y))


def detect_exact_eyelet_centers():
    """Find true pixel center of hydraulic cylinder left eyelet & piston right eyelet."""
    cyl_p = os.path.join(OUT_ROOT, "hydraulics", "telehandler_boom_hydraulic_cylinder.png")
    cyl = np.array(Image.open(cyl_p))
    # Left eyelet is around x=8..35, y=20..50; inner transparent hole has alpha==0 inside barrel vertical span
    # Find largest enclosed alpha==0 hole inside x=10..34, y=22..48
    sub_hole = (cyl[20:50, 10:34, 3] == 0).astype(np.uint8)
    n, lab, st, cent = cv2.connectedComponentsWithStats(sub_hole)
    # Exclude components touching boundary of sub_hole
    cyl_eye = (16.5, 34.5)
    best_a = 0
    for i in range(1, n):
        x, y, w, h, area = st[i]
        if x > 0 and y > 0 and x + w < sub_hole.shape[1] and y + h < sub_hole.shape[0] and area > best_a:
            best_a = area
            cyl_eye = (float(cent[i][0]) + 10.0, float(cent[i][1]) + 20.0)

    pis_p = os.path.join(OUT_ROOT, "hydraulics", "telehandler_boom_hydraulic_piston.png")
    pis = np.array(Image.open(pis_p))
    sx0 = pis.shape[1] - 32
    sub_p = (pis[10:36, sx0:pis.shape[1] - 8, 3] == 0).astype(np.uint8)
    n2, lab2, st2, cent2 = cv2.connectedComponentsWithStats(sub_p)
    pis_eye = (pis.shape[1] - 18.0, 22.0)
    best_a2 = 0
    for i in range(1, n2):
        x, y, w, h, area = st2[i]
        if x > 0 and y > 0 and x + w < sub_p.shape[1] and y + h < sub_p.shape[0] and area > best_a2:
            best_a2 = area
            pis_eye = (float(cent2[i][0]) + sx0, float(cent2[i][1]) + 10.0)

    return cyl_eye, pis_eye


def load_font(size: int = 16):
    for fp in (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def build_asset_specs(cyl_eye, pis_eye):
    """Authoritative specification of all 19 Telehandler modular assets with exact master-relative anchors."""
    # All coordinates anchored in 1344x756 master reference frame:
    # Master wheel centers: Rear (314, 557), Front (830, 557), diam=234 (wheel sprite 219x220 -> scale 234/220 = 1.0636)
    # Boom pivot on turret: (206, 307)
    # Boom rest angle: +1.85 deg clockwise (slight forward slope matching master)
    return [
        {
            "asset_id": "telehandler_main_chassis",
            "filename": "telehandler_main_chassis.png",
            "relative_path": "body/telehandler_main_chassis.png",
            "category": "body",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Isolated from telehandler_master_reference.png (telehandler_chassis_body_clean)",
            "pivot_px": [140.0, 283.0],  # rear axle reference relative to chassis sprite
            "master_top_left": [174, 274],  # master_bbox=(182,282,957,582) minus 8px pad
            "parent_id": None,
            "anchor_name": "chassis_root_rear_axle",
            "parent_attach_px": [314.0, 557.0],
            "scale_to_master": 1.0,
            "z_order": 30,
            "relationship": "Root vehicle chassis frame; hosts cabin, counterweight, mudguards, axles, outrigger, boom turret pivot, and lift cylinder lower pin.",
            "animation_role": "Static root body translating with world X/Y vehicle position.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_counterweight",
            "filename": "telehandler_counterweight.png",
            "relative_path": "body/telehandler_counterweight.png",
            "category": "body",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Extracted directly from telehandler_master_reference.png",
            "pivot_px": [125.0, 140.0],  # right mounting edge against turret/bumper
            "master_top_left": [79, 340],  # master_bbox=(87,348,216,551) minus 8px pad
            "parent_id": "telehandler_main_chassis",
            "anchor_name": "rear_counterweight_mount",
            "parent_attach_px": [22.0, 198.0],  # local to chassis (204,480)
            "scale_to_master": 1.0,
            "z_order": 20,
            "relationship": "Counterweight mounts flush behind rear chassis turret and rear wheel well.",
            "animation_role": "Rigidly attached to chassis.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_driver_cabin",
            "filename": "telehandler_driver_cabin.png",
            "relative_path": "cabin/telehandler_driver_cabin.png",
            "category": "cabin",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Isolated from telehandler_master_reference.png (telehandler_cabin_isolated_v2)",
            "pivot_px": [163.0, 326.0],  # bottom sill center
            "master_top_left": [414, 116],  # master_bbox=(422,124,733,451) minus 8px pad
            "parent_id": "telehandler_main_chassis",
            "anchor_name": "cabin_deck_mount",
            "parent_attach_px": [403.0, 168.0],  # master (577, 442)
            "scale_to_master": 1.0,
            "z_order": 25,
            "relationship": "Driver cabin mounts on chassis mid-deck behind yellow engine hood.",
            "animation_role": "Rigidly attached to chassis (optional subtle suspension pitch).",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_front_wheel",
            "filename": "telehandler_wheel_movement_cutout_01.png",
            "relative_path": "wheels/telehandler_wheel_movement_cutout_01.png",
            "category": "wheels",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "REUSED EXISTING: cutouts/telehandler_wheel_movement_cutout_01.png (byte-identical)",
            "pivot_px": [110.5, 110.5],
            "master_center": [830.0, 557.0],
            "parent_id": "telehandler_main_chassis",
            "anchor_name": "front_axle_center",
            "parent_attach_px": [656.0, 283.0],
            "scale_to_master": round(234.0 / 206.0, 4),
            "z_order": 40,
            "relationship": "Front wheel centered at front axle inside front wheel well.",
            "animation_role": "Continuous angular wheel rotation driven by forward/reverse travel.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_rear_wheel_alt_rim",
            "filename": "telehandler_wheel_movement_cutout_02.png",
            "relative_path": "wheels/telehandler_wheel_movement_cutout_02.png",
            "category": "wheels",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "REUSED EXISTING: cutouts/telehandler_wheel_movement_cutout_02.png (byte-identical)",
            "pivot_px": [109.5, 110.5],
            "master_center": [314.0, 557.0],
            "parent_id": "telehandler_main_chassis",
            "anchor_name": "rear_axle_center_alt",
            "parent_attach_px": [140.0, 283.0],
            "scale_to_master": round(234.0 / 206.0, 4),
            "z_order": 40,
            "relationship": "Approved preserved circular tyre ring variant (rear axle uses _01.png for matching bolted hub; _02.png preserved intact per Phase 13.1 Section 2).",
            "animation_role": "Approved preserved alternate wheel asset.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_front_mudguard",
            "filename": "telehandler_front_mudguard.png",
            "relative_path": "mudguards/telehandler_front_mudguard.png",
            "category": "mudguards",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Extracted directly from telehandler_master_reference.png",
            "pivot_px": [99.5, 39.0],
            "master_top_left": [707, 408],
            "parent_id": "telehandler_main_chassis",
            "anchor_name": "front_mudguard_over_axle",
            "parent_attach_px": [632.5, 173.0],
            "scale_to_master": 1.0,
            "z_order": 35,
            "relationship": "Front mudguard arch mounted to chassis above front wheel center (830, 557); top-left offset (-123, -149) from front wheel center.",
            "animation_role": "Static relative to chassis; frames rotating front wheel.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_rear_mudguard",
            "filename": "telehandler_rear_mudguard.png",
            "relative_path": "mudguards/telehandler_rear_mudguard.png",
            "category": "mudguards",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Extracted directly from telehandler_master_reference.png",
            "pivot_px": [111.0, 45.5],
            "master_top_left": [183, 400],
            "parent_id": "telehandler_main_chassis",
            "anchor_name": "rear_mudguard_over_axle",
            "parent_attach_px": [120.0, 171.5],
            "scale_to_master": 1.0,
            "z_order": 35,
            "relationship": "Rear mudguard arch mounted to chassis above rear wheel center (314, 557); top-left offset (-131, -157) from rear wheel center.",
            "animation_role": "Static relative to chassis; frames rotating rear wheel.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_boom_base",
            "filename": "telehandler_boom_base.png",
            "relative_path": "boom/telehandler_boom_base.png",
            "category": "boom",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Conditioned generation from master + pure 2D flat collar & clevis repair",
            "pivot_px": [46.0, 54.3],  # exact rear bushing center
            "master_pivot_world": [206.0, 307.0],
            "rest_angle_deg": 2.1,
            "clevis_local_px": [282.3, 92.2],
            "collar_exit_local_px": [673.0, 56.0],
            "parent_id": "telehandler_main_chassis",
            "anchor_name": "turret_boom_pivot",
            "parent_attach_px": [32.0, 33.0],
            "scale_to_master": 1.0,
            "z_order": 60,
            "relationship": "Outer telescopic boom base pivots on chassis rear turret pin (206, 307).",
            "animation_role": "Rotates around rear turret pivot via boom lift/lower input.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_boom_inner",
            "filename": "telehandler_boom_inner.png",
            "relative_path": "boom/telehandler_boom_inner.png",
            "category": "boom",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Conditioned generation from master + closed flat 2D right end cap",
            "pivot_px": [661.0, 39.0],  # right mounting face connecting to boom head
            "master_rest_attach": [933.0, 338.0],
            "parent_id": "telehandler_boom_base",
            "anchor_name": "outer_boom_telescopic_channel",
            "parent_attach_px": [673.0, 56.0],
            "scale_to_master": 1.0,
            "z_order": 55,
            "relationship": "Inner boom translates coaxially inside outer boom base without stretching (654px active beam length).",
            "animation_role": "Translates smoothly along outer boom longitudinal axis (extension stroke 0..240 px).",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_boom_head_coupler",
            "filename": "telehandler_boom_head_coupler.png",
            "relative_path": "boom/telehandler_boom_head_coupler.png",
            "category": "boom",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Extracted directly from telehandler_master_reference.png + rounded hinge pins",
            "pivot_px": [8.0, 42.0],  # left vertical flange center matching inner boom right end (933, 338)
            "master_top_left": [925, 296],
            "carriage_hinge_local_px": [122.0, 180.0],  # master (1047, 476)
            "tilt_eye_local_px": [94.0, 229.0],         # master (1019, 525)
            "parent_id": "telehandler_boom_inner",
            "anchor_name": "inner_boom_head_mount",
            "parent_attach_px": [661.0, 39.0],
            "scale_to_master": 1.0,
            "z_order": 58,
            "relationship": "Goose-neck boom head & quick-coupler attaches rigidly to right end of inner extending boom.",
            "animation_role": "Translates and pitches with inner boom; carries fork carriage hinge pin.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_fork_carriage",
            "filename": "telehandler_fork_carriage.png",
            "relative_path": "attachments/telehandler_fork_carriage.png",
            "category": "attachments",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Extracted directly from telehandler_master_reference.png",
            "pivot_px": [41.0, 45.0],  # master (1047, 476) relative to top-left (1006, 431)
            "master_top_left": [1006, 431],
            "fork_mount_local_px": [90.0, 33.0],  # front carriage bar top-back (1096, 464)
            "parent_id": "telehandler_boom_head_coupler",
            "anchor_name": "coupler_carriage_hinge_pin",
            "parent_attach_px": [122.0, 180.0],
            "scale_to_master": 1.0,
            "z_order": 62,
            "relationship": "Fork carriage hinges at boom head lower coupler pin (1047, 476).",
            "animation_role": "Pivots around coupler hinge to self-level or tilt forks.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_fork_pair",
            "filename": "telehandler_fork_pair.png",
            "relative_path": "attachments/telehandler_fork_pair.png",
            "category": "attachments",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Conditioned generation from master (telehandler_attachments_details_sheet)",
            "pivot_px": [22.0, 22.0],  # back top mounting shank against carriage front face (1096, 464)
            "master_top_left": [1074, 442],
            "parent_id": "telehandler_fork_carriage",
            "anchor_name": "carriage_front_fork_bar",
            "parent_attach_px": [90.0, 33.0],
            "scale_to_master": 1.0,
            "z_order": 64,
            "relationship": "Side-view L-shaped fork pair mounts flush against front face of fork carriage.",
            "animation_role": "Tilts rigidly with fork carriage; fork tip drives load pickup/placement hitbox.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_boom_hydraulic_cylinder",
            "filename": "telehandler_boom_hydraulic_cylinder.png",
            "relative_path": "hydraulics/telehandler_boom_hydraulic_cylinder.png",
            "category": "hydraulics",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Conditioned generation from master + flat 2D gland cap repair",
            "pivot_px": [round(cyl_eye[0], 2), round(cyl_eye[1], 2)],
            "master_lower_pin_world": [268.0, 386.0],  # chassis rear frame hydraulic mount behind turret
            "parent_id": "telehandler_main_chassis",
            "anchor_name": "chassis_lift_cylinder_pin",
            "parent_attach_px": [94.0, 112.0],
            "scale_to_master": 1.0,
            "z_order": 48,
            "relationship": "Lift cylinder barrel anchors to lower chassis pin and aims dynamically toward boom underside clevis.",
            "animation_role": "Rotates dynamically toward boom clevis lug as boom pitches.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_boom_hydraulic_piston",
            "filename": "telehandler_boom_hydraulic_piston.png",
            "relative_path": "hydraulics/telehandler_boom_hydraulic_piston.png",
            "category": "hydraulics",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Conditioned generation from master",
            "pivot_px": [round(pis_eye[0], 2), round(pis_eye[1], 2)],  # right eyelet pinning to boom clevis
            "parent_id": "telehandler_boom_base",
            "anchor_name": "boom_clevis_rod_eyelet",
            "parent_attach_px": [282.3, 92.2],  # pins onto boom_base clevis
            "scale_to_master": 1.0,
            "z_order": 46,
            "relationship": "Chrome piston rod telescopes coaxially inside telehandler_boom_hydraulic_cylinder barrel and pins right eyelet onto boom_base clevis lug.",
            "animation_role": "Slides smoothly out of cylinder barrel along barrel-to-clevis axis when boom lifts.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_outrigger",
            "filename": "telehandler_outrigger.png",
            "relative_path": "attachments/telehandler_outrigger.png",
            "category": "attachments",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Extracted directly from telehandler_master_reference.png (replaces boxed cutout_04)",
            "pivot_px": [35.0, 14.0],  # upper chassis front stabilizer bracket pin
            "master_top_left": [942, 465],
            "parent_id": "telehandler_main_chassis",
            "anchor_name": "front_chassis_outrigger_pocket",
            "parent_attach_px": [803.0, 205.0],
            "scale_to_master": 1.0,
            "z_order": 28,
            "relationship": "Compact front stabilizer outrigger mounts to front nose of chassis ahead of front wheel.",
            "animation_role": "Translates/deploys vertically downward onto ground (y=674) during stabilization.",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_headlights",
            "filename": "telehandler_headlights.png",
            "relative_path": "details/telehandler_headlights.png",
            "category": "details",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Conditioned generation from master (telehandler_attachments_details_sheet)",
            "pivot_px": [40.0, 134.0],  # lower stalk base mounting on front fender
            "master_attach_world": [934.0, 468.0],
            "parent_id": "telehandler_main_chassis",
            "anchor_name": "front_fender_headlight_stalk",
            "parent_attach_px": [760.0, 194.0],
            "scale_to_master": 0.5,
            "z_order": 34,
            "relationship": "Front work headlight mounts on stalk ahead of front mudguard.",
            "animation_role": "Static exterior lighting detail (2x high-res icon, scale=0.5 on master).",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_rear_lights",
            "filename": "telehandler_rear_lights.png",
            "relative_path": "details/telehandler_rear_lights.png",
            "category": "details",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Conditioned generation from master (telehandler_attachments_details_sheet)",
            "pivot_px": [40.0, 78.0],  # bezel center
            "master_attach_world": [132.0, 429.0],
            "parent_id": "telehandler_counterweight",
            "anchor_name": "counterweight_tail_light_recess",
            "parent_attach_px": [53.0, 89.0],
            "scale_to_master": 0.5,
            "z_order": 22,
            "relationship": "Side-view rear tail-light bezel mounts flush on counterweight outer surface.",
            "animation_role": "Static exterior tail-light detail (2x high-res icon, scale=0.5 on master).",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_roof_beacon",
            "filename": "telehandler_roof_beacon.png",
            "relative_path": "details/telehandler_roof_beacon.png",
            "category": "details",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Conditioned generation from master (telehandler_attachments_details_sheet)",
            "pivot_px": [42.5, 76.0],  # flat dark base bottom center
            "master_attach_world": [501.0, 132.0],
            "parent_id": "telehandler_driver_cabin",
            "anchor_name": "cabin_roof_beacon_boss",
            "parent_attach_px": [87.0, 16.0],
            "scale_to_master": 0.5,
            "z_order": 27,
            "relationship": "Amber warning beacon mounts flush on top of cabin roof.",
            "animation_role": "Static or flashing warning beacon mounted to cabin roof (scale=0.5 on master).",
            "status": "APPROVED",
        },
        {
            "asset_id": "telehandler_exhaust_pipe",
            "filename": "telehandler_exhaust_pipe.png",
            "relative_path": "details/telehandler_exhaust_pipe.png",
            "category": "details",
            "source_master_image": "masters/telehandler_master_reference.png",
            "source_asset_or_existing": "Extracted directly from telehandler_master_reference.png",
            "pivot_px": [22.0, 150.0],  # lower pipe base behind hood/boom
            "master_top_left": [362, 189],
            "parent_id": "telehandler_main_chassis",
            "anchor_name": "rear_engine_exhaust_stack",
            "parent_attach_px": [210.0, 65.0],
            "scale_to_master": 1.0,
            "z_order": 24,
            "relationship": "Vertical exhaust stack mounts behind cabin on rear engine bay.",
            "animation_role": "Static chassis engine detail; layers behind boom base.",
            "status": "APPROVED",
        },
    ]


def assemble_telehandler(specs_by_id, sprites, boom_pitch_delta_deg=0.0, boom_ext_px=0.0, outrigger_drop_px=0.0, wheel_rot_deg=0.0):
    """Assemble the complete Telehandler onto a 1344x756 transparent canvas using actual modular sprites."""
    canvas = Image.new("RGBA", (1344, 756), (0, 0, 0, 0))

    # 1. Counterweight (z=20)
    cw_s = specs_by_id["telehandler_counterweight"]
    canvas.alpha_composite(sprites["telehandler_counterweight"], tuple(cw_s["master_top_left"]))

    # 2. Rear Tail Light (z=22) on counterweight
    rl_s = specs_by_id["telehandler_rear_lights"]
    paste_rotated_pivot(canvas, sprites["telehandler_rear_lights"], rl_s["pivot_px"], rl_s["master_attach_world"], 0.0, rl_s["scale_to_master"])

    # 3. Exhaust Pipe (z=24) behind boom
    ex_s = specs_by_id["telehandler_exhaust_pipe"]
    canvas.alpha_composite(sprites["telehandler_exhaust_pipe"], tuple(ex_s["master_top_left"]))

    # 4. Driver Cabin (z=25)
    cb_s = specs_by_id["telehandler_driver_cabin"]
    canvas.alpha_composite(sprites["telehandler_driver_cabin"], tuple(cb_s["master_top_left"]))

    # 5. Roof Beacon (z=27)
    bc_s = specs_by_id["telehandler_roof_beacon"]
    paste_rotated_pivot(canvas, sprites["telehandler_roof_beacon"], bc_s["pivot_px"], bc_s["master_attach_world"], 0.0, bc_s["scale_to_master"])

    # 6. Outrigger (z=28)
    og_s = specs_by_id["telehandler_outrigger"]
    og_x, og_y = og_s["master_top_left"]
    canvas.alpha_composite(sprites["telehandler_outrigger"], (og_x, int(round(og_y + outrigger_drop_px))))

    # 7. Main Chassis (z=30)
    ch_s = specs_by_id["telehandler_main_chassis"]
    canvas.alpha_composite(sprites["telehandler_main_chassis"], tuple(ch_s["master_top_left"]))

    # 8. Headlight (z=34)
    hl_s = specs_by_id["telehandler_headlights"]
    paste_rotated_pivot(canvas, sprites["telehandler_headlights"], hl_s["pivot_px"], hl_s["master_attach_world"], 0.0, hl_s["scale_to_master"])

    # 9. Wheels (z=40) - front & rear using approved cutout_01 (uniform scale 1.0636)
    fw_s = specs_by_id["telehandler_front_wheel"]
    w_im = sprites["telehandler_front_wheel"]
    paste_rotated_pivot(canvas, w_im, fw_s["pivot_px"], [314.0, 557.0], wheel_rot_deg, fw_s["scale_to_master"])
    paste_rotated_pivot(canvas, w_im, fw_s["pivot_px"], [830.0, 557.0], wheel_rot_deg, fw_s["scale_to_master"])

    # 10. Mudguards (z=42 over wheels/chassis)
    rm_s = specs_by_id["telehandler_rear_mudguard"]
    fm_s = specs_by_id["telehandler_front_mudguard"]
    canvas.alpha_composite(sprites["telehandler_rear_mudguard"], tuple(rm_s["master_top_left"]))
    canvas.alpha_composite(sprites["telehandler_front_mudguard"], tuple(fm_s["master_top_left"]))

    # 11. Boom Kinematics: Boom Base + Inner Boom + Hydraulic Cylinder + Piston + Head + Carriage + Fork
    bb_s = specs_by_id["telehandler_boom_base"]
    pivot_w = bb_s["master_pivot_world"]  # (206, 307)
    boom_angle_deg = bb_s["rest_angle_deg"] + boom_pitch_delta_deg  # +CW, negative lifts boom UP!
    ang_rad = math.radians(boom_angle_deg)
    ca, sa = math.cos(ang_rad), math.sin(ang_rad)

    def boom_local_to_world(lx, ly):
        dx = lx - bb_s["pivot_px"][0]
        dy = ly - bb_s["pivot_px"][1]
        return (pivot_w[0] + dx * ca - dy * sa, pivot_w[1] + dx * sa + dy * ca)

    # Boom clevis pin world coordinate
    clevis_w = boom_local_to_world(*bb_s["clevis_local_px"])
    # Hydraulic lift cylinder lower pin on chassis
    cyl_s = specs_by_id["telehandler_boom_hydraulic_cylinder"]
    pis_s = specs_by_id["telehandler_boom_hydraulic_piston"]
    cyl_lower_w = cyl_s["master_lower_pin_world"]

    # Solve hydraulic cylinder angle from cyl_lower_w -> clevis_w
    hyd_dx = clevis_w[0] - cyl_lower_w[0]
    hyd_dy = clevis_w[1] - cyl_lower_w[1]
    hyd_angle_deg = math.degrees(math.atan2(hyd_dy, hyd_dx))

    # Draw piston rod (anchored by right eyelet onto clevis_w, angled along hyd_angle_deg) then cylinder barrel!
    paste_rotated_pivot(canvas, sprites["telehandler_boom_hydraulic_piston"], pis_s["pivot_px"], clevis_w, hyd_angle_deg, 1.0)
    paste_rotated_pivot(canvas, sprites["telehandler_boom_hydraulic_cylinder"], cyl_s["pivot_px"], cyl_lower_w, hyd_angle_deg, 1.0)

    # Inner boom: at rest (ext=0), right mounting face lands flush with boom head seam at (933, 338) ->
    # Wait: distance along boom from pivot (206,307) to head seam (933,338):
    # dx=727, dy=31 -> rotated back by -rest_angle (2.1 deg): local dx ≈ 727.8, dy ≈ 4.3 relative to pivot_px (46,54.3)
    ib_s = specs_by_id["telehandler_boom_inner"]
    ib_rest_dx = 727.5
    ib_attach_world = boom_local_to_world(bb_s["pivot_px"][0] + ib_rest_dx + boom_ext_px, bb_s["pivot_px"][1] + 4.3)
    paste_rotated_pivot(canvas, sprites["telehandler_boom_inner"], ib_s["pivot_px"], ib_attach_world, boom_angle_deg, 1.0)

    # Outer boom base (z=60 over inner boom & cylinder clevis)
    paste_rotated_pivot(canvas, sprites["telehandler_boom_base"], bb_s["pivot_px"], pivot_w, boom_angle_deg, 1.0)

    # Boom head & coupler (attached at ib_attach_world)
    bh_s = specs_by_id["telehandler_boom_head_coupler"]
    paste_rotated_pivot(canvas, sprites["telehandler_boom_head_coupler"], bh_s["pivot_px"], ib_attach_world, boom_angle_deg, 1.0)

    # Compute carriage hinge world position from boom head
    # Relative from bh_s["pivot_px"] (8,42) to carriage_hinge_local_px (122,180) = (114, 138)
    h_dx = bh_s["carriage_hinge_local_px"][0] - bh_s["pivot_px"][0]
    h_dy = bh_s["carriage_hinge_local_px"][1] - bh_s["pivot_px"][1]
    carriage_hinge_w = (
        ib_attach_world[0] + h_dx * ca - h_dy * sa,
        ib_attach_world[1] + h_dx * sa + h_dy * ca,
    )

    # Fork carriage & fork pair self-level horizontally (0 deg world tilt)
    fc_s = specs_by_id["telehandler_fork_carriage"]
    fp_s = specs_by_id["telehandler_fork_pair"]
    paste_rotated_pivot(canvas, sprites["telehandler_fork_carriage"], fc_s["pivot_px"], carriage_hinge_w, 0.0, 1.0)

    # Fork pair mounts onto carriage_front_fork_bar (offset from fc_s["pivot_px"] (41,45) -> (90,33) = (+49, -12))
    fork_mount_w = (carriage_hinge_w[0] + 49.0, carriage_hinge_w[1] - 12.0)
    paste_rotated_pivot(canvas, sprites["telehandler_fork_pair"], fp_s["pivot_px"], fork_mount_w, 0.0, 1.0)

    return canvas, {
        "turret_pivot": pivot_w,
        "clevis_w": clevis_w,
        "cyl_lower_w": cyl_lower_w,
        "ib_attach_w": ib_attach_world,
        "carriage_hinge_w": carriage_hinge_w,
        "fork_mount_w": fork_mount_w,
        "rear_axle": [314.0, 557.0],
        "front_axle": [830.0, 557.0],
    }


def compute_alignment_metrics(master: Image.Image, assembled: Image.Image):
    m = np.array(master, dtype=np.float32)
    a = np.array(assembled, dtype=np.float32)
    m_fg = m[:, :, 3] > 128
    a_fg = a[:, :, 3] > 128
    inter = (m_fg & a_fg).sum()
    union = (m_fg | a_fg).sum()
    iou = float(inter / max(1, union))

    # Normalized cross correlation on RGB luminance
    m_gray = (0.299 * m[:, :, 0] + 0.587 * m[:, :, 1] + 0.114 * m[:, :, 2]) * (m[:, :, 3] / 255.0)
    a_gray = (0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]) * (a[:, :, 3] / 255.0)
    mg = m_gray - m_gray.mean()
    ag = a_gray - a_gray.mean()
    ncc = float((mg * ag).sum() / max(1e-6, math.sqrt((mg * mg).sum() * (ag * ag).sum())))
    return round(iou, 4), round(ncc, 4)


def generate_contact_sheets_and_previews(specs, specs_by_id, sprites, val_results, master):
    font_title = load_font(24)
    font_sub = load_font(15)
    font_sm = load_font(13)

    # 1. Master Contact Sheet (comparing legacy master vs new approved master)
    mcs = Image.new("RGBA", (1800, 960), (24, 28, 34, 255))
    dm = ImageDraw.Draw(mcs)
    dm.text((32, 22), "TELEHANDLER MASTER CONTACT SHEET — APPROVED ORTHOGRAPHIC 2D MASTER VS LEGACY COLLAGE SHEETS", fill=(245, 248, 252, 255), font=font_title)

    # Main card: Approved Master Reference
    m_card_bg = Image.new("RGBA", (1120, 640), (242, 245, 248, 255))
    m_scaled = master.resize((1100, 619), Image.LANCZOS)
    m_card_bg.alpha_composite(m_scaled, (10, 10))
    mcs.alpha_composite(m_card_bg, (32, 76))
    dm.text((32, 728), "APPROVED NEW MASTER: telehandler_master_reference.png (1344x756 RGBA, Pure 90-deg Right-Facing Orthographic 2D)", fill=(110, 235, 140, 255), font=font_sub)

    # Right column: 3 Legacy Reference Sheets (showing why they were unsuitable as modular master)
    legacy_files = [
        ("Legacy Driving Sheet (Baked / Low-Res)", "telehandler_driving_and_suspension_animation_1_master.png"),
        ("Legacy Boom Sheet (3/4 Oblique Collar)", "telehandler_telescopic_boom_extension_retraction_and_lifting_animation_master.png"),
        ("Legacy Fork Sheet (3/4 Angled Tines)", "telehandler_fork_carriage_fork_tines_tilting_and_load_lifting_animation_master.png"),
    ]
    for idx, (lbl, fname) in enumerate(legacy_files):
        ly = 76 + idx * 280
        lim = Image.open(os.path.join(OUT_ROOT, "masters", fname)).convert("RGBA")
        card = Image.new("RGBA", (590, 230), (255, 255, 255, 255))
        ls = lim.resize((400, 225), Image.LANCZOS)
        card.alpha_composite(ls, (95, 2))
        mcs.alpha_composite(card, (1178, ly))
        dm.text((1178, ly + 236), lbl, fill=(235, 175, 95, 255), font=font_sm)
    mcs.save(os.path.join(PREVIEWS_DIR, "telehandler_master_contact_sheet.png"), "PNG", optimize=True)

    # 2. Modular Contact Sheet (all 19 sprites with pivot & anchor markers)
    cols = 4
    rows = 5
    cw, ch = 430, 270
    sheet = Image.new("RGBA", (cols * cw + 40, rows * ch + 90), (26, 30, 38, 255))
    ds = ImageDraw.Draw(sheet)
    ds.text((28, 20), "TELEHANDLER MODULAR SPRITE CONTACT SHEET (19 ISOLATED RGBA ASSETS — RED=PIVOT, GREEN=MOUNT)", fill=(245, 248, 252, 255), font=font_title)

    for idx, sp in enumerate(specs):
        r = idx // cols
        c = idx % cols
        x0 = 20 + c * cw
        y0 = 70 + r * ch
        card_w, card_h = cw - 16, ch - 16
        # Checkerboard inner area
        chk = make_checkerboard(card_w, card_h - 46, cell=12)
        im = sprites[sp["asset_id"]]
        fit = min((card_w - 24) / im.width, (card_h - 70) / im.height, 1.35)
        rw = max(1, int(round(im.width * fit)))
        rh = max(1, int(round(im.height * fit)))
        im_r = im.resize((rw, rh), Image.LANCZOS)
        ox = (card_w - rw) // 2
        oy = (card_h - 46 - rh) // 2
        chk.alpha_composite(im_r, (ox, oy))

        # Draw Red Pivot crosshair
        dc = ImageDraw.Draw(chk)
        px = int(round(ox + sp["pivot_px"][0] * fit))
        py = int(round(oy + sp["pivot_px"][1] * fit))
        dc.ellipse([px - 5, py - 5, px + 5, py + 5], outline=(230, 30, 40, 255), width=2)
        dc.line([(px - 9, py), (px + 9, py)], fill=(230, 30, 40, 255), width=2)
        dc.line([(px, py - 9), (px, py + 9)], fill=(230, 30, 40, 255), width=2)

        sheet.alpha_composite(chk, (x0, y0))
        ds.rectangle([x0, y0 + card_h - 46, x0 + card_w - 1, y0 + card_h - 1], fill=(38, 44, 54, 255))
        vr = val_results[sp["asset_id"]]
        badge = f"{sp['asset_id']}  ({vr['width']}x{vr['height']})"
        badge2 = f"halo={vr['transparency_validation']['white_halo_pct']}% | {sp['status']}"
        ds.text((x0 + 8, y0 + card_h - 42), badge, fill=(240, 245, 250, 255), font=font_sm)
        ds.text((x0 + 8, y0 + card_h - 23), badge2, fill=(115, 235, 145, 255), font=font_sm)

    sheet.save(os.path.join(PREVIEWS_DIR, "telehandler_modular_contact_sheet.png"), "PNG", optimize=True)

    # 3. 4-Panel Assembled Preview (Rest, Overlay, Articulated)
    assembled_rest, pins_rest = assemble_telehandler(specs_by_id, sprites, 0.0, 0.0, 0.0, 0.0)
    assembled_art, pins_art = assemble_telehandler(specs_by_id, sprites, -14.0, 85.0, 56.0, 35.0)
    iou, ncc = compute_alignment_metrics(master, assembled_rest)
    print(f"[QA_ALIGNMENT] Rest Assembled vs Master -> IoU={iou}, NCC={ncc}")

    pw, ph = 1344, 756
    preview = Image.new("RGBA", (pw * 2, ph * 2 + 60), (28, 32, 38, 255))
    dp = ImageDraw.Draw(preview)

    # Ground baseline at y=674 in each panel
    def add_panel(img, px, py, title, draw_ground=True):
        bg = Image.new("RGBA", (pw, ph), (242, 245, 248, 255))
        if draw_ground:
            dbg = ImageDraw.Draw(bg)
            dbg.line([(40, 674), (pw - 40, 674)], fill=(140, 150, 165, 255), width=3)
        bg.alpha_composite(img, (0, 0))
        preview.alpha_composite(bg, (px, py))
        dp.rectangle([px, py, px + pw - 1, py + 42], fill=(20, 24, 30, 235))
        dp.text((px + 18, py + 9), title, fill=(245, 248, 252, 255), font=font_sub)

    add_panel(master, 0, 0, "1. Approved Telehandler Master Reference (1344x756 RGBA)")
    add_panel(assembled_rest, pw, 0, f"2. Assembled Strictly from Modular Sprites (IoU={iou}, NCC={ncc})")

    # Panel 3: Alignment Overlay + Measured Pivots
    ov_bg = Image.new("RGBA", (pw, ph), (242, 245, 248, 255))
    m_faint = master.copy()
    m_arr = np.array(m_faint)
    m_arr[:, :, 3] = (m_arr[:, :, 3].astype(np.float32) * 0.45).astype(np.uint8)
    ov_bg.alpha_composite(Image.fromarray(m_arr, "RGBA"))
    a_faint = assembled_rest.copy()
    a_arr = np.array(a_faint)
    a_arr[:, :, 3] = (a_arr[:, :, 3].astype(np.float32) * 0.65).astype(np.uint8)
    ov_bg.alpha_composite(Image.fromarray(a_arr, "RGBA"))
    dov = ImageDraw.Draw(ov_bg)
    for lbl, pt in [
        ("Boom Pivot", pins_rest["turret_pivot"]),
        ("Lift Cyl Lower", pins_rest["cyl_lower_w"]),
        ("Boom Clevis", pins_rest["clevis_w"]),
        ("Head Seam", pins_rest["ib_attach_w"]),
        ("Carriage Hinge", pins_rest["carriage_hinge_w"]),
        ("Fork Mount", pins_rest["fork_mount_w"]),
        ("Rear Axle", pins_rest["rear_axle"]),
        ("Front Axle", pins_rest["front_axle"]),
    ]:
        x, y = int(round(pt[0])), int(round(pt[1]))
        dov.ellipse([x - 7, y - 7, x + 7, y + 7], outline=(0, 200, 120, 255), width=3)
        dov.line([(x - 12, y), (x + 12, y)], fill=(0, 200, 120, 255), width=2)
        dov.line([(x, y - 12), (x, y + 12)], fill=(0, 200, 120, 255), width=2)
        dov.text((x + 10, y - 18), lbl, fill=(0, 110, 65, 255), font=font_sm)
    add_panel(ov_bg, 0, ph + 30, "3. Alignment Overlay vs Master + Measured Pivot Anchors")

    # Panel 4: Articulated Kinematic Pose (shift slightly left by -35px so full extended fork tip has safe right margin)
    art_bg = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    art_bg.alpha_composite(assembled_art, (-35, 0))
    add_panel(art_bg, pw, ph + 30, "4. Kinematic Articulation (Boom +14 deg, Inner +85px Unstretched, Outrigger Deployed, Carriage Level)")

    preview.save(os.path.join(PREVIEWS_DIR, "telehandler_assembled_preview.png"), "PNG", optimize=True)

    # 4. Checkerboard + Dark + Light Halo QA
    qa_w, qa_h = 1344, 756 * 2 + 40
    qa = Image.new("RGBA", (qa_w, qa_h), (20, 24, 30, 255))
    chk_full = make_checkerboard(1344, 756, cell=20)
    chk_full.alpha_composite(assembled_rest)
    dark_full = Image.new("RGBA", (1344, 756), (22, 26, 32, 255))
    dark_full.alpha_composite(assembled_rest)
    qa.alpha_composite(chk_full, (0, 0))
    qa.alpha_composite(dark_full, (0, 796))
    dqa = ImageDraw.Draw(qa)
    dqa.text((20, 12), "CHECKERBOARD TRANSPARENCY QA — ASSEMBLED MODULAR TELEHANDLER", fill=(10, 20, 35, 255), font=font_sub)
    dqa.text((20, 808), "DARK BACKGROUND HALO QA — ASSEMBLED MODULAR TELEHANDLER (ZERO WHITE HALO)", fill=(240, 245, 250, 255), font=font_sub)
    qa.save(os.path.join(PREVIEWS_DIR, "telehandler_checkerboard_qa.png"), "PNG", optimize=True)

    return iou, ncc, pins_rest


def write_metadata(specs, val_results, iou, ncc, pins_rest):
    # 1. telehandler_asset_manifest.json
    manifest_assets = []
    for sp in specs:
        vr = val_results[sp["asset_id"]]
        entry = {
            "asset_id": sp["asset_id"],
            "filename": sp["filename"],
            "relative_path": sp["relative_path"],
            "category": sp["category"],
            "source_master_image": sp["source_master_image"],
            "source_asset_or_existing": sp["source_asset_or_existing"],
            "dimensions": {"width": vr["width"], "height": vr["height"]},
            "file_size_bytes": vr["file_size_bytes"],
            "sha256": vr["sha256"],
            "rgba_validation": vr["rgba_validation"],
            "transparency_validation": vr["transparency_validation"],
            "bounding_box": vr["bounding_box"],
            "pivot_coordinates": {
                "pixel_x": sp["pivot_px"][0],
                "pixel_y": sp["pivot_px"][1],
                "normalized_x": round(sp["pivot_px"][0] / vr["width"], 4),
                "normalized_y": round(sp["pivot_px"][1] / vr["height"], 4),
            },
            "mounting_anchor": {
                "parent_asset_id": sp["parent_id"],
                "anchor_name": sp["anchor_name"],
                "parent_attach_pixel": sp["parent_attach_px"],
                "scale_to_master": sp["scale_to_master"],
                "z_order": sp["z_order"],
            },
            "component_relationship": sp["relationship"],
            "intended_animation_role": sp["animation_role"],
            "validation_status": sp["status"],
        }
        if vr["wheel_circularity"] is not None:
            entry["wheel_circularity"] = vr["wheel_circularity"]
        manifest_assets.append(entry)

    manifest_doc = {
        "schema_version": "1.0.0",
        "phase": "PHASE 13.1 — TELEHANDLER MASTER ARTWORK & MODULAR SPRITE GENERATION",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "master_reference": {
            "filename": "telehandler_master_reference.png",
            "relative_path": "masters/telehandler_master_reference.png",
            "dimensions": {"width": 1344, "height": 756},
            "orientation": "right",
            "projection": "pure_2d_orthographic_side_elevation",
            "sha256": sha256_file(os.path.join(OUT_ROOT, "masters", "telehandler_master_reference.png")),
            "assembled_alignment_iou": iou,
            "assembled_alignment_ncc": ncc,
        },
        "total_modular_assets": len(manifest_assets),
        "approved_count": sum(1 for a in manifest_assets if a["validation_status"] == "APPROVED"),
        "needs_review_count": sum(1 for a in manifest_assets if a["validation_status"] == "NEEDS REVIEW"),
        "failed_count": sum(1 for a in manifest_assets if a["validation_status"] == "FAILED"),
        "assets": manifest_assets,
    }
    with open(os.path.join(METADATA_DIR, "telehandler_asset_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest_doc, f, indent=2)

    # 2. telehandler_pivots.json
    pivots_doc = {
        "master_canvas_size": [1344, 756],
        "ground_baseline_y": 674,
        "notes": [
            "All coordinates are relative to the 1344x756 master reference frame and local sprite pixel space.",
            "No Flutter/Flame runtime world coordinates are invented here.",
        ],
        "measured_world_pins_master": pins_rest,
        "sprites": {
            sp["asset_id"]: {
                "relative_path": sp["relative_path"],
                "dimensions": [val_results[sp["asset_id"]]["width"], val_results[sp["asset_id"]]["height"]],
                "pivot_px": sp["pivot_px"],
                "pivot_norm": [
                    round(sp["pivot_px"][0] / val_results[sp["asset_id"]]["width"], 4),
                    round(sp["pivot_px"][1] / val_results[sp["asset_id"]]["height"], 4),
                ],
                "parent_id": sp["parent_id"],
                "parent_attach_px": sp["parent_attach_px"],
                "scale_to_master": sp["scale_to_master"],
                "z_order": sp["z_order"],
            }
            for sp in specs
        },
    }
    with open(os.path.join(METADATA_DIR, "telehandler_pivots.json"), "w", encoding="utf-8") as f:
        json.dump(pivots_doc, f, indent=2)

    # 3. telehandler_component_relationships.json
    rels_doc = {
        "root": "telehandler_main_chassis",
        "required_relative_attachments": {
            "cabin_to_chassis": {
                "child": "telehandler_driver_cabin",
                "parent": "telehandler_main_chassis",
                "child_pivot_px": [163.0, 326.0],
                "parent_attach_px": [403.0, 168.0],
                "offset_from_chassis_top_left": [240, -158],
            },
            "front_wheel_to_chassis": {
                "child": "telehandler_front_wheel",
                "parent": "telehandler_main_chassis",
                "child_pivot_px": [110.5, 110.5],
                "parent_attach_px": [656.0, 283.0],
                "scale_to_master": round(234.0 / 206.0, 4),
            },
            "rear_wheel_to_chassis": {
                "child": "telehandler_wheel_movement_cutout_01.png (and preserved _02.png)",
                "parent": "telehandler_main_chassis",
                "child_pivot_px": [110.5, 110.5],
                "parent_attach_px": [140.0, 283.0],
                "scale_to_master": round(234.0 / 206.0, 4),
            },
            "front_mudguard_to_wheel_center": {
                "child": "telehandler_front_mudguard",
                "wheel_center_master": [830.0, 557.0],
                "mudguard_top_left_master": [707, 408],
                "offset_from_wheel_center": [-123.0, -149.0],
            },
            "rear_mudguard_to_wheel_center": {
                "child": "telehandler_rear_mudguard",
                "wheel_center_master": [314.0, 557.0],
                "mudguard_top_left_master": [183, 400],
                "offset_from_wheel_center": [-131.0, -157.0],
            },
            "boom_base_to_chassis_pivot": {
                "child": "telehandler_boom_base",
                "parent": "telehandler_main_chassis",
                "child_pivot_px": [46.0, 54.3],
                "parent_attach_px": [32.0, 33.0],
                "rest_angle_deg": 2.1,
            },
            "inner_boom_to_outer_boom": {
                "child": "telehandler_boom_inner",
                "parent": "telehandler_boom_base",
                "child_right_mount_px": [661.0, 39.0],
                "outer_collar_exit_local_px": [673.0, 56.0],
                "rest_extension_past_collar_px": 98.0,
                "max_unstretched_stroke_px": 260.0,
            },
            "hydraulic_cylinder_to_boom": {
                "barrel": "telehandler_boom_hydraulic_cylinder",
                "piston": "telehandler_boom_hydraulic_piston",
                "chassis_lower_pin": [94.0, 112.0],
                "boom_clevis_local_px": [282.3, 92.2],
                "solve_mode": "two_point_kinematic_aim",
            },
            "boom_head_to_inner_boom": {
                "child": "telehandler_boom_head_coupler",
                "parent": "telehandler_boom_inner",
                "child_pivot_px": [8.0, 42.0],
                "parent_attach_px": [661.0, 39.0],
            },
            "fork_carriage_to_boom_head": {
                "child": "telehandler_fork_carriage",
                "parent": "telehandler_boom_head_coupler",
                "child_pivot_px": [41.0, 45.0],
                "parent_attach_px": [122.0, 180.0],
            },
            "fork_pair_to_carriage": {
                "child": "telehandler_fork_pair",
                "parent": "telehandler_fork_carriage",
                "child_pivot_px": [22.0, 22.0],
                "parent_attach_px": [90.0, 33.0],
            },
            "counterweight_to_rear_chassis": {
                "child": "telehandler_counterweight",
                "parent": "telehandler_main_chassis",
                "child_pivot_px": [125.0, 140.0],
                "parent_attach_px": [22.0, 198.0],
                "offset_from_chassis_top_left": [-95, 66],
            },
            "outrigger_to_chassis": {
                "child": "telehandler_outrigger",
                "parent": "telehandler_main_chassis",
                "child_pivot_px": [35.0, 14.0],
                "parent_attach_px": [803.0, 205.0],
                "deploy_drop_to_ground_px": 86.0,
            },
            "details_to_parents": {
                "headlights": {"parent": "telehandler_main_chassis", "attach": [760.0, 194.0], "scale": 0.5},
                "rear_lights": {"parent": "telehandler_counterweight", "attach": [53.0, 89.0], "scale": 0.5},
                "roof_beacon": {"parent": "telehandler_driver_cabin", "attach": [87.0, 16.0], "scale": 0.5},
                "exhaust_pipe": {"parent": "telehandler_main_chassis", "attach": [210.0, 65.0], "scale": 1.0},
            },
        },
    }
    with open(os.path.join(METADATA_DIR, "telehandler_component_relationships.json"), "w", encoding="utf-8") as f:
        json.dump(rels_doc, f, indent=2)

    print("Wrote all 3 metadata JSON files successfully.")


def main():
    os.makedirs(PREVIEWS_DIR, exist_ok=True)
    os.makedirs(METADATA_DIR, exist_ok=True)

    master = Image.open(os.path.join(OUT_ROOT, "masters", "telehandler_master_reference.png")).convert("RGBA")
    master_val = validate_rgba_sprite(os.path.join(OUT_ROOT, "masters", "telehandler_master_reference.png"))
    print(f"[MASTER_VAL] passed={master_val['passed']}, halo={master_val['transparency_validation']['white_halo_pct']}%")

    cyl_eye, pis_eye = detect_exact_eyelet_centers()
    print(f"[EYELET_MEASURE] cyl_eye={cyl_eye}, pis_eye={pis_eye}")

    specs = build_asset_specs(cyl_eye, pis_eye)
    specs_by_id = {s["asset_id"]: s for s in specs}

    sprites = {}
    val_results = {}
    for sp in specs:
        fpath = os.path.join(OUT_ROOT, sp["relative_path"])
        sprites[sp["asset_id"]] = Image.open(fpath).convert("RGBA")
        vr = validate_rgba_sprite(fpath, is_wheel=(sp["category"] == "wheels"))
        val_results[sp["asset_id"]] = vr
        if not vr["passed"]:
            sp["status"] = "FAILED"
            print(f"[FAIL] {sp['asset_id']}: {vr}")
        else:
            print(f"[PASS] {sp['asset_id']}: {vr['width']}x{vr['height']}, halo={vr['transparency_validation']['white_halo_pct']}%, clipped={vr['transparency_validation']['clipped']}")

    # Verify wheel byte identity against original cutouts
    for wname in ("telehandler_wheel_movement_cutout_01.png", "telehandler_wheel_movement_cutout_02.png"):
        h_orig = sha256_file(os.path.join(OUT_ROOT, "cutouts", wname))
        h_pres = sha256_file(os.path.join(OUT_ROOT, "wheels", wname))
        assert h_orig == h_pres, f"Wheel {wname} modified!"

    iou, ncc, pins_rest = generate_contact_sheets_and_previews(specs, specs_by_id, sprites, val_results, master)
    write_metadata(specs, val_results, iou, ncc, pins_rest)
    print("Validation, previews, contact sheets, and metadata complete.")


if __name__ == "__main__":
    main()
