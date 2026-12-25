"""Phase 17.3 Strict Read-Only Acceptance Inspection Renderer.

Reads environment_assets_v2/, approved Excavator (Flutter runtime), and approved
Cement Mixer Truck V1.1 master read-only; writes audit visuals ONLY to scratch/phase17_3_audit/.
"""

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v1"
V2_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v2"
EXC_PATH = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator\assets\images\excavator\excavator_custom_manual_name.png")
CMX_PATH = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_1" / "master" / "cement_mixer_truck_master.png"
SRC_ROOT = Path(r"C:\Users\sk\Downloads\construction vehicle\background , environment,other materials and soil,")
FLUTTER_ROOT = Path(r"C:\Users\sk\Desktop\ashrafprojects\construction_simulator")
OUT_DIR = ROOT / "scratch" / "phase17_3_audit"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def fit_to_bg(rgba: np.ndarray, bg=(26, 30, 38)) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    return np.clip(a * rgba[:, :, :3].astype(np.float32) + (1.0 - a) * np.array(bg, np.float32), 0, 255).astype(np.uint8)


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
    dst = canvas[y0:y1, x0:x1]
    sa = sub[:, :, 3:4].astype(np.float32) / 255.0
    da = dst[:, :, 3:4].astype(np.float32) / 255.0
    oa = sa + da * (1.0 - sa)
    out_rgb = (sub[:, :, :3].astype(np.float32) * sa + dst[:, :, :3].astype(np.float32) * da * (1.0 - sa)) / np.maximum(oa, 1e-5)
    dst[:, :, :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    dst[:, :, 3] = np.clip(oa[:, :, 0] * 255.0, 0, 255).astype(np.uint8)


def trim_scale_by_height(path: Path, target_h: int) -> np.ndarray:
    arr = np.array(Image.open(path).convert("RGBA"))
    ys, xs = np.where(arr[:, :, 3] > 10)
    crop = arr[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    nw = max(1, int(round(crop.shape[1] * target_h / crop.shape[0])))
    return np.array(Image.fromarray(crop).resize((nw, target_h), Image.Resampling.LANCZOS))


def main():
    layers = [
        ("A", "bg_layer_a_sky_atmosphere.png"),
        ("B", "bg_layer_b_distant_hills_mountains.png"),
        ("C", "bg_layer_c_far_industrial_skyline.png"),
        ("D", "bg_layer_d_distant_buildings_and_cranes.png"),
        ("E", "bg_layer_e_midground_industrial_structures.png"),
        ("F", "bg_layer_f_near_construction_environment.png"),
        ("G", "bg_layer_g_ground_horizon_transition.png"),
    ]

    # 1. Three-copy horizontal wrap preview for EVERY layer + full A..G 3x wrap!
    tile_w, tile_h = 2400, 225  # 3 copies -> 800 px each, showing 3x full width = 11520 px scaled
    strip_h = tile_h + 32
    sheet3x = np.full((50 + 8 * strip_h, tile_w, 3), (20, 24, 32), dtype=np.uint8)
    im3x = Image.fromarray(sheet3x)
    d3x = ImageDraw.Draw(im3x)
    d3x.text((16, 14), "PHASE 17.3 - 3x HORIZONTAL WRAP TEST (COPIES 1 | 2 | 3 ACROSS SEAMS AT 1/3 AND 2/3 WIDTH)", fill=(255, 220, 120))

    # Also build seam-boundary 1:1 crop sheet right around x=3840 (col -200..+200 -> 400x540 resized) across all 7 + comp
    seam_w = 460
    seam_h = 180
    seam_sheet = np.full((50 + 8 * (seam_h + 26), seam_w * 2 + 40, 3), (20, 24, 32), dtype=np.uint8)
    im_seam = Image.fromarray(seam_sheet)
    d_seam = ImageDraw.Draw(im_seam)
    d_seam.text((14, 12), "SEAM-BOUNDARY CLOSE-UP (2x TILE BOUNDARY x=3840 CENTERED; NO MASKED MARKER ON RIGHT PANEL)", fill=(255, 220, 120))

    comp_3x = None
    seam_stats = {}
    for i, (tag, fname) in enumerate(layers):
        arr = np.array(Image.open(V2_ROOT / "backgrounds" / fname).convert("RGBA"))
        # 3 horizontal copies (11520 x 1080)
        rep3 = np.hstack([arr, arr, arr])
        if comp_3x is None:
            comp_3x = rep3.copy()
        else:
            sa = rep3[:, :, 3:4].astype(np.float32) / 255.0
            da = comp_3x[:, :, 3:4].astype(np.float32) / 255.0
            oa = sa + da * (1.0 - sa)
            comp_3x[:, :, :3] = np.clip((rep3[:, :, :3].astype(np.float32) * sa + comp_3x[:, :, :3].astype(np.float32) * da * (1.0 - sa)) / np.maximum(oa, 1e-5), 0, 255).astype(np.uint8)
            comp_3x[:, :, 3] = np.clip(oa[:, :, 0] * 255.0, 0, 255).astype(np.uint8)

        mae = round(float(np.mean(np.abs(arr[:, 0, :].astype(np.float32) - arr[:, -1, :].astype(np.float32)))), 4)
        max_d = int(np.max(np.abs(arr[:, 0, :].astype(np.int32) - arr[:, -1, :].astype(np.int32))))
        seam_stats[tag] = {"filename": fname, "wrap_mae": mae, "wrap_max_diff": max_d}

        vis3 = fit_to_bg(rep3, (32, 38, 48))
        sm3 = np.array(Image.fromarray(vis3).resize((tile_w, tile_h), Image.Resampling.LANCZOS))
        y0 = 50 + i * strip_h
        im3x.paste(Image.fromarray(sm3), (0, y0))
        d3x.line([(800, y0), (800, y0 + tile_h)], fill=(255, 80, 80), width=1)
        d3x.line([(1600, y0), (1600, y0 + tile_h)], fill=(255, 80, 80), width=1)
        d3x.text((12, y0 + tile_h + 6), f"Layer {tag} ({fname}) | Wrap MAE={mae} | MaxDiff={max_d}/255 | Seams marked at x=800,1600", fill=(210, 235, 255))

        # Exact 1:1 crop of seam (460 px wide centered at x=3840) for Layer B ridge/other layers
        y_crop0 = 360 if tag in ("B", "C", "D") else (560 if tag in ("E", "F") else (820 if tag == "G" else 60))
        crop_s = fit_to_bg(rep3[y_crop0 : y_crop0 + 270, 3840 - 230 : 3840 + 230], (32, 38, 48))
        sm_s = np.array(Image.fromarray(crop_s).resize((seam_w, seam_h), Image.Resampling.NEAREST))
        ys0 = 50 + i * (seam_h + 26)
        im_seam.paste(Image.fromarray(sm_s), (10, ys0))
        im_seam.paste(Image.fromarray(sm_s), (seam_w + 30, ys0))
        d_seam.line([(10 + seam_w // 2, ys0), (10 + seam_w // 2, ys0 + seam_h)], fill=(255, 90, 90), width=1)
        d_seam.text((14, ys0 + seam_h + 4), f"Layer {tag} Seam (x=3840 centered; left=marked, right=unmarked) MAE={mae}", fill=(200, 230, 255))

    # Row 8: Full A..G Composited 3x & seam!
    vis_c3 = np.array(Image.fromarray(fit_to_bg(comp_3x, (32, 38, 48))).resize((tile_w, tile_h), Image.Resampling.LANCZOS))
    yc0 = 50 + 7 * strip_h
    im3x.paste(Image.fromarray(vis_c3), (0, yc0))
    d3x.line([(800, yc0), (800, yc0 + tile_h)], fill=(255, 80, 80), width=1)
    d3x.line([(1600, yc0), (1600, yc0 + tile_h)], fill=(255, 80, 80), width=1)
    d3x.text((12, yc0 + tile_h + 6), "COMPOSITED A..G (3x FULL 11520x1080 PARALLAX)", fill=(140, 255, 170))
    im3x.save(str(OUT_DIR / "audit_01_three_copy_horizontal_wrap.png"))

    crop_sc = np.array(Image.fromarray(fit_to_bg(comp_3x[450:880, 3840 - 230 : 3840 + 230], (32, 38, 48))).resize((seam_w, seam_h), Image.Resampling.NEAREST))
    ysc0 = 50 + 7 * (seam_h + 26)
    im_seam.paste(Image.fromarray(crop_sc), (10, ysc0))
    im_seam.paste(Image.fromarray(crop_sc), (seam_w + 30, ysc0))
    d_seam.line([(10 + seam_w // 2, ysc0), (10 + seam_w // 2, ysc0 + seam_h)], fill=(255, 90, 90), width=1)
    d_seam.text((14, ysc0 + seam_h + 4), "Composited A..G Seam (x=3840 centered)", fill=(140, 255, 170))
    im_seam.save(str(OUT_DIR / "audit_02_seam_zoom_inspection.png"))

    # Extra high-zoom Layer B inspection (top ridges near x=3840)
    lb = np.array(Image.open(V2_ROOT / "backgrounds" / "bg_layer_b_distant_hills_mountains.png").convert("RGBA"))
    lb_rep = np.hstack([lb, lb])
    lb_crop = fit_to_bg(lb_rep[430:760, 3840 - 400 : 3840 + 400], (32, 38, 48))
    im_lb = Image.fromarray(lb_crop).resize((1600, 660), Image.Resampling.NEAREST)
    dlb = ImageDraw.Draw(im_lb)
    dlb.line([(800, 0), (800, 40)], fill=(255, 90, 90), width=2)
    dlb.line([(800, 620), (800, 660)], fill=(255, 90, 90), width=2)
    dlb.text((20, 14), f"LAYER B 2x SEAM CLOSE-UP AT x=3840 (ticks top/bot only; ridge/grain inspected cleanly) MAE={seam_stats['B']['wrap_mae']}", fill=(255, 220, 120))
    im_lb.save(str(OUT_DIR / "audit_03_layer_b_seam_detail.png"))

    # 2. Check Excavator approval status & build NEW Unified World Composition (Section 5)
    exc_im = Image.open(EXC_PATH)
    exc_arr = np.array(exc_im.convert("RGBA"))
    exc_bg_pct = round(float(np.mean(exc_arr[:, :, 3] == 0) * 100.0), 2)

    CW, CH = 2560, 1080
    world = np.zeros((CH, CW, 4), dtype=np.uint8)
    for _, lname in layers:
        l_arr = np.array(Image.open(V2_ROOT / "backgrounds" / lname).convert("RGBA").resize((CW, 930), Image.Resampling.LANCZOS))
        alpha_composite(world, l_arr, 0, 0)

    ground_y = 768
    tile_h_g = CH - ground_y  # 312 px
    asphalt = np.array(Image.open(V2_ROOT / "ground/Asphalt terrain texture.png").convert("RGBA").resize((CW // 2, tile_h_g), Image.Resampling.LANCZOS))
    soil = np.array(Image.open(V2_ROOT / "ground/Soil terrain texture.png").convert("RGBA").resize((CW // 2, tile_h_g), Image.Resampling.LANCZOS))
    alpha_composite(world, asphalt, 0, ground_y)
    alpha_composite(world, soil, CW // 2, ground_y)

    # Vegetation (left background & right side)
    trees = sorted((V2_ROOT / "vegetation/extracted_side_view").glob("*.png"))
    t1 = trim_scale_by_height(trees[0], 350)
    t2 = trim_scale_by_height(trees[1], 365)
    alpha_composite(world, t1, 20, ground_y + 12 - t1.shape[0])
    alpha_composite(world, t2, 2240, ground_y + 12 - t2.shape[0])

    # Approved Cement Mixer Truck V1.1 master (~265 px tall) on left paved site road
    cmx = trim_scale_by_height(CMX_PATH, 275)
    alpha_composite(world, cmx, 120, ground_y + 10 - cmx.shape[0])

    # Approved Flutter Excavator (~255 px tall matching scale to truck & workers) on right excavated soil zone
    exc = trim_scale_by_height(EXC_PATH, 270)
    alpha_composite(world, exc, 895, ground_y + 10 - exc.shape[0])

    # Regenerated strict-2D Construction Materials (Steel beam pile + Timber planks) + Gravel/Granite Rocks
    beams = trim_scale_by_height(V2_ROOT / "construction_materials/Steel beam pile.png", 145)
    alpha_composite(world, beams, 1520, ground_y + 10 - beams.shape[0])
    granite = trim_scale_by_height(V2_ROOT / "rocks/Granite pile.png", 115)
    alpha_composite(world, granite, 1980, ground_y + 10 - granite.shape[0])
    soil_pile = trim_scale_by_height(V2_ROOT / "soil/Topsoil pile.png", 105)
    alpha_composite(world, soil_pile, 2320, ground_y + 10 - soil_pile.shape[0])

    im_u = Image.fromarray(world[:, :, :3])
    ImageDraw.Draw(im_u).text((24, 16), "PHASE 17.3 UNIFIED WORLD COMPOSITION (7 PARALLAX LAYERS + GROUND/SOIL + CEMENT MIXER V1.1 + APPROVED EXCAVATOR + MATERIALS + GRANITE + VEGETATION)", fill=(24, 34, 48))
    im_u.save(str(OUT_DIR / "audit_04_unified_world_composition_v2.png"))

    print(json.dumps({
        "seam_stats": seam_stats,
        "excavator_info": {"path": str(EXC_PATH), "size": list(exc_im.size), "mode": exc_im.mode, "bg_zero_pct": exc_bg_pct},
        "outputs": [
            str(OUT_DIR / "audit_01_three_copy_horizontal_wrap.png"),
            str(OUT_DIR / "audit_02_seam_zoom_inspection.png"),
            str(OUT_DIR / "audit_03_layer_b_seam_detail.png"),
            str(OUT_DIR / "audit_04_unified_world_composition_v2.png"),
        ]
    }, indent=2))


if __name__ == "__main__":
    main()
