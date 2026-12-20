"""Phase 14.1 Step 2: Generate and validate ONLY the Backhoe Loader Master Reference
first, before generating the 27 modular sprites.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
sys.path.insert(0, str(ROOT / "scratch"))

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

MASTER_DIR = BACKHOE_DIR / "master"
PREVIEWS_DIR = BACKHOE_DIR / "previews"
META_DIR = BACKHOE_DIR / "metadata"
STYLE_REF = Path(r"C:\Users\sk\Downloads\construction vehicle\Backhoe Loader.png")

for d in [MASTER_DIR, PREVIEWS_DIR, META_DIR]:
    d.mkdir(parents=True, exist_ok=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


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


def build_master() -> None:
    canvas = np.zeros((MASTER_H, MASTER_W, 4), dtype=np.uint8)

    # Render hydraulic pairs canonically
    hyd_layers: Dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for hs in HYDRAULIC_SPECS:
        b_svg, p_svg = make_hydraulic_pair_svgs(hs["barrel_len"], hs["piston_len"], hs["radius"])
        bw = int(np.ceil(hs["barrel_len"] + 56))
        pw = int(np.ceil(hs["piston_len"] + 56))
        b_rgba = render_svg_to_rgba(b_svg, bw, 72)
        p_rgba = render_svg_to_rgba(p_svg, pw, 72)
        hyd_layers[hs["prefix"]] = (b_rgba, p_rgba)

    details_svgs = svg_details()

    # Exact back-to-front visual stacking order matching true 2D lateral elevation:
    # 1. Rear boom/dipper/bucket & stabilizer behind counterweight/kingpost or attached at kingpost
    rear_bucket_layer = render_svg_to_rgba(wrap_master_svg_group(svg_rear_bucket()), MASTER_W, MASTER_H)
    rear_dipper_layer = render_svg_to_rgba(wrap_master_svg_group(svg_rear_dipper()), MASTER_W, MASTER_H)
    rear_boom_layer = render_svg_to_rgba(wrap_master_svg_group(svg_rear_boom()), MASTER_W, MASTER_H)
    stab_leg_vert = render_svg_to_rgba(wrap_master_svg_group(svg_stabilizer_leg()), MASTER_W, MASTER_H)

    # Base structural frame + mudguards + details
    exhaust_layer = render_svg_to_rgba(wrap_master_svg_group(details_svgs["exhaust_pipe"]), MASTER_W, MASTER_H)
    chassis_layer = render_svg_to_rgba(wrap_master_svg_group(svg_main_chassis()), MASTER_W, MASTER_H)
    counterweight_layer = render_svg_to_rgba(wrap_master_svg_group(svg_counterweight()), MASTER_W, MASTER_H)
    cabin_layer = render_svg_to_rgba(wrap_master_svg_group(svg_driver_cabin()), MASTER_W, MASTER_H)
    rear_mg_layer = render_svg_to_rgba(wrap_master_svg_group(svg_rear_mudguard()), MASTER_W, MASTER_H)
    front_mg_layer = render_svg_to_rgba(wrap_master_svg_group(svg_front_mudguard()), MASTER_W, MASTER_H)
    headlights_layer = render_svg_to_rgba(wrap_master_svg_group(details_svgs["headlights"]), MASTER_W, MASTER_H)
    rear_lights_layer = render_svg_to_rgba(wrap_master_svg_group(details_svgs["rear_lights"]), MASTER_W, MASTER_H)
    beacon_layer = render_svg_to_rgba(wrap_master_svg_group(details_svgs["roof_beacon"]), MASTER_W, MASTER_H)

    # Front loader arm & bucket
    loader_arm_layer = render_svg_to_rgba(wrap_master_svg_group(svg_front_loader_arm()), MASTER_W, MASTER_H)
    loader_bucket_layer = render_svg_to_rgba(wrap_master_svg_group(svg_front_loader_bucket()), MASTER_W, MASTER_H)

    # Reused approved circular tyres (1:1 pixel resolution)
    rear_wheel = load_rgba(REAR_WHEEL_SRC)
    front_wheel = load_rgba(FRONT_WHEEL_SRC)

    # Draw behind-frame exhaust & stabilizer cylinder/leg
    # Stabilizer stowed pose (+38 deg CW swings rearward-left clear >=45px above Y_GROUND)
    alpha_composite(canvas, rear_bucket_layer, 0, 0)
    alpha_composite(canvas, rear_dipper_layer, 0, 0)
    alpha_composite(canvas, rear_boom_layer, 0, 0)

    # Rear hydraulics at rest pins
    for key in ["rear_boom", "rear_dipper", "rear_bucket"]:
        hs = next(x for x in HYDRAULIC_SPECS if x["prefix"] == key)
        place_hydraulic_pair(canvas, *hyd_layers[key], tuple(hs["base"]), tuple(hs["head"]), hs["barrel_len"], hs["piston_len"])

    alpha_composite(canvas, exhaust_layer, 0, 0)
    alpha_composite(canvas, chassis_layer, 0, 0)
    alpha_composite(canvas, cabin_layer, 0, 0)
    alpha_composite(canvas, beacon_layer, 0, 0)
    alpha_composite(canvas, rear_lights_layer, 0, 0)
    alpha_composite(canvas, headlights_layer, 0, 0)

    # Mudguards & Wheels (1:1 composite)
    alpha_composite(canvas, rear_mg_layer, 0, 0)
    alpha_composite(canvas, front_mg_layer, 0, 0)
    alpha_composite(canvas, rear_wheel, int(round(REAR_AXLE[0] - rear_wheel.shape[1] / 2)), int(round(REAR_AXLE[1] - rear_wheel.shape[0] / 2)))
    alpha_composite(canvas, front_wheel, int(round(FRONT_AXLE[0] - front_wheel.shape[1] / 2)), int(round(FRONT_AXLE[1] - front_wheel.shape[0] / 2)))

    # Counterweight collar & Vertical Stowed Stabilizer (clear 60px above Y_GROUND at rest)
    alpha_composite(canvas, counterweight_layer, 0, 0)
    alpha_composite(canvas, stab_leg_vert, 0, 0)
    stab_spec = next(x for x in HYDRAULIC_SPECS if x["prefix"] == "stabilizer")
    place_hydraulic_pair(canvas, *hyd_layers["stabilizer"], tuple(stab_spec["base"]), tuple(stab_spec["head"]), stab_spec["barrel_len"], stab_spec["piston_len"])

    # Front loader arm, hydraulics & bucket in foreground on side of hood
    for key in ["front_lift", "front_bucket"]:
        hs = next(x for x in HYDRAULIC_SPECS if x["prefix"] == key)
        place_hydraulic_pair(canvas, *hyd_layers[key], tuple(hs["base"]), tuple(hs["head"]), hs["barrel_len"], hs["piston_len"])
    alpha_composite(canvas, loader_arm_layer, 0, 0)
    alpha_composite(canvas, loader_bucket_layer, 0, 0)

    # Save Tight-Trimmed Master with generous uniform 32 px transparent margin
    ya, xa = np.where(canvas[:, :, 3] > 0)
    x0, y0, x1, y1 = int(xa.min()), int(ya.min()), int(xa.max() + 1), int(ya.max() + 1)
    pad = 32
    crop = canvas[y0:y1, x0:x1]
    master_rgba = cv2.copyMakeBorder(crop, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
    master_out = MASTER_DIR / "backhoe_loader_master_reference.png"
    Image.fromarray(master_rgba, mode="RGBA").save(str(master_out), format="PNG", optimize=False)

    # Record trim offset so modular sprites map 1:1 to master_reference coordinates!
    offset = {"crop_x0": x0, "crop_y0": y0, "pad": pad, "shift_x": pad - x0, "shift_y": pad - y0, "master_w": int(master_rgba.shape[1]), "master_h": int(master_rgba.shape[0])}
    (META_DIR / "master_canvas_transform.json").write_text(json.dumps(offset, indent=2), encoding="utf-8")

    # QA Metrics on Master Reference
    ma = master_rgba[:, :, 3]
    edge = (ma > 15) & (ma < 240)
    halo = float(np.mean(np.all(master_rgba[:, :, :3][edge] >= 238, axis=1)) * 100.0) if np.any(edge) else 0.0
    ground_in_master = float(Y_GROUND - y0 + pad)
    qa = {
        "master_path": str(master_out),
        "dimensions": [int(master_rgba.shape[1]), int(master_rgba.shape[0])],
        "file_size_bytes": int(master_out.stat().st_size),
        "sha256": sha256_file(master_out),
        "alpha_0_pct": round(float(np.mean(ma == 0) * 100.0), 2),
        "alpha_255_pct": round(float(np.mean(ma == 255) * 100.0), 2),
        "white_halo_pct": round(halo, 2),
        "ground_y_in_master": ground_in_master,
        "rear_wheel_ground_gap_px": round(ground_in_master - (REAR_AXLE[1] + 180.5 - y0 + pad), 2),
        "front_wheel_ground_gap_px": round(ground_in_master - (FRONT_AXLE[1] + 134.5 - y0 + pad), 2),
        "camera_projection": "100% perpendicular 2D orthographic side elevation facing RIGHT",
    }
    (META_DIR / "master_qa_report.json").write_text(json.dumps(qa, indent=2), encoding="utf-8")
    print("Master Reference QA:", json.dumps(qa, indent=2))

    # Build Master Contact Sheet: 1) Master on Checkerboard, 2) Master on Dark, 3) Styling Ref (for style contrast), 4) Master on White w/ Ground Line
    pw, ph = 1120, 620
    header = 54
    sheet = np.full((header + 2 * ph, 2 * pw, 3), (22, 24, 30), dtype=np.uint8)
    cv2.putText(sheet, f"Backhoe Loader Master Reference QA ({qa['dimensions'][0]}x{qa['dimensions'][1]} RGBA | halo={qa['white_halo_pct']}%)", (18, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.82, (240, 244, 250), 2, cv2.LINE_AA)

    def fit_panel(rgb_img: np.ndarray) -> np.ndarray:
        ih, iw = rgb_img.shape[:2]
        sc = min((pw - 24) / iw, (ph - 54) / ih)
        nw, nh = int(round(iw * sc)), int(round(ih * sc))
        rs = cv2.resize(rgb_img, (nw, nh), interpolation=cv2.INTER_AREA)
        out_p = np.full((ph - 50, pw - 20, 3), (28, 32, 38), dtype=np.uint8)
        ox, oy = (out_p.shape[1] - nw) // 2, (out_p.shape[0] - nh) // 2
        out_p[oy : oy + nh, ox : ox + nw] = rs
        return out_p

    # White with horizontal dashed ground baseline
    m_white = composite_on(master_rgba, (255, 255, 255))
    gy = int(round(ground_in_master))
    cv2.line(m_white, (0, gy), (m_white.shape[1], gy), (20, 140, 60), 3)

    m_chk = composite_on(master_rgba, "checker")
    m_dark = composite_on(master_rgba, (20, 24, 28))
    style_rgb = composite_on(load_rgba(STYLE_REF), (242, 244, 248))

    panels = [
        (0, 0, fit_panel(m_chk), "1. Orthographic Master on Checkerboard (Genuine RGBA, Clear Cutouts & Glazing)"),
        (0, 1, fit_panel(m_dark), "2. Orthographic Master on Dark Background (Zero White Halo Check)"),
        (1, 0, fit_panel(m_white), "3. Ground Baseline Check (Green Line = Asphalt; Only Front/Rear Circular Tyres Touch)"),
        (1, 1, fit_panel(style_rgb), "4. Downloads Style Guidance Reference Only (Slight 3/4 Perspective - NOT Copied)"),
    ]
    for r, c, img_p, lbl in panels:
        x0_p, y0_p = c * pw + 10, header + r * ph + 8
        sheet[y0_p : y0_p + img_p.shape[0], x0_p : x0_p + img_p.shape[1]] = img_p
        cv2.putText(sheet, lbl, (c * pw + 16, header + (r + 1) * ph - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (170, 232, 255), 1, cv2.LINE_AA)

    cs_out = PREVIEWS_DIR / "backhoe_loader_master_contact_sheet.png"
    Image.fromarray(sheet, mode="RGB").save(str(cs_out))
    print(f"Saved Master Contact Sheet: {cs_out}")


if __name__ == "__main__":
    build_master()
