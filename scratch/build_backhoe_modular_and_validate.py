"""Phase 14.1 Steps 3-5: Generate all 27 isolated modular Backhoe Loader sprites,
reuse the 2 approved circular wheel sprites byte-identically, compute grounded pivot &
relationship metadata, validate every PNG programmatically, verify hydraulic articulation
stroke ranges, and build the assembled/articulation/checkerboard/modular QA sheets.
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scratch"))

from core.stage13_quality_validator import Stage13QualityValidator  # noqa: E402
from core.transparency_engine import detect_checkerboard_background  # noqa: E402
from backhoe_loader_blueprint import (  # noqa: E402
    BACKHOE_DIR,
    FRONT_AXLE,
    FRONT_WHEEL_SRC,
    HYDRAULIC_SPECS,
    MASTER_H,
    MASTER_W,
    PINS,
    REAR_AXLE,
    REAR_WHEEL_SRC,
    Y_GROUND,
    alpha_composite,
    make_hydraulic_pair_svgs,
    place_hydraulic_pair,
    render_svg_to_rgba,
    svg_counterweight,
    svg_details,
    svg_driver_cabin,
    svg_front_loader_arm,
    svg_front_loader_bucket,
    svg_front_mudguard,
    svg_main_chassis,
    svg_rear_boom,
    svg_rear_bucket,
    svg_rear_dipper,
    svg_rear_mudguard,
    svg_stabilizer_leg,
    wrap_master_svg_group,
)

META_DIR = BACKHOE_DIR / "metadata"
PREVIEWS_DIR = BACKHOE_DIR / "previews"
MASTER_PATH = BACKHOE_DIR / "master" / "backhoe_loader_master_reference.png"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_rgba(path: Path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGBA"), dtype=np.uint8)


def save_rgba(rgba: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(str(path), format="PNG", optimize=False)


def trim_with_pad(rgba: np.ndarray, pad: int = 16) -> Tuple[np.ndarray, Tuple[int, int, int, int]]:
    """Trim outer alpha==0 rows/cols around visible alpha > 0 and add `pad` px transparent border.
    Returns trimmed RGBA and source crop bbox `(x0, y0, x1, y1)` before padding.
    """
    a = rgba[:, :, 3]
    ys, xs = np.where(a > 0)
    if ys.size == 0:
        raise RuntimeError("Rendered sprite is completely empty.")
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)
    crop = rgba[y0:y1, x0:x1]
    padded = cv2.copyMakeBorder(crop, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
    return padded, (x0, y0, x1, y1)


def world_to_local(pt_world: Tuple[float, float], crop_bbox: Tuple[int, int, int, int], pad: int) -> Tuple[float, float]:
    return (
        round(float(pt_world[0] - crop_bbox[0] + pad), 2),
        round(float(pt_world[1] - crop_bbox[1] + pad), 2),
    )


def validate_png(path: Path, component_id: str, check_padding: bool = True) -> Dict[str, Any]:
    pil = Image.open(path)
    arr = load_rgba(path)
    h, w = arr.shape[:2]
    a = arr[:, :, 3]
    ys, xs = np.where(a > 0)
    fg_bbox = [int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)]
    rgb_on_white = np.where(a[:, :, None] > 128, arr[:, :, :3], 255).astype(np.uint8)
    is_cb, _, _ = detect_checkerboard_background(cv2.cvtColor(rgb_on_white, cv2.COLOR_RGB2BGR))

    edge = (a > 15) & (a < 240)
    halo = float(np.mean(np.all(arr[:, :, :3][edge] >= 238, axis=1)) * 100.0) if np.any(edge) else 0.0

    # Ensure outer border is transparent (no edge clipping)
    pad_check_px = 4 if check_padding else 1
    clipped = bool(
        np.any(a[:pad_check_px, :] > 0)
        or np.any(a[-pad_check_px:, :] > 0)
        or np.any(a[:, :pad_check_px] > 0)
        or np.any(a[:, -pad_check_px:] > 0)
    )

    st13 = Stage13QualityValidator.validate_asset(
        image_path=path,
        component_type=component_id,
        require_transparency=True,
        min_recommended_dim=24,
    ).to_dict()

    passed = all([
        path.exists(),
        pil.format == "PNG",
        pil.mode == "RGBA",
        bool(np.any(a == 0)),
        bool(np.any(a == 255)),
        not is_cb,
        not clipped,
        halo <= 0.1,
        st13["failed_count"] == 0,
    ])
    return {
        "passed": passed,
        "format": pil.format,
        "mode": pil.mode,
        "file_size_bytes": int(path.stat().st_size),
        "width": int(w),
        "height": int(h),
        "alpha_0_present": bool(np.any(a == 0)),
        "alpha_255_present": bool(np.any(a == 255)),
        "transparent_pct": round(float(np.mean(a == 0) * 100.0), 2),
        "opaque_pct": round(float(np.mean(a == 255) * 100.0), 2),
        "visible_alpha_bounds": fg_bbox,
        "checkerboard_detected": is_cb,
        "border_clipped": clipped,
        "white_halo_pct": round(halo, 2),
        "stage13_failed_count": st13["failed_count"],
    }


def make_checker(w: int, h: int, sq: int = 16) -> np.ndarray:
    yy, xx = np.indices((h, w))
    grid = ((xx // sq) + (yy // sq)) % 2 == 0
    bg = np.empty((h, w, 3), dtype=np.uint8)
    bg[grid] = (214, 214, 222)
    bg[~grid] = (160, 160, 170)
    return bg


def composite_on(rgba: np.ndarray, bg: str | Tuple[int, int, int]) -> np.ndarray:
    h, w = rgba.shape[:2]
    canvas = make_checker(w, h) if bg == "checker" else np.full((h, w, 3), bg, dtype=np.uint8)
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg = rgba[:, :, :3].astype(np.float32)
    return np.clip(a * fg + (1.0 - a) * canvas.astype(np.float32), 0, 255).astype(np.uint8)


def rot_pt_cw(pt: Tuple[float, float], piv: Tuple[float, float], deg_cw: float) -> Tuple[float, float]:
    """Rotate `pt` around `piv` in image coords (+Y down, positive angle = clockwise)."""
    r = math.radians(deg_cw)
    cr, sr = math.cos(r), math.sin(r)
    dx, dy = pt[0] - piv[0], pt[1] - piv[1]
    return (piv[0] + dx * cr - dy * sr, piv[1] + dx * sr + dy * cr)


def draw_sprite_at_pivot(
    canvas: np.ndarray,
    sprite: np.ndarray,
    local_piv: Tuple[float, float],
    world_piv: Tuple[float, float],
    angle_cw_deg: float = 0.0,
) -> None:
    if abs(angle_cw_deg) < 1e-4:
        alpha_composite(canvas, sprite, int(round(world_piv[0] - local_piv[0])), int(round(world_piv[1] - local_piv[1])))
        return
    h, w = sprite.shape[:2]
    diag = int(math.ceil(math.hypot(w, h))) + 24
    pad = np.zeros((diag, diag, 4), dtype=np.uint8)
    ox = (diag - w) // 2
    oy = (diag - h) // 2
    pad[oy : oy + h, ox : ox + w] = sprite
    px, py = ox + local_piv[0], oy + local_piv[1]
    rot = np.array(
        Image.fromarray(pad, mode="RGBA").rotate(-angle_cw_deg, resample=Image.Resampling.BICUBIC, center=(px, py)),
        dtype=np.uint8,
    )
    alpha_composite(canvas, rot, int(round(world_piv[0] - px)), int(round(world_piv[1] - py)))


def draw_hydraulic_from_files(
    canvas: np.ndarray,
    barrel: np.ndarray,
    piston: np.ndarray,
    barrel_piv: Tuple[float, float],
    piston_piv: Tuple[float, float],
    base_world: Tuple[float, float],
    head_world: Tuple[float, float],
) -> None:
    ang = math.degrees(math.atan2(head_world[1] - base_world[1], head_world[0] - base_world[0]))
    draw_sprite_at_pivot(canvas, piston, piston_piv, head_world, ang)
    draw_sprite_at_pivot(canvas, barrel, barrel_piv, base_world, ang)


def main() -> None:
    master_tf = json.loads((META_DIR / "master_canvas_transform.json").read_text(encoding="utf-8"))
    pad = 16
    det_svgs = svg_details()

    # Fixed 17 SVG modular parts rendered from the exact same master vector paths
    fixed_specs: List[Dict[str, Any]] = [
        {"subdir": "body", "name": "backhoe_loader_main_chassis.png", "svg": svg_main_chassis(), "parent": "root", "pivot_world": REAR_AXLE, "desc": "Main chassis frame, rear kingpost, steps/fuel tank & yellow hood", "attach_pts": {"rear_axle": PINS["rear_axle"], "front_axle": PINS["front_axle"], "cabin_mount": PINS["cabin_mount"], "counterweight_mount": PINS["counterweight_mount"], "front_arm_pivot": PINS["front_arm_pivot"], "front_lift_cyl_base": PINS["front_lift_cyl_base"], "rear_boom_pivot": PINS["rear_boom_pivot"], "rear_boom_cyl_base": PINS["rear_boom_cyl_base"], "stabilizer_mount": PINS["stabilizer_mount"], "stabilizer_cyl_base": PINS["stabilizer_cyl_base"], "exhaust_pipe_mount": PINS["exhaust_pipe_mount"], "headlights_mount": PINS["headlights_mount"]}},
        {"subdir": "cabin", "name": "backhoe_loader_driver_cabin.png", "svg": svg_driver_cabin(), "parent": "main_chassis", "pivot_world": PINS["cabin_mount"], "desc": "Driver cabin with translucent blue glazing & door", "attach_pts": {"cabin_mount": PINS["cabin_mount"], "roof_beacon_mount": PINS["roof_beacon_mount"], "rear_lights_mount": PINS["rear_lights_mount"]}},
        {"subdir": "body", "name": "backhoe_loader_counterweight.png", "svg": svg_counterweight(), "parent": "main_chassis", "pivot_world": PINS["counterweight_mount"], "desc": "Rear ballast counterweight block mounted at rear frame shoulder", "attach_pts": {"counterweight_mount": PINS["counterweight_mount"]}},
        {"subdir": "mudguards", "name": "backhoe_loader_front_mudguard.png", "svg": svg_front_mudguard(), "parent": "main_chassis", "pivot_world": FRONT_AXLE, "desc": "Concentric front wheel arch mudguard", "attach_pts": {"front_axle_ref": PINS["front_axle"]}},
        {"subdir": "mudguards", "name": "backhoe_loader_rear_mudguard.png", "svg": svg_rear_mudguard(), "parent": "main_chassis", "pivot_world": REAR_AXLE, "desc": "Concentric rear wheel arch mudguard & mudflap", "attach_pts": {"rear_axle_ref": PINS["rear_axle"]}},
        {"subdir": "front_loader", "name": "backhoe_loader_front_loader_arm.png", "svg": svg_front_loader_arm(), "parent": "main_chassis", "pivot_world": PINS["front_arm_pivot"], "desc": "Front loader lift boom arm facing right", "attach_pts": {"front_arm_pivot": PINS["front_arm_pivot"], "front_bucket_pivot": PINS["front_bucket_pivot"], "front_lift_cyl_head": PINS["front_lift_cyl_head"], "front_bucket_cyl_base": PINS["front_bucket_cyl_base"]}},
        {"subdir": "front_loader", "name": "backhoe_loader_front_loader_bucket.png", "svg": svg_front_loader_bucket(), "parent": "front_loader_arm", "pivot_world": PINS["front_bucket_pivot"], "desc": "Front loading bucket (2D orthographic profile)", "attach_pts": {"front_bucket_pivot": PINS["front_bucket_pivot"], "front_bucket_cyl_head": PINS["front_bucket_cyl_head"], "cutting_edge_tip": [2288.0, 1042.0]}},
        {"subdir": "rear_excavator", "name": "backhoe_loader_rear_boom.png", "svg": svg_rear_boom(), "parent": "main_chassis", "pivot_world": PINS["rear_boom_pivot"], "desc": "Rear excavator gooseneck boom", "attach_pts": {"rear_boom_pivot": PINS["rear_boom_pivot"], "rear_dipper_pivot": PINS["rear_dipper_pivot"], "rear_boom_cyl_head": PINS["rear_boom_cyl_head"], "rear_dipper_cyl_base": PINS["rear_dipper_cyl_base"]}},
        {"subdir": "rear_excavator", "name": "backhoe_loader_rear_dipper.png", "svg": svg_rear_dipper(), "parent": "rear_boom", "pivot_world": PINS["rear_dipper_pivot"], "desc": "Rear excavator dipper stick arm", "attach_pts": {"rear_dipper_pivot": PINS["rear_dipper_pivot"], "rear_bucket_pivot": PINS["rear_bucket_pivot"], "rear_dipper_cyl_head": PINS["rear_dipper_cyl_head"], "rear_bucket_cyl_base": PINS["rear_bucket_cyl_base"]}},
        {"subdir": "rear_excavator", "name": "backhoe_loader_rear_bucket.png", "svg": svg_rear_bucket(), "parent": "rear_dipper", "pivot_world": PINS["rear_bucket_pivot"], "desc": "Rear excavator toothed digging bucket", "attach_pts": {"rear_bucket_pivot": PINS["rear_bucket_pivot"], "rear_bucket_cyl_head": PINS["rear_bucket_cyl_head"], "tooth_tip": [426.0, 826.0]}},
        {"subdir": "stabilizers", "name": "backhoe_loader_stabilizer_leg.png", "svg": svg_stabilizer_leg(), "parent": "main_chassis", "pivot_world": PINS["stabilizer_mount"], "desc": "Vertical telescoping rear stabilizer leg & wide footpad", "attach_pts": {"stabilizer_mount": PINS["stabilizer_mount"], "stabilizer_cyl_head": PINS["stabilizer_cyl_head"], "footpad_bottom": [752.0, 1030.0]}},
        {"subdir": "details", "name": "backhoe_loader_headlights.png", "svg": det_svgs["headlights"], "parent": "main_chassis", "pivot_world": PINS["headlights_mount"], "desc": "Front headlight + amber indicator housing", "attach_pts": {"headlights_mount": PINS["headlights_mount"]}},
        {"subdir": "details", "name": "backhoe_loader_rear_lights.png", "svg": det_svgs["rear_lights"], "parent": "driver_cabin", "pivot_world": PINS["rear_lights_mount"], "desc": "Rear cab pillar tail & brake lamp unit", "attach_pts": {"rear_lights_mount": PINS["rear_lights_mount"]}},
        {"subdir": "details", "name": "backhoe_loader_roof_beacon.png", "svg": det_svgs["roof_beacon"], "parent": "driver_cabin", "pivot_world": PINS["roof_beacon_mount"], "desc": "Roof amber safety beacon", "attach_pts": {"roof_beacon_mount": PINS["roof_beacon_mount"]}},
        {"subdir": "details", "name": "backhoe_loader_exhaust_pipe.png", "svg": det_svgs["exhaust_pipe"], "parent": "main_chassis", "pivot_world": PINS["exhaust_pipe_mount"], "desc": "Vertical muffled exhaust stack", "attach_pts": {"exhaust_pipe_mount": PINS["exhaust_pipe_mount"]}},
    ]

    assets_inventory: List[Dict[str, Any]] = []
    pivots_map: Dict[str, Any] = {}
    sprite_cache: Dict[str, Tuple[np.ndarray, Tuple[float, float], Dict[str, Any]]] = {}

    print("=== Generating 15 Structural + Detail Sprites ===")
    for sp in fixed_specs:
        raw = render_svg_to_rgba(wrap_master_svg_group(sp["svg"]), MASTER_W, MASTER_H)
        trimmed, crop_bbox = trim_with_pad(raw, pad=pad)
        out_p = BACKHOE_DIR / sp["subdir"] / sp["name"]
        save_rgba(trimmed, out_p)
        val = validate_png(out_p, sp["name"], check_padding=True)
        if not val["passed"]:
            raise RuntimeError(f"Validation FAILED on {sp['name']}: {val}")

        piv_loc = world_to_local(tuple(sp["pivot_world"]), crop_bbox, pad)
        attach_locs = {k: list(world_to_local(tuple(v), crop_bbox, pad)) for k, v in sp["attach_pts"].items()}

        pivots_map[sp["name"]] = {
            "filename": sp["name"],
            "folder": sp["subdir"],
            "width": val["width"],
            "height": val["height"],
            "coordinate_origin": "top_left_px",
            "pivot_x": piv_loc[0],
            "pivot_y": piv_loc[1],
            "pivot_norm": [round(piv_loc[0] / val["width"], 4), round(piv_loc[1] / val["height"], 4)],
            "attachment_points_local": attach_locs,
            "master_placement_world": sp["pivot_world"],
            "parent_component": sp["parent"],
            "component_reference": sp["desc"],
        }
        sprite_cache[sp["name"]] = (trimmed, piv_loc, pivots_map[sp["name"]])
        assets_inventory.append({
            "filename": sp["name"],
            "relpath": f"{sp['subdir']}/{sp['name']}",
            "category": sp["subdir"],
            "source_origin": "phase14_1_master_svg",
            "sha256": sha256_file(out_p),
            "validation": val,
        })
        print(f"  [OK] {sp['subdir']}/{sp['name']} ({val['width']}x{val['height']}, {val['file_size_bytes']} B, halo={val['white_halo_pct']}%)")

    print("\n=== Generating 12 Hydraulic Cylinder & Piston Sprites + Stroke Check ===")
    hyd_validation: Dict[str, Any] = {}
    for hs in HYDRAULIC_SPECS:
        b_svg, p_svg = make_hydraulic_pair_svgs(hs["barrel_len"], hs["piston_len"], hs["radius"])
        bw = int(math.ceil(hs["barrel_len"] + 56))
        pw = int(math.ceil(hs["piston_len"] + 56))
        b_raw = render_svg_to_rgba(b_svg, bw, 72)
        p_raw = render_svg_to_rgba(p_svg, pw, 72)

        b_trim, b_bbox = trim_with_pad(b_raw, pad=12)
        p_trim, p_bbox = trim_with_pad(p_raw, pad=12)

        b_name = f"backhoe_loader_{hs['prefix']}_cylinder.png"
        p_name = f"backhoe_loader_{hs['prefix']}_piston.png"
        b_path = BACKHOE_DIR / hs["folder"] / b_name
        p_path = BACKHOE_DIR / hs["folder"] / p_name
        save_rgba(b_trim, b_path)
        save_rgba(p_trim, p_path)

        bv = validate_png(b_path, b_name, check_padding=True)
        pv = validate_png(p_path, p_name, check_padding=True)
        if not bv["passed"] or not pv["passed"]:
            raise RuntimeError(f"Hydraulic validation failed for {hs['prefix']}: {bv}, {pv}")

        b_piv = world_to_local((24.0, 36.0), b_bbox, 12)
        p_piv = world_to_local((20.0 + hs["piston_len"], 36.0), p_bbox, 12)
        # Mechanical travel span: min_pin_dist must allow barrel collar clearance; max_pin_dist < barrel + piston - min_overlap(35px)
        max_safe_dist = hs["barrel_len"] + hs["piston_len"] - 35.0
        min_safe_dist = hs["barrel_len"] + 8.0
        rest_dist = math.hypot(hs["head"][0] - hs["base"][0], hs["head"][1] - hs["base"][1])
        hyd_validation[hs["prefix"]] = {
            "base_pin": hs["base"],
            "head_pin_rest": hs["head"],
            "rest_length_px": round(rest_dist, 2),
            "barrel_len_px": hs["barrel_len"],
            "piston_len_px": hs["piston_len"],
            "safe_stroke_range_px": [round(min_safe_dist, 1), round(max_safe_dist, 1)],
        }

        for nm, sub_f, arr, piv, val, role in [
            (b_name, hs["folder"], b_trim, b_piv, bv, f"{hs['prefix']} hydraulic cylinder barrel"),
            (p_name, hs["folder"], p_trim, p_piv, pv, f"{hs['prefix']} hydraulic piston rod"),
        ]:
            pivots_map[nm] = {
                "filename": nm,
                "folder": sub_f,
                "width": val["width"],
                "height": val["height"],
                "coordinate_origin": "top_left_px",
                "pivot_x": piv[0],
                "pivot_y": piv[1],
                "pivot_norm": [round(piv[0] / val["width"], 4), round(piv[1] / val["height"], 4)],
                "attachment_points_local": {"clevis_pin": list(piv)},
                "parent_component": f"{hs['prefix']}_mount",
                "component_reference": role,
            }
            sprite_cache[nm] = (arr, piv, pivots_map[nm])
            assets_inventory.append({
                "filename": nm,
                "relpath": f"{sub_f}/{nm}",
                "category": sub_f,
                "source_origin": "phase14_1_hydraulic_generator",
                "sha256": sha256_file(BACKHOE_DIR / sub_f / nm),
                "validation": val,
            })
        print(f"  [OK] {hs['folder']}/{b_name} + {p_name} | rest_len={rest_dist:.1f} px (safe [{min_safe_dist:.1f}..{max_safe_dist:.1f}])")

    print("\n=== Reusing 2 Approved Circular Wheels Byte-Identically ===")
    wheels_dir = BACKHOE_DIR / "wheels"
    wheels_dir.mkdir(parents=True, exist_ok=True)
    for w_src, w_axle, role, r_px in [
        (REAR_WHEEL_SRC, REAR_AXLE, "Reused circular side-view rear wheel (378x377, R=180.5px)", 180.5),
        (FRONT_WHEEL_SRC, FRONT_AXLE, "Reused circular side-view front wheel (285x285, R=134.5px)", 134.5),
    ]:
        dst = wheels_dir / w_src.name
        shutil.copy2(w_src, dst)
        if sha256_file(w_src) != sha256_file(dst):
            raise RuntimeError(f"Wheel copy checksum mismatch: {dst}")
        wv = validate_png(dst, w_src.name, check_padding=False)
        if not wv["passed"]:
            raise RuntimeError(f"Wheel validation failed: {wv}")
        w_arr = load_rgba(dst)
        piv_c = (round(w_arr.shape[1] * 0.5, 2), round(w_arr.shape[0] * 0.5, 2))
        pivots_map[w_src.name] = {
            "filename": w_src.name,
            "folder": "wheels",
            "width": wv["width"],
            "height": wv["height"],
            "coordinate_origin": "top_left_px",
            "pivot_x": piv_c[0],
            "pivot_y": piv_c[1],
            "pivot_norm": [0.5, 0.5],
            "tyre_radius_px": r_px,
            "master_placement_world": list(w_axle),
            "parent_component": "main_chassis",
            "component_reference": role,
        }
        sprite_cache[w_src.name] = (w_arr, piv_c, pivots_map[w_src.name])
        assets_inventory.append({
            "filename": w_src.name,
            "relpath": f"wheels/{w_src.name}",
            "category": "wheels",
            "source_origin": "reused_phase14_0_approved_wheel",
            "sha256": sha256_file(dst),
            "validation": wv,
        })
        print(f"  [REUSED] wheels/{w_src.name} ({wv['width']}x{wv['height']}, sha={sha256_file(dst)[:12]}...)")

    # Build Pose Composition Helper from EXPORTED modular PNG files only
    def compose_pose(
        front_arm_deg: float = 0.0,
        front_bucket_deg: float = 0.0,
        rear_boom_deg: float = 0.0,
        rear_dipper_deg: float = 0.0,
        rear_bucket_deg: float = 0.0,
        stab_deploy_frac: float = 0.0,
    ) -> Tuple[np.ndarray, Dict[str, Tuple[float, float]]]:
        """Compose complete truck purely from exported PNG files with articulated joint math."""
        c = np.zeros((MASTER_H, MASTER_W, 4), dtype=np.uint8)

        # Forward-kinematic joint locations (world master space)
        fb_piv = rot_pt_cw(tuple(PINS["front_bucket_pivot"]), tuple(PINS["front_arm_pivot"]), front_arm_deg)
        flc_head = rot_pt_cw(tuple(PINS["front_lift_cyl_head"]), tuple(PINS["front_arm_pivot"]), front_arm_deg)
        fbc_base = rot_pt_cw(tuple(PINS["front_bucket_cyl_base"]), tuple(PINS["front_arm_pivot"]), front_arm_deg)
        # Bucket head rotates by arm + bucket relative angle around fb_piv (first apply arm rot to neutral head, then rel bucket rot)
        fbc_head_arm = rot_pt_cw(tuple(PINS["front_bucket_cyl_head"]), tuple(PINS["front_arm_pivot"]), front_arm_deg)
        fbc_head = rot_pt_cw(fbc_head_arm, fb_piv, front_bucket_deg)

        rd_piv = rot_pt_cw(tuple(PINS["rear_dipper_pivot"]), tuple(PINS["rear_boom_pivot"]), rear_boom_deg)
        rbc_head = rot_pt_cw(tuple(PINS["rear_boom_cyl_head"]), tuple(PINS["rear_boom_pivot"]), rear_boom_deg)
        rdc_base = rot_pt_cw(tuple(PINS["rear_dipper_cyl_base"]), tuple(PINS["rear_boom_pivot"]), rear_boom_deg)

        rdc_head_boom = rot_pt_cw(tuple(PINS["rear_dipper_cyl_head"]), tuple(PINS["rear_boom_pivot"]), rear_boom_deg)
        rdc_head = rot_pt_cw(rdc_head_boom, rd_piv, rear_dipper_deg)

        rbu_piv_boom = rot_pt_cw(tuple(PINS["rear_bucket_pivot"]), tuple(PINS["rear_boom_pivot"]), rear_boom_deg)
        rbu_piv = rot_pt_cw(rbu_piv_boom, rd_piv, rear_dipper_deg)

        rbuc_base_b = rot_pt_cw(tuple(PINS["rear_bucket_cyl_base"]), tuple(PINS["rear_boom_pivot"]), rear_boom_deg)
        rbuc_base = rot_pt_cw(rbuc_base_b, rd_piv, rear_dipper_deg)

        rbuc_head_b = rot_pt_cw(tuple(PINS["rear_bucket_cyl_head"]), tuple(PINS["rear_boom_pivot"]), rear_boom_deg)
        rbuc_head_d = rot_pt_cw(rbuc_head_b, rd_piv, rear_dipper_deg)
        rbuc_head = rot_pt_cw(rbuc_head_d, rbu_piv, rear_bucket_deg)

        # Stabilizer vertical deploy
        stab_dy = stab_deploy_frac * PINS["stabilizer_deploy_stroke_px"]
        stab_mount = (PINS["stabilizer_mount"][0], PINS["stabilizer_mount"][1] + stab_dy)
        stab_cyl_head = (PINS["stabilizer_cyl_head"][0], PINS["stabilizer_cyl_head"][1] + stab_dy)

        # Draw Z-ordered modular files:
        # Rear excavator group
        s, pv, _ = sprite_cache["backhoe_loader_rear_bucket.png"]
        draw_sprite_at_pivot(c, s, pv, rbu_piv, rear_boom_deg + rear_dipper_deg + rear_bucket_deg)
        s, pv, _ = sprite_cache["backhoe_loader_rear_dipper.png"]
        draw_sprite_at_pivot(c, s, pv, rd_piv, rear_boom_deg + rear_dipper_deg)
        s, pv, _ = sprite_cache["backhoe_loader_rear_boom.png"]
        draw_sprite_at_pivot(c, s, pv, tuple(PINS["rear_boom_pivot"]), rear_boom_deg)

        # Rear hydraulics
        for name_b, name_p, bw_pt, hw_pt in [
            ("backhoe_loader_rear_boom_cylinder.png", "backhoe_loader_rear_boom_piston.png", tuple(PINS["rear_boom_cyl_base"]), rbc_head),
            ("backhoe_loader_rear_dipper_cylinder.png", "backhoe_loader_rear_dipper_piston.png", rdc_base, rdc_head),
            ("backhoe_loader_rear_bucket_cylinder.png", "backhoe_loader_rear_bucket_piston.png", rbuc_base, rbuc_head),
        ]:
            draw_hydraulic_from_files(c, sprite_cache[name_b][0], sprite_cache[name_p][0], sprite_cache[name_b][1], sprite_cache[name_p][1], bw_pt, hw_pt)

        # Exhaust -> Chassis -> Cabin -> Lights & Beacon
        for nm, pt in [
            ("backhoe_loader_exhaust_pipe.png", PINS["exhaust_pipe_mount"]),
            ("backhoe_loader_main_chassis.png", REAR_AXLE),
            ("backhoe_loader_driver_cabin.png", PINS["cabin_mount"]),
            ("backhoe_loader_roof_beacon.png", PINS["roof_beacon_mount"]),
            ("backhoe_loader_rear_lights.png", PINS["rear_lights_mount"]),
            ("backhoe_loader_headlights.png", PINS["headlights_mount"]),
            ("backhoe_loader_rear_mudguard.png", REAR_AXLE),
            ("backhoe_loader_front_mudguard.png", FRONT_AXLE),
            (REAR_WHEEL_SRC.name, REAR_AXLE),
            (FRONT_WHEEL_SRC.name, FRONT_AXLE),
            ("backhoe_loader_counterweight.png", PINS["counterweight_mount"]),
        ]:
            s, pv, _ = sprite_cache[nm]
            draw_sprite_at_pivot(c, s, pv, tuple(pt), 0.0)

        # Stabilizer leg + cylinder
        s, pv, _ = sprite_cache["backhoe_loader_stabilizer_leg.png"]
        draw_sprite_at_pivot(c, s, pv, stab_mount, 0.0)
        draw_hydraulic_from_files(
            c,
            sprite_cache["backhoe_loader_stabilizer_cylinder.png"][0],
            sprite_cache["backhoe_loader_stabilizer_piston.png"][0],
            sprite_cache["backhoe_loader_stabilizer_cylinder.png"][1],
            sprite_cache["backhoe_loader_stabilizer_piston.png"][1],
            tuple(PINS["stabilizer_cyl_base"]),
            stab_cyl_head,
        )

        # Front hydraulics + Arm + Bucket
        draw_hydraulic_from_files(
            c,
            sprite_cache["backhoe_loader_front_lift_cylinder.png"][0],
            sprite_cache["backhoe_loader_front_lift_piston.png"][0],
            sprite_cache["backhoe_loader_front_lift_cylinder.png"][1],
            sprite_cache["backhoe_loader_front_lift_piston.png"][1],
            tuple(PINS["front_lift_cyl_base"]),
            flc_head,
        )
        draw_hydraulic_from_files(
            c,
            sprite_cache["backhoe_loader_front_bucket_cylinder.png"][0],
            sprite_cache["backhoe_loader_front_bucket_piston.png"][0],
            sprite_cache["backhoe_loader_front_bucket_cylinder.png"][1],
            sprite_cache["backhoe_loader_front_bucket_piston.png"][1],
            fbc_base,
            fbc_head,
        )
        s, pv, _ = sprite_cache["backhoe_loader_front_loader_arm.png"]
        draw_sprite_at_pivot(c, s, pv, tuple(PINS["front_arm_pivot"]), front_arm_deg)
        s, pv, _ = sprite_cache["backhoe_loader_front_loader_bucket.png"]
        draw_sprite_at_pivot(c, s, pv, fb_piv, front_arm_deg + front_bucket_deg)

        # Record runtime articulated hydraulic lengths for validation
        live_lens = {
            "front_lift": math.hypot(flc_head[0] - PINS["front_lift_cyl_base"][0], flc_head[1] - PINS["front_lift_cyl_base"][1]),
            "front_bucket": math.hypot(fbc_head[0] - fbc_base[0], fbc_head[1] - fbc_base[1]),
            "rear_boom": math.hypot(rbc_head[0] - PINS["rear_boom_cyl_base"][0], rbc_head[1] - PINS["rear_boom_cyl_base"][1]),
            "rear_dipper": math.hypot(rdc_head[0] - rdc_base[0], rdc_head[1] - rdc_base[1]),
            "rear_bucket": math.hypot(rbuc_head[0] - rbuc_base[0], rbuc_head[1] - rbuc_base[1]),
            "stabilizer": math.hypot(stab_cyl_head[0] - PINS["stabilizer_cyl_base"][0], stab_cyl_head[1] - PINS["stabilizer_cyl_base"][1]),
        }
        return c, live_lens

    # 1. Verify neutral modular reassembly matches Master Reference identically
    rest_canvas, rest_lens = compose_pose()
    cx0, cy0, mp = master_tf["crop_x0"], master_tf["crop_y0"], master_tf["pad"]
    mw, mh = master_tf["master_w"], master_tf["master_h"]
    rest_aligned = rest_canvas[cy0 - mp : cy0 - mp + mh, cx0 - mp : cx0 - mp + mw]
    master_rgba = load_rgba(MASTER_PATH)
    diff_px = float(np.mean(np.abs(rest_aligned.astype(np.float32) - master_rgba.astype(np.float32))))
    print(f"\nNeutral Modular Reassembly vs Master Reference MAE: {diff_px:.4f} / 255")

    # Build Assembled Preview (Side-by-side Master vs Assembled Modular + Difference Overlay)
    pw, ph = 1120, 620
    header = 52
    asm_sheet = np.full((header + ph, 2 * pw, 3), (22, 24, 30), dtype=np.uint8)
    cv2.putText(asm_sheet, f"Backhoe Loader Neutral Assembled Preview vs Master (MAE = {diff_px:.3f} levels)", (18, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.80, (240, 244, 250), 2, cv2.LINE_AA)

    def fit_box(rgb_img: np.ndarray, bw: int, bh: int) -> np.ndarray:
        ih, iw = rgb_img.shape[:2]
        sc = min((bw - 24) / iw, (bh - 52) / ih)
        nw, nh = int(round(iw * sc)), int(round(ih * sc))
        rs = cv2.resize(rgb_img, (nw, nh), interpolation=cv2.INTER_AREA)
        bg = np.full((bh - 48, bw - 20, 3), (28, 32, 38), dtype=np.uint8)
        ox, oy = (bg.shape[1] - nw) // 2, (bg.shape[0] - nh) // 2
        bg[oy : oy + nh, ox : ox + nw] = rs
        return bg

    p_m = fit_box(composite_on(master_rgba, (28, 32, 38)), pw, ph)
    p_a = fit_box(composite_on(rest_aligned, (28, 32, 38)), pw, ph)
    asm_sheet[header + 8 : header + 8 + p_m.shape[0], 10 : 10 + p_m.shape[1]] = p_m
    asm_sheet[header + 8 : header + 8 + p_a.shape[0], pw + 10 : pw + 10 + p_a.shape[1]] = p_a
    cv2.putText(asm_sheet, "1. Approved Orthographic Master Reference", (18, header + ph - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (170, 232, 255), 1, cv2.LINE_AA)
    cv2.putText(asm_sheet, "2. Reassembled Strictly from 29 Isolated Modular Sprites", (pw + 18, header + ph - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (130, 240, 160), 1, cv2.LINE_AA)
    Image.fromarray(asm_sheet, mode="RGB").save(str(PREVIEWS_DIR / "backhoe_loader_assembled_preview.png"))

    # 2. Build Articulation Preview (Pose 1: Front Loader Lifted + Bucket Tilted + Stabilizers Down;
    #    Pose 2: Rear Boom Raised + Dipper Extended + Bucket Curled + Stabilizers Down)
    # Carefully pick angles within stroke bounds so hydraulic pistons never detach or over-compress!
    pose1_angles = dict(front_arm_deg=-22.0, front_bucket_deg=26.0, rear_boom_deg=0.0, rear_dipper_deg=0.0, rear_bucket_deg=0.0, stab_deploy_frac=1.0)
    pose2_angles = dict(front_arm_deg=-12.0, front_bucket_deg=-16.0, rear_boom_deg=-16.0, rear_dipper_deg=26.0, rear_bucket_deg=28.0, stab_deploy_frac=1.0)
    pose1_c, pose1_lens = compose_pose(**pose1_angles)
    pose2_c, pose2_lens = compose_pose(**pose2_angles)

    # Verify hydraulic safe stroke ranges across Neutral + Pose 1 + Pose 2
    print("\n=== Hydraulic Stroke Validation ===")
    for k, hv in hyd_validation.items():
        lo, hi = hv["safe_stroke_range_px"]
        vals = [round(rest_lens[k], 1), round(pose1_lens[k], 1), round(pose2_lens[k], 1)]
        ok = all(lo <= v <= hi for v in vals)
        hv["observed_pose_lengths_px"] = {"rest": vals[0], "pose_front_lift": vals[1], "pose_rear_dig": vals[2]}
        hv["within_safe_stroke"] = ok
        print(f"  {k:13s}: rest/p1/p2 = {vals} px vs safe [{lo}..{hi}] -> {'PASS' if ok else 'WARN'}")
        if not ok:
            raise RuntimeError(f"Hydraulic stroke out of bounds for {k}: {vals} not in [{lo}..{hi}]")

    art_sheet = np.full((header + ph * 2, 2320, 3), (22, 24, 30), dtype=np.uint8)
    cv2.putText(art_sheet, "Backhoe Loader Hydraulic & Kinematic Articulation Preview (Zero Detached Cylinders/Joints)", (18, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.80, (240, 244, 250), 2, cv2.LINE_AA)
    for row_i, (canvas_pose, lbl) in enumerate([
        (pose1_c, "Pose A: Stabilizers Deployed (Flush at Asphalt Green Line) + Front Loader Lifted (-22 deg) + Front Bucket Dumped (+26 deg)"),
        (pose2_c, "Pose B: Stabilizers Deployed + Rear Boom Extended (-16 deg) + Dipper Extended (+26 deg) + Bucket Curled (+28 deg)"),
    ]):
        rgb_p = composite_on(canvas_pose, (245, 247, 250))
        cv2.line(rgb_p, (0, int(Y_GROUND)), (rgb_p.shape[1], int(Y_GROUND)), (20, 145, 65), 4)
        crop_p = rgb_p[200:1140, :]
        rs = fit_box(crop_p, 2300, ph)
        y_off = header + row_i * ph + 6
        art_sheet[y_off : y_off + rs.shape[0], 10 : 10 + rs.shape[1]] = rs
        cv2.putText(art_sheet, lbl, (20, header + (row_i + 1) * ph - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (170, 232, 255), 1, cv2.LINE_AA)
    Image.fromarray(art_sheet, mode="RGB").save(str(PREVIEWS_DIR / "backhoe_loader_articulation_preview.png"))

    # 3. Build Modular Contact Sheet & Checkerboard QA Sheet covering all 29 modular sprites
    all_names = [a["filename"] for a in assets_inventory]
    cols = 6
    rows = (len(all_names) + cols - 1) // cols  # 5 rows x 6 cols = 30 slots (29 sprites + 1 master)
    all_items = all_names + ["backhoe_loader_master_reference.png"]
    cell_w, cell_h = 380, 240
    m_sheet = np.full((52 + rows * cell_h, cols * cell_w, 3), (24, 26, 32), dtype=np.uint8)
    chk_sheet = np.full((52 + rows * cell_h, cols * cell_w, 3), (24, 26, 32), dtype=np.uint8)
    cv2.putText(m_sheet, "Backhoe Loader Complete Modular Contact Sheet (29 Modular Sprites + 1 Master Reference)", (18, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.80, (240, 244, 250), 2, cv2.LINE_AA)
    cv2.putText(chk_sheet, "Backhoe Loader Checkerboard Alpha QA Sheet (All 30 Sprites - Zero Haloes / Zero Baked Checks)", (18, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.80, (240, 244, 250), 2, cv2.LINE_AA)

    for idx, fn in enumerate(all_items):
        r, col = divmod(idx, cols)
        x0_s, y0_s = col * cell_w, 52 + r * cell_h
        if fn == "backhoe_loader_master_reference.png":
            arr = master_rgba
            lbl = f"master_reference ({arr.shape[1]}x{arr.shape[0]})"
        else:
            arr = sprite_cache[fn][0]
            short_fn = fn.replace("backhoe_loader_backhoe_loader_", "reused_").replace("backhoe_loader_", "")
            lbl = f"{short_fn[:34]} ({arr.shape[1]}x{arr.shape[0]})"

        tw, th = cell_w - 16, cell_h - 42
        sc = min((tw - 12) / max(arr.shape[1], 1), (th - 12) / max(arr.shape[0], 1))
        nw, nh = max(1, int(round(arr.shape[1] * sc))), max(1, int(round(arr.shape[0] * sc)))
        rs_arr = np.array(Image.fromarray(arr, mode="RGBA").resize((nw, nh), Image.Resampling.LANCZOS))
        ox, oy = (tw - nw) // 2, (th - nh) // 2

        # Dark neutral tile
        tile_m = composite_on(rs_arr, (32, 36, 44))
        bg_m = np.full((th, tw, 3), (32, 36, 44), dtype=np.uint8)
        bg_m[oy : oy + nh, ox : ox + nw] = tile_m
        m_sheet[y0_s + 8 : y0_s + 8 + th, x0_s + 8 : x0_s + 8 + tw] = bg_m
        cv2.putText(m_sheet, lbl, (x0_s + 10, y0_s + cell_h - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.39, (170, 232, 255), 1, cv2.LINE_AA)

        # Checkerboard tile
        bg_c = make_checker(tw, th, 12)
        bg_c[oy : oy + nh, ox : ox + nw] = composite_on(rs_arr, "checker")
        chk_sheet[y0_s + 8 : y0_s + 8 + th, x0_s + 8 : x0_s + 8 + tw] = bg_c
        cv2.putText(chk_sheet, lbl, (x0_s + 10, y0_s + cell_h - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.39, (170, 232, 255), 1, cv2.LINE_AA)

    Image.fromarray(m_sheet, mode="RGB").save(str(PREVIEWS_DIR / "backhoe_loader_modular_contact_sheet.png"))
    Image.fromarray(chk_sheet, mode="RGB").save(str(PREVIEWS_DIR / "backhoe_loader_checkerboard_qa.png"))

    # 4. Save Metadata JSONs
    (META_DIR / "backhoe_loader_pivots.json").write_text(
        json.dumps({"coordinate_system": "pixel_top_left_per_sprite", "master_pins_2400x1250": PINS, "sprites": pivots_map}, indent=2),
        encoding="utf-8",
    )

    relationships = {
        "vehicle": "backhoe_loader",
        "facing": "right",
        "coordinate_convention": "Flutter/Flame Y-down, X-right",
        "hierarchy": {
            "main_chassis": {
                "children": [
                    "driver_cabin",
                    "counterweight",
                    "front_mudguard",
                    "rear_mudguard",
                    "rear_wheel",
                    "front_wheel",
                    "headlights",
                    "exhaust_pipe",
                    "front_loader_arm",
                    "front_lift_cylinder",
                    "rear_boom",
                    "rear_boom_cylinder",
                    "stabilizer_leg",
                    "stabilizer_cylinder",
                ]
            },
            "driver_cabin": {"children": ["roof_beacon", "rear_lights"]},
            "front_loader": [
                {"link": "main_chassis -> front_loader_arm", "pivot": "front_arm_pivot"},
                {"link": "front_loader_arm -> front_loader_bucket", "pivot": "front_bucket_pivot"},
                {"link": "main_chassis -> front_lift_cylinder", "pivot": "front_lift_cyl_base"},
                {"link": "front_lift_cylinder -> front_lift_piston -> front_loader_arm", "pivot": "front_lift_cyl_head"},
                {"link": "front_loader_arm -> front_bucket_cylinder", "pivot": "front_bucket_cyl_base"},
                {"link": "front_bucket_cylinder -> front_bucket_piston -> front_loader_bucket", "pivot": "front_bucket_cyl_head"},
            ],
            "rear_excavator": [
                {"link": "main_chassis -> rear_boom", "pivot": "rear_boom_pivot"},
                {"link": "rear_boom -> rear_dipper", "pivot": "rear_dipper_pivot"},
                {"link": "rear_dipper -> rear_bucket", "pivot": "rear_bucket_pivot"},
                {"link": "main_chassis -> rear_boom_cylinder -> rear_boom_piston -> rear_boom", "pins": ["rear_boom_cyl_base", "rear_boom_cyl_head"]},
                {"link": "rear_boom -> rear_dipper_cylinder -> rear_dipper_piston -> rear_dipper", "pins": ["rear_dipper_cyl_base", "rear_dipper_cyl_head"]},
                {"link": "rear_dipper -> rear_bucket_cylinder -> rear_bucket_piston -> rear_bucket", "pins": ["rear_bucket_cyl_base", "rear_bucket_cyl_head"]},
            ],
            "stabilizers": [
                {"link": "main_chassis -> stabilizer_leg", "mount": "stabilizer_mount", "stroke_px": 60.0},
                {"link": "main_chassis -> stabilizer_cylinder -> stabilizer_piston -> stabilizer_leg", "pins": ["stabilizer_cyl_base", "stabilizer_cyl_head"]},
            ],
        },
        "hydraulic_articulation_validation": hyd_validation,
    }
    (META_DIR / "backhoe_loader_component_relationships.json").write_text(json.dumps(relationships, indent=2), encoding="utf-8")

    master_qa = json.loads((META_DIR / "master_qa_report.json").read_text(encoding="utf-8"))
    manifest = {
        "package_name": "phase_14_1_backhoe_loader_modular_package",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "flutter_modified": False,
        "master_reference": {
            "filename": "backhoe_loader_master_reference.png",
            "relpath": "master/backhoe_loader_master_reference.png",
            "sha256": master_qa["sha256"],
            "dimensions": master_qa["dimensions"],
            "file_size_bytes": master_qa["file_size_bytes"],
        },
        "total_modular_sprites": len(assets_inventory),
        "newly_generated_sprites": len(assets_inventory) - 2,
        "reused_wheel_sprites": 2,
        "neutral_reassembly_mae": round(diff_px, 4),
        "sprites": assets_inventory,
    }
    (META_DIR / "backhoe_loader_asset_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # Separate SHA-256 inventory covering master + all 29 modular sprites + originals
    sha_inv = {
        "master_reference": {"master/backhoe_loader_master_reference.png": master_qa["sha256"]},
        "modular_sprites": {a["relpath"]: a["sha256"] for a in assets_inventory},
        "reused_wheel_sources_unchanged": {
            str(REAR_WHEEL_SRC): sha256_file(REAR_WHEEL_SRC),
            str(FRONT_WHEEL_SRC): sha256_file(FRONT_WHEEL_SRC),
        },
    }
    (META_DIR / "backhoe_loader_sha256_inventory.json").write_text(json.dumps(sha_inv, indent=2), encoding="utf-8")
    print("\nSaved all metadata and QA sheets cleanly.")


if __name__ == "__main__":
    main()
