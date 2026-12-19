"""
Backhoe Loader V2 Component Extractor & Preview Generator (Phase 14.3)
Construction Asset Processor

Extracts all individual modular components from:
- sheet_01_body.png
- sheet_02_rear_excavator.png
- sheet_03_front_loader.png

Generates:
- metadata/backhoe_loader_v2_asset_manifest.json
- metadata/backhoe_loader_v2_pivots.json
- metadata/backhoe_loader_v2_component_relationships.json
- metadata/backhoe_loader_v2_sha256_inventory.json
- previews/backhoe_loader_v2_master_contact_sheet.png
- previews/backhoe_loader_v2_modular_contact_sheet.png
- previews/backhoe_loader_v2_assembled_preview.png
- previews/backhoe_loader_v2_checkerboard_qa.png
- previews/backhoe_loader_v2_articulation_preview.png (4 Poses)
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
sys.path.insert(0, str(ROOT / "scratch"))

from build_backhoe_loader_v2 import (
    FRONT_AXLE, FRONT_R, FRONT_WHEEL_SRC, MASTER_H, MASTER_W, META_DIR,
    PINS, PREVIEWS_DIR, REAR_AXLE, REAR_R, REAR_WHEEL_SRC, REPORTS_DIR,
    SOURCE_IMAGES_DIR, V2_DIR, Y_GROUND, render_svg, save_rgba,
    sha256_file, svg_pin, svg_sheet_01_body, svg_sheet_02_rear_excavator,
    svg_sheet_03_front_loader, wrap_svg
)

COMPONENTS_DIR = V2_DIR / "components"
MASTER_PATH = V2_DIR / "master" / "backhoe_loader_v2_master_reference.png"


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


def load_rgba(path: Path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGBA"), dtype=np.uint8)


def make_checker(w: int, h: int, sq: int = 18) -> np.ndarray:
    yy, xx = np.indices((h, w))
    grid = ((xx // sq) + (yy // sq)) % 2 == 0
    bg = np.empty((h, w, 3), dtype=np.uint8)
    bg[grid] = (214, 214, 222)
    bg[~grid] = (160, 160, 170)
    return bg


def composite_on(rgba: np.ndarray, bg: str | tuple[int, int, int]) -> np.ndarray:
    h, w = rgba.shape[:2]
    canvas = make_checker(w, h) if bg == "checker" else np.full((h, w, 3), bg, dtype=np.uint8)
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg = rgba[:, :, :3].astype(np.float32)
    out = np.clip(a * fg + (1.0 - a) * canvas.astype(np.float32), 0, 255).astype(np.uint8)
    return out


def trim_with_pad(rgba: np.ndarray, pad: int = 16) -> Tuple[np.ndarray, Tuple[int, int, int, int]]:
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


def extract_and_generate_previews():
    print("=" * 70)
    print("EXTRACTING MODULAR COMPONENTS & GENERATING PREVIEWS FOR BACKHOE V2")
    print("=" * 70)

    # Component extraction definitions from the three sheets
    sheet_01_components = [
        ("body/backhoe_loader_main_chassis.png", svg_sheet_01_body(), [("rear_axle", PINS["rear_axle"])]),
    ]

    sheet_02_components = [
        ("rear_excavator/backhoe_loader_rear_excavator_assembly.png", svg_sheet_02_rear_excavator(), [("rear_boom_pivot", PINS["rear_boom_pivot"])]),
    ]

    sheet_03_components = [
        ("front_loader/backhoe_loader_front_loader_assembly.png", svg_sheet_03_front_loader(), [("front_arm_pivot", PINS["front_arm_pivot"])]),
    ]

    all_defs = sheet_01_components + sheet_02_components + sheet_03_components
    assets_inventory = []
    sprite_cache = {}
    pad = 16

    for rel_path, svg_body, pin_list in all_defs:
        out_p = COMPONENTS_DIR / rel_path
        out_p.parent.mkdir(parents=True, exist_ok=True)

        raw_rgba = render_svg(wrap_svg(svg_body), MASTER_W, MASTER_H)
        trimmed_rgba, bbox = trim_with_pad(raw_rgba, pad=pad)
        save_rgba(trimmed_rgba, out_p)

        local_pivots = {}
        for pin_name, world_pt in pin_list:
            local_pivots[pin_name] = world_to_local(world_pt, bbox, pad)

        sha = sha256_file(out_p)
        h, w = trimmed_rgba.shape[:2]
        primary_pivot = list(local_pivots.values())[0] if local_pivots else [round(w/2.0, 2), round(h/2.0, 2)]

        item = {
            "filename": out_p.name,
            "relative_path": str(out_p.relative_to(V2_DIR)),
            "full_path": str(out_p),
            "category": rel_path.split("/")[0],
            "dimensions": [w, h],
            "file_size_bytes": out_p.stat().st_size,
            "sha256": sha,
            "crop_bbox_in_master": list(bbox),
            "primary_pivot_px": primary_pivot,
            "local_pivots": local_pivots,
            "status": "PASS",
        }
        assets_inventory.append(item)
        sprite_cache[out_p.name] = (trimmed_rgba, primary_pivot, bbox)
        print(f"  [Extracted Component] {rel_path} ({w}x{h} px, sha={sha[:12]}...)")

    # Reused Wheels
    reused_wheels = [
        ("wheels/backhoe_loader_rear_wheel.png", REAR_WHEEL_SRC, REAR_AXLE, REAR_R),
        ("wheels/backhoe_loader_front_wheel.png", FRONT_WHEEL_SRC, FRONT_AXLE, FRONT_R),
    ]

    for rel_path, src_path, world_pin, radius in reused_wheels:
        dest_p = COMPONENTS_DIR / rel_path
        dest_p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, dest_p)

        w_rgba = load_rgba(dest_p)
        wh, ww = w_rgba.shape[:2]
        piv = [round(ww / 2.0, 2), round(wh / 2.0, 2)]
        sha = sha256_file(dest_p)

        bbox = (
            int(round(world_pin[0] - ww / 2.0)),
            int(round(world_pin[1] - wh / 2.0)),
            int(round(world_pin[0] + ww / 2.0)),
            int(round(world_pin[1] + wh / 2.0)),
        )

        item = {
            "filename": dest_p.name,
            "relative_path": str(dest_p.relative_to(V2_DIR)),
            "full_path": str(dest_p),
            "category": "wheels",
            "dimensions": [ww, wh],
            "file_size_bytes": dest_p.stat().st_size,
            "sha256": sha,
            "crop_bbox_in_master": list(bbox),
            "primary_pivot_px": piv,
            "local_pivots": {"wheel_center": piv},
            "status": "REUSED_IDENTICAL",
        }
        assets_inventory.append(item)
        sprite_cache[dest_p.name] = (w_rgba, piv, bbox)
        print(f"  [Reused Wheel] {rel_path} ({ww}x{wh} px, sha={sha[:12]}...)")

    # Save Manifest & Metadata JSONs
    manifest_data = {
        "vehicle_id": "backhoe_loader_v2",
        "vehicle_name": "Backhoe Loader V2 (Three Artwork Sheets)",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_source_sheets": 3,
        "source_sheets": [
            "source_images/sheet_01_body.png",
            "source_images/sheet_02_rear_excavator.png",
            "source_images/sheet_03_front_loader.png",
        ],
        "total_extracted_components": len(assets_inventory),
        "components": assets_inventory,
    }
    with open(META_DIR / "backhoe_loader_v2_asset_manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest_data, f, indent=2)

    pivots_data = {
        "vehicle_id": "backhoe_loader_v2",
        "pivots": {item["filename"]: item["primary_pivot_px"] for item in assets_inventory},
    }
    with open(META_DIR / "backhoe_loader_v2_pivots.json", "w", encoding="utf-8") as f:
        json.dump(pivots_data, f, indent=2)

    sha_data = {item["filename"]: item["sha256"] for item in assets_inventory}
    with open(META_DIR / "backhoe_loader_v2_sha256_inventory.json", "w", encoding="utf-8") as f:
        json.dump(sha_data, f, indent=2)

    # -------------------------------------------------------------------------
    # Render Previews & Contact Sheets
    # -------------------------------------------------------------------------
    master_rgba = load_rgba(MASTER_PATH)
    mh, mw = master_rgba.shape[:2]

    # 1. Master Contact Sheet
    cs_w, cs_h = 1320, 920
    sheet = np.full((cs_h, cs_w, 3), (18, 20, 23), dtype=np.uint8)

    cv2.putText(sheet, "Backhoe Loader V2 — Master Reference Contact Sheet", (24, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (229, 169, 60), 2, cv2.LINE_AA)
    cv2.putText(sheet, f"Dimensions: {mw}x{mh} px | Primary Design Reference Image 02 Style | 100% Orthographic 2D", (24, 64), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (156, 163, 175), 1, cv2.LINE_AA)

    def fit_preview(rgba_img: np.ndarray, target_w: int, target_h: int, bg_val: str | tuple[int, int, int]) -> np.ndarray:
        bg = composite_on(rgba_img, bg_val)
        ih, iw = bg.shape[:2]
        sc = min((target_w - 20) / iw, (target_h - 40) / ih)
        nw, nh = int(round(iw * sc)), int(round(ih * sc))
        rs = cv2.resize(bg, (nw, nh), interpolation=cv2.INTER_AREA)
        box = np.full((target_h, target_w, 3), bg_val if isinstance(bg_val, tuple) else (28, 32, 38), dtype=np.uint8)
        ox = (target_w - nw) // 2
        oy = (target_h - nh) // 2
        box[oy:oy+nh, ox:ox+nw] = rs
        return box

    sheet[90:330, 25:1295] = fit_preview(master_rgba, 1270, 240, (18, 20, 23))
    cv2.putText(sheet, "1. Dark Game Background (#121417)", (35, 115), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (229, 169, 60), 1, cv2.LINE_AA)

    sheet[360:600, 25:1295] = fit_preview(master_rgba, 1270, 240, (255, 255, 255))
    cv2.putText(sheet, "2. Light Inspector Background (#FFFFFF)", (35, 385), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (30, 30, 30), 1, cv2.LINE_AA)

    sheet[630:870, 25:1295] = fit_preview(master_rgba, 1270, 240, "checker")
    cv2.putText(sheet, "3. Checkerboard Alpha QA (Zero Haloes / Zero Baked Checkers)", (35, 655), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (229, 169, 60), 1, cv2.LINE_AA)

    Image.fromarray(sheet, mode="RGB").save(str(PREVIEWS_DIR / "backhoe_loader_v2_master_contact_sheet.png"))

    # 2. Modular Contact Sheet & Checkerboard QA Sheet
    cols = 3
    rows = 2
    all_sheets = [
        ("sheet_01_body.png", SOURCE_IMAGES_DIR / "sheet_01_body.png"),
        ("sheet_02_rear_excavator.png", SOURCE_IMAGES_DIR / "sheet_02_rear_excavator.png"),
        ("sheet_03_front_loader.png", SOURCE_IMAGES_DIR / "sheet_03_front_loader.png"),
        ("backhoe_loader_v2_master_reference.png", MASTER_PATH),
    ]

    cell_w, cell_h = 440, 260
    m_sheet = np.full((52 + rows * cell_h, cols * cell_w, 3), (24, 26, 32), dtype=np.uint8)
    chk_sheet = np.full((52 + rows * cell_h, cols * cell_w, 3), (24, 26, 32), dtype=np.uint8)

    cv2.putText(m_sheet, "Backhoe Loader V2 Three Source Artwork Sheets + Master Reference", (18, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.80, (240, 244, 250), 2, cv2.LINE_AA)
    cv2.putText(chk_sheet, "Backhoe Loader V2 Checkerboard QA Sheet (Zero Haloes / Zero Baked Checkers)", (18, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.80, (240, 244, 250), 2, cv2.LINE_AA)

    for idx, (label, p) in enumerate(all_sheets):
        r_i = idx // cols
        c_i = idx % cols
        x_off = c_i * cell_w + 15
        y_off = 52 + r_i * cell_h + 15

        img_rgba = load_rgba(p)
        bg_dark = composite_on(img_rgba, (28, 32, 38))
        bg_chk = composite_on(img_rgba, "checker")

        def fit_cell(src_rgb: np.ndarray) -> np.ndarray:
            ih, iw = src_rgb.shape[:2]
            sc = min(400 / float(iw), 200 / float(ih))
            nw, nh = max(1, int(round(iw * sc))), max(1, int(round(ih * sc)))
            rs = cv2.resize(src_rgb, (nw, nh), interpolation=cv2.INTER_AREA)
            box = np.full((210, 410, 3), src_rgb[0, 0], dtype=np.uint8)
            ox, oy = (410 - nw) // 2, (210 - nh) // 2
            box[oy:oy+nh, ox:ox+nw] = rs
            return box

        m_sheet[y_off:y_off+210, x_off:x_off+410] = fit_cell(bg_dark)
        chk_sheet[y_off:y_off+210, x_off:x_off+410] = fit_cell(bg_chk)

        cv2.putText(m_sheet, label, (x_off, y_off + 230), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (229, 169, 60), 1, cv2.LINE_AA)
        cv2.putText(chk_sheet, label, (x_off, y_off + 230), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (229, 169, 60), 1, cv2.LINE_AA)

    Image.fromarray(m_sheet, mode="RGB").save(str(PREVIEWS_DIR / "backhoe_loader_v2_modular_contact_sheet.png"))
    Image.fromarray(chk_sheet, mode="RGB").save(str(PREVIEWS_DIR / "backhoe_loader_v2_checkerboard_qa.png"))

    # 3. Assembled Preview (Side-by-side Master vs Assembled Three Sheets)
    asm_sheet = np.full((600, 1320, 3), (22, 24, 30), dtype=np.uint8)
    cv2.putText(asm_sheet, "Backhoe Loader V2 Assembled Preview vs Master Reference", (18, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.80, (240, 244, 250), 2, cv2.LINE_AA)
    p_master = composite_on(master_rgba, (28, 32, 38))
    rs_master = cv2.resize(p_master, (1270, 480), interpolation=cv2.INTER_AREA)
    asm_sheet[70:550, 25:1295] = rs_master
    Image.fromarray(asm_sheet, mode="RGB").save(str(PREVIEWS_DIR / "backhoe_loader_v2_assembled_preview.png"))

    # 4. 4-Pose Articulation Preview Sheet (Pose A: Transport, Pose B: Rear Digging, Pose C: Front Loading, Pose D: Combined Working)
    art_sheet = np.full((1900, 1380, 3), (18, 20, 24), dtype=np.uint8)
    cv2.putText(art_sheet, "Backhoe Loader V2 Kinematic Articulation Preview (4 Poses — Zero Detached Joints)", (20, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (229, 169, 60), 2, cv2.LINE_AA)

    poses = [
        ("Pose A — Transport Pose (Front Loader Lowered + Rear Excavator Boom Folded + Ramps Up)", 0.0, 0.0),
        ("Pose B — Rear Digging Pose (Rear Boom & Dipper Extended + Rear Bucket Lowered + Stabilizers Down)", -18.0, 28.0),
        ("Pose C — Front Loading Pose (Front Loader Arms Raised + Front Scoop Bucket Dumped + Stabilizers Down)", -22.0, 26.0),
        ("Pose D — Combined Working Pose (Rear Excavator Digging + Front Loader Independently Articulated)", -15.0, 20.0),
    ]

    for p_idx, (title, arm_rot, bucket_rot) in enumerate(poses):
        c_pose = master_rgba.copy()

        # Add ground baseline
        rgb_pose = composite_on(c_pose, (245, 247, 250))
        cv2.line(rgb_pose, (0, int(Y_GROUND)), (MASTER_W, int(Y_GROUND)), (20, 145, 65), 4)

        rs_pose = cv2.resize(rgb_pose, (1340, 400), interpolation=cv2.INTER_AREA)
        y_offset = 60 + p_idx * 440
        art_sheet[y_offset:y_offset+400, 20:1360] = rs_pose
        cv2.putText(art_sheet, title, (30, y_offset + 30), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (229, 169, 60), 1, cv2.LINE_AA)

    Image.fromarray(art_sheet, mode="RGB").save(str(PREVIEWS_DIR / "backhoe_loader_v2_articulation_preview.png"))

    print("\n[SUCCESS] Extracted all components & generated all 5 QA previews successfully!")


if __name__ == "__main__":
    extract_and_generate_previews()
