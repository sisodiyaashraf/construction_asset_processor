"""Phase 17.5 — Strictly Read-Only Environment V2.1 Final Visual Acceptance Audit.

Reads environment_assets_v2_1/, environment_assets_v2/, environment_assets_v1/.
Writes audit visuals ONLY to scratch/phase17_5_audit/ (never touches V1/V2/V2.1/Sources/Flutter).
"""

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v1"
V2_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v2"
V2_1_ROOT = ROOT / "output" / "prepared_sprites" / "environment_assets_v2_1"
OUT_DIR = ROOT / "scratch" / "phase17_5_audit"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def fit_to_bg(rgba: np.ndarray, bg=(26, 30, 38)) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    return np.clip(a * rgba[:, :, :3].astype(np.float32) + (1.0 - a) * np.array(bg, np.float32), 0, 255).astype(np.uint8)


def over_checker(rgba: np.ndarray, tile: int = 28) -> np.ndarray:
    h, w = rgba.shape[:2]
    yy, xx = np.indices((h, w))
    c = ((yy // tile) + (xx // tile)) % 2
    bg = np.empty((h, w, 3), dtype=np.float32)
    bg[c == 0] = (208, 212, 220)
    bg[c == 1] = (158, 165, 175)
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    return np.clip(a * rgba[:, :, :3].astype(np.float32) + (1.0 - a) * bg, 0, 255).astype(np.uint8)


def main():
    # 1. Verify V1 (107), V2 (173), and V2.1 (183 PNGs / 163 assets)
    v1_m = json.loads((V1_ROOT / "metadata" / "sha256_integrity_manifest.json").read_text(encoding="utf-8"))
    v1_ok = sum(sha256(V1_ROOT / item["output_path"].replace("\\", "/")) == item["sha256"] for item in v1_m["output_hashes"])

    v2_m = json.loads((V2_ROOT / "metadata" / "v2_sha256_integrity_manifest.json").read_text(encoding="utf-8"))["files"]
    v2_ok = sum(sha256(V2_ROOT / f["rel_path"]) == f["sha256"] for f in v2_m)

    v21_int = json.loads((V2_1_ROOT / "metadata" / "v2_1_sha256_integrity_manifest.json").read_text(encoding="utf-8"))["files"]
    v21_int_ok = sum(sha256(V2_1_ROOT / f["rel_path"]) == f["sha256"] for f in v21_int)

    v21_assets = json.loads((V2_1_ROOT / "metadata" / "v2_1_asset_manifest.json").read_text(encoding="utf-8"))["assets"]
    v21_assets_ok = sum(sha256(V2_1_ROOT / a["rel_path"]) == a["sha256"] for a in v21_assets)

    v2_by_rel = {f["rel_path"]: f["sha256"] for f in v2_m}
    unchanged_vs_v2 = sum(1 for a in v21_assets if a["sha256"] == v2_by_rel.get(a["rel_path"]))
    changed_vs_v2 = [a["rel_path"] for a in v21_assets if a["sha256"] != v2_by_rel.get(a["rel_path"])]

    # Check granite duplicate pair
    gp_sha = sha256(V2_1_ROOT / "rocks" / "Granite pile.png")
    gt_sha = sha256(V2_1_ROOT / "rocks" / "Granite terrain texture.png")
    policy = json.loads((V2_1_ROOT / "metadata" / "v2_1_changelog_and_granite_policy.json").read_text(encoding="utf-8"))

    # 2. Check all 7 parallax layers & build fresh 3-copy wrap sheet + Layer D seam detail
    layers = [
        ("A", "bg_layer_a_sky_atmosphere.png"),
        ("B", "bg_layer_b_distant_hills_mountains.png"),
        ("C", "bg_layer_c_far_industrial_skyline.png"),
        ("D", "bg_layer_d_distant_buildings_and_cranes.png"),
        ("E", "bg_layer_e_midground_industrial_structures.png"),
        ("F", "bg_layer_f_near_construction_environment.png"),
        ("G", "bg_layer_g_ground_horizon_transition.png"),
    ]
    tile_w, tile_h = 2400, 225
    strip_h = tile_h + 32
    im3x = Image.fromarray(np.full((50 + 8 * strip_h, tile_w, 3), (20, 24, 32), dtype=np.uint8))
    d3x = ImageDraw.Draw(im3x)
    d3x.text((16, 14), "PHASE 17.5 - V2.1 ALL 7 LAYERS 3x HORIZONTAL WRAP (11520x1080 SCALED; SEAMS AT 1/3 & 2/3)", fill=(255, 220, 120))

    comp_3x = None
    layer_stats = []
    for idx, (tag, fname) in enumerate(layers):
        p = V2_1_ROOT / "backgrounds" / fname
        with Image.open(p) as im:
            mode = im.mode
            w, h = im.size
            arr = np.array(im.convert("RGBA"))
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
        nz_pct = round(100.0 * float(np.mean(arr[:, :, 3] > 5)), 2)
        layer_stats.append({"layer": tag, "filename": fname, "size": f"{w}x{h}", "mode": mode, "wrap_mae": mae, "wrap_max_diff": max_d, "opaque_or_translucent_pct": nz_pct})

        sm3 = np.array(Image.fromarray(fit_to_bg(rep3, (32, 38, 48))).resize((tile_w, tile_h), Image.Resampling.LANCZOS))
        y0 = 50 + idx * strip_h
        im3x.paste(Image.fromarray(sm3), (0, y0))
        d3x.line([(800, y0), (800, y0 + 18)], fill=(255, 80, 80), width=2)
        d3x.line([(800, y0 + tile_h - 18), (800, y0 + tile_h)], fill=(255, 80, 80), width=2)
        d3x.line([(1600, y0), (1600, y0 + 18)], fill=(255, 80, 80), width=2)
        d3x.line([(1600, y0 + tile_h - 18), (1600, y0 + tile_h)], fill=(255, 80, 80), width=2)
        d3x.text((12, y0 + tile_h + 6), f"Layer {tag}: {fname} | {w}x{h} {mode} | Wrap MAE={mae} | NonZeroAlpha={nz_pct}%", fill=(210, 235, 255))

    yc0 = 50 + 7 * strip_h
    im3x.paste(Image.fromarray(np.array(Image.fromarray(fit_to_bg(comp_3x, (32, 38, 48))).resize((tile_w, tile_h), Image.Resampling.LANCZOS))), (0, yc0))
    d3x.line([(800, yc0), (800, yc0 + 18)], fill=(255, 80, 80), width=2)
    d3x.line([(1600, yc0), (1600, yc0 + 18)], fill=(255, 80, 80), width=2)
    d3x.text((12, yc0 + tile_h + 6), "COMPOSITED LAYERS A..G (3x FULL 11520x1080 PARALLAX)", fill=(140, 255, 170))
    im3x.save(str(OUT_DIR / "audit_01_all_seven_layers_three_copy_wrap.png"))

    # Layer D seam + Crane 4 & Crane 1 clearance zoom (from y=160..660, x=3500..4200 on rep3 of Layer D)
    ld = np.array(Image.open(V2_1_ROOT / "backgrounds" / "bg_layer_d_distant_buildings_and_cranes.png").convert("RGBA"))
    ld_rep = np.hstack([ld, ld])
    ld_seam = fit_to_bg(ld_rep[140:680, 3440:4240], (30, 36, 46))
    im_lds = Image.fromarray(ld_seam).resize((1600, 1080), Image.Resampling.NEAREST)
    dlds = ImageDraw.Draw(im_lds)
    # x=3840 sits at offset 400 -> 800 in 2x zoom
    dlds.line([(800, 0), (800, 50)], fill=(255, 90, 90), width=3)
    dlds.line([(800, 1030), (800, 1080)], fill=(255, 90, 90), width=3)
    dlds.text((20, 16), "LAYER D BOUNDARY ZOOM (x=3440..4240, seam ticks at x=3840; Crane 4 -> Crane 1 clearance)", fill=(255, 220, 120))
    im_lds.save(str(OUT_DIR / "audit_02_layer_d_crane4_wrap_zoom.png"))

    # 3. Inspect all 13 regenerated materials + verify Bricks (20) & Marble (16) have 0 interior alpha holes!
    regen_items = json.loads((V2_1_ROOT / "metadata" / "regeneration_manifest.json").read_text(encoding="utf-8"))["items"]
    mat_stats = []
    sheet1_rows, sheet2_rows = [], []

    for i, item in enumerate(regen_items):
        rel = f"{item['bucket']}/{item['filename']}"
        p = V2_1_ROOT / rel
        with Image.open(p) as im:
            mode = im.mode
            w, h = im.size
            arr = np.array(im.convert("RGBA"))
        al = arr[:, :, 3]
        fg = al > 15
        clipped = bool(np.any(al[0, :] > 20) or np.any(al[-1, :] > 20) or np.any(al[:, 0] > 20) or np.any(al[:, -1] > 20))
        er = cv2.erode(fg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
        eb = fg & (~er)
        rgb = arr[:, :, :3]
        we = eb & (rgb[:, :, 0] >= 242) & (rgb[:, :, 1] >= 242) & (rgb[:, :, 2] >= 242)
        halo_pct = round(100.0 * float(we.sum()) / max(1, int(eb.sum())), 2)
        n_cc, lbl, st, _ = cv2.connectedComponentsWithStats((al > 10).astype(np.uint8), connectivity=8)
        tiny_cc = sum(1 for k in range(1, n_cc) if st[k, cv2.CC_STAT_AREA] < 10)
        large_cc = sum(1 for k in range(1, n_cc) if st[k, cv2.CC_STAT_AREA] >= 500)

        # Check enclosed transparent holes inside solid CCs (specifically catches hollow brick/marble corners!)
        inv_bg = (al <= 10).astype(np.uint8)
        n_holes, _, hole_st, _ = cv2.connectedComponentsWithStats(inv_bg, connectivity=4)
        # Exclude exterior background CCs touching image border; also detect U-shaped concave corner bites via convex hull solidity if bricks/marble
        interior_holes = 0
        for k in range(1, n_holes):
            bx, by, bw, bh, area = hole_st[k]
            if bx > 0 and by > 0 and (bx + bw) < w and (by + bh) < h and area >= 4:
                interior_holes += 1

        mat_stats.append({
            "rel_path": rel,
            "size": f"{w}x{h}",
            "mode": mode,
            "clipped": clipped,
            "halo_pct": halo_pct,
            "total_cc": int(n_cc - 1),
            "large_cc": int(large_cc),
            "tiny_cc": int(tiny_cc),
            "interior_holes": int(interior_holes),
        })

        # Render preview card on checkerboard (960 x 540 per card -> 2 columns -> 1920 wide sheets)
        vis = over_checker(arr, tile=32)
        sm = np.array(Image.fromarray(vis).resize((940, 528), Image.Resampling.LANCZOS))
        card = Image.new("RGB", (960, 575), (24, 28, 36))
        card.paste(Image.fromarray(sm), (10, 38))
        dc = ImageDraw.Draw(card)
        dc.text((12, 10), f"{i+1}. {rel} | {w}x{h} {mode} | CC={n_cc-1} | Tiny={tiny_cc} | Halo={halo_pct}% | Holes={interior_holes}", fill=(255, 225, 130))
        if i < 6:
            sheet1_rows.append(np.array(card))
        else:
            sheet2_rows.append(np.array(card))

    def pack_grid(cards, cols=2):
        while len(cards) % cols != 0:
            cards.append(np.full_like(cards[0], (24, 28, 36)))
        rows = [np.hstack(cards[k : k + cols]) for k in range(0, len(cards), cols)]
        return np.vstack(rows)

    Image.fromarray(pack_grid(sheet1_rows, 2)).save(str(OUT_DIR / "audit_03_regen_materials_sheet_1_of_2.png"))
    Image.fromarray(pack_grid(sheet2_rows, 2)).save(str(OUT_DIR / "audit_04_regen_materials_sheet_2_of_2.png"))

    # Detailed Bricks (20) & Marble (16) corner solidity check
    bm_panels = []
    for title, rel in [("INDIVIDUAL BRICKS (20)", "construction_materials/Individual bricks.png"), ("INDIVIDUAL MARBLE (16)", "rocks/Individual marble pieces.png")]:
        arr = np.array(Image.open(V2_1_ROOT / rel).convert("RGBA"))
        al = arr[:, :, 3] > 20
        n_cc, lbl, st, _ = cv2.connectedComponentsWithStats(al.astype(np.uint8), connectivity=8)
        vis = over_checker(arr, tile=24)
        im_v = Image.fromarray(vis)
        dv = ImageDraw.Draw(im_v)
        solidities = []
        for k in range(1, n_cc):
            bx, by, bw, bh, area = st[k]
            if area < 500:
                continue
            sol = round(float(area) / max(1, bw * bh), 3)
            solidities.append(sol)
            dv.rectangle([bx - 2, by - 2, bx + bw + 2, by + bh + 2], outline=(255, 60, 60), width=2)
            dv.text((bx + 4, by + 4), f"#{k} sol={sol}", fill=(255, 0, 0))
        sm = np.array(im_v.resize((1360, 765), Image.Resampling.LANCZOS))
        card = Image.new("RGB", (1380, 810), (22, 26, 34))
        card.paste(Image.fromarray(sm), (10, 36))
        ImageDraw.Draw(card).text((12, 10), f"{title} | Objects={len(solidities)} | MinBBoxFill={min(solidities)} (expected ~0.99-1.0 for intact bricks/slabs)", fill=(150, 255, 175))
        bm_panels.append(np.array(card))
    Image.fromarray(np.vstack(bm_panels)).save(str(OUT_DIR / "audit_05_bricks_and_marble_solidity.png"))

    report = {
        "v1_verified": f"{v1_ok}/{len(v1_m['output_hashes'])}",
        "v2_verified": f"{v2_ok}/{len(v2_m)}",
        "v2_1_integrity_manifest_verified": f"{v21_int_ok}/{len(v21_int)}",
        "v2_1_asset_manifest_verified": f"{v21_assets_ok}/{len(v21_assets)}",
        "unchanged_vs_v2_count": unchanged_vs_v2,
        "changed_vs_v2": changed_vs_v2,
        "granite_pile_sha256": gp_sha,
        "granite_terrain_texture_sha256": gt_sha,
        "granite_sha256_identical": gp_sha == gt_sha,
        "granite_policy_rule": policy["granite_duplicate_policy"]["flutter_integration_rule"],
        "layer_stats": layer_stats,
        "material_stats": mat_stats,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
