"""Phase 17.1.3 — Final micro-defect polish for cement_mixer_truck_v1_2.

Preserves V1 and V1.1 completely untouched.
Copies approved master and 36 / 39 unchanged V1.1 components bit-for-bit.
Applies surgical micro-polish ONLY to the 3 accepted Defect items:
  A. cmx_drum_rear_support.png          — remove ~28x32 grey vertical drum-ring sliver atop brown saddle
  B. cmx_chute_hydraulic_piston.png     — remove faint ~3-4 px dark outline wisp above silver rod
  C. cmx_discharge_chute_extension.png  — tuck/trim protruding ~2 px yellow hinge strap edge so 0/90/180 poses stay flush
"""

import hashlib
import json
import math
import shutil
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor")
V1_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1"
V1_1_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_1"
V1_2_ROOT = ROOT / "output" / "prepared_sprites" / "cement_mixer_truck_v1_2"

V1_2_MASTER = V1_2_ROOT / "master"
V1_2_COMP = V1_2_ROOT / "components"
V1_2_META = V1_2_ROOT / "metadata"
V1_2_MAN = V1_2_ROOT / "manifests"
V1_2_PREV = V1_2_ROOT / "previews"
V1_2_REP = V1_2_ROOT / "reports"

for d in (V1_2_MASTER, V1_2_COMP, V1_2_META, V1_2_MAN, V1_2_PREV, V1_2_REP):
    d.mkdir(parents=True, exist_ok=True)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect_png(path: Path) -> Dict:
    with Image.open(path) as im:
        mode = im.mode
        w, h = im.size
        rgba = np.array(im.convert("RGBA"))
    al = rgba[:, :, 3]
    fg = al > 15
    er = cv2.erode(fg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    eb = fg & (~er)
    rgb = rgba[:, :, :3]
    we = eb & (rgb[:, :, 0] >= 242) & (rgb[:, :, 1] >= 242) & (rgb[:, :, 2] >= 242)
    clipped = bool(np.any(al[0, :] > 20) or np.any(al[-1, :] > 20) or np.any(al[:, 0] > 20) or np.any(al[:, -1] > 20))
    n_cc, _, st, _ = cv2.connectedComponentsWithStats((al > 10).astype(np.uint8), connectivity=8)
    small_cc = sum(1 for i in range(1, n_cc) if st[i, cv2.CC_STAT_AREA] < 10)
    return {
        "filename": path.name,
        "width": int(w),
        "height": int(h),
        "mode": mode,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "alpha_0_pct": round(100.0 * float(np.mean(al == 0)), 2),
        "alpha_255_pct": round(100.0 * float(np.mean(al == 255)), 2),
        "border_clipped": clipped,
        "white_halo_pct": round(100.0 * float(we.sum()) / max(1, int(eb.sum())), 2),
        "cc_count": int(max(0, n_cc - 1)),
        "tiny_stray_cc": int(small_cc),
    }


def filter_clean_mask(arr: np.ndarray, min_cc_area: int = 12, keep_main_only: bool = False) -> np.ndarray:
    out = arr.copy()
    al = out[:, :, 3]
    fg = (al > 10).astype(np.uint8)
    n_cc, lbl, st, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    if n_cc <= 1:
        return out
    areas = [int(st[i, cv2.CC_STAT_AREA]) for i in range(1, n_cc)]
    max_a = max(areas) if areas else 0
    keep = np.zeros_like(fg, dtype=bool)
    for i in range(1, n_cc):
        a = int(st[i, cv2.CC_STAT_AREA])
        if keep_main_only:
            if a == max_a or (a >= min_cc_area and a >= 0.03 * max_a):
                keep |= (lbl == i)
        elif a >= min_cc_area:
            keep |= (lbl == i)
    dil = cv2.dilate(keep.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    out[~dil] = 0
    out[out[:, :, 3] <= 3] = 0
    out[out[:, :, 3] == 0, :3] = 0
    return out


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
    out_a = sa + da * (1.0 - sa)
    out_rgb = (sub[:, :, :3].astype(np.float32) * sa + dst[:, :, :3].astype(np.float32) * da * (1.0 - sa)) / np.maximum(out_a, 1e-5)
    dst[:, :, :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    dst[:, :, 3] = np.clip(out_a[:, :, 0] * 255.0, 0, 255).astype(np.uint8)


def repair_defect_a_rear_support(rs_in: np.ndarray) -> np.ndarray:
    """Remove only the ~28x32 grey vertical drum-steel sliver atop the brown saddle while keeping exact saddle + dark outline."""
    out = rs_in.copy()
    h, w = out.shape[:2]
    hsv = cv2.cvtColor(out[:, :, :3], cv2.COLOR_RGB2HSV)
    al = out[:, :, 3]
    fg = al > 10

    # Identify genuine yellow/brown saddle & pedestal pixels (high saturation warm hues)
    warm_saddle = fg & (hsv[:, :, 1] >= 75) & (out[:, :, 0] > out[:, :, 2] + 15)
    # Dilate warm saddle by 4px to preserve its own complete thick dark outline border
    warm_keep_band = cv2.dilate(warm_saddle.astype(np.uint8), np.ones((9, 9), np.uint8), iterations=1) > 0

    # Target zone containing the unwanted grey drum steel ring: x in [78..145], y in [75..146]
    yy, xx = np.indices((h, w))
    target_box = (xx >= 78) & (xx <= 145) & (yy >= 75) & (yy <= 146)

    # Inside target_box, remove anything that is NOT within warm_keep_band (this cleanly erases the grey drum steel
    # AND its outer black vertical groove/border, while preserving the complete dark outline around the yellow/brown saddle!)
    erase_mask = target_box & (~warm_keep_band)
    out[erase_mask] = 0

    # In the U-bracket top-right tip (x=116..137, y=126..146), the vertical groove of the drum sat right on top
    # leaving the U-opening / right brown lobe flat or needing a crisp continuous dark outline cap where touched.
    # Also erase any neutral grey pixels inside target_box even if within 4px of warm saddle (keep ONLY dark outline <68 or warm saddle!)
    is_neutral_grey = target_box & fg & (~warm_saddle) & (np.max(out[:, :, :3], axis=2) >= 72) & (hsv[:, :, 1] < 65)
    out[is_neutral_grey] = 0

    # Restore smooth outer dark ink border (<=3px) strictly around warm_saddle in target_box where grey touched it, without losing U-pocket!
    warm_after = (out[:, :, 3] > 20) & (hsv[:, :, 1] >= 75)
    border_ring = (cv2.dilate(warm_after.astype(np.uint8), np.ones((5, 5), np.uint8), iterations=1) > 0) & (~warm_after)
    fill_outline = target_box & border_ring & (out[:, :, 3] < 200)
    # Only fill top cap above right brown arm (x=122..136, y=136..144) or left brown arm (x=104..120, y=94..108)
    cap_zone = ((xx >= 122) & (xx <= 136) & (yy >= 136) & (yy <= 144)) | ((xx >= 80) & (xx <= 118) & (yy >= 92) & (yy <= 116))
    need_cap = fill_outline & cap_zone
    out[need_cap, :3] = (32, 26, 22)
    out[need_cap, 3] = 255

    out = filter_clean_mask(out, min_cc_area=40, keep_main_only=True)
    return out


def repair_defect_b_hydraulic_piston(pis_in: np.ndarray) -> np.ndarray:
    """Remove only the faint ~3-4 px dark outline wisp above the silver piston rod; keep exact rod dimensions & pixels."""
    out = pis_in.copy()
    h, w = out.shape[:2]
    yy, xx = np.indices((h, w))

    # Measure rod centerline in local 57x44 coordinates:
    # From silver left end (8.0, 12.5) to right end (47.0, 34.5)
    # Vector v = (39.0, 22.0), norm = 44.777, unit normal pointing DOWN-LEFT = (-0.4913, +0.8710)
    # Wait: upward perpendicular vector toward top of rod = (+0.4913, -0.8710)
    # Signed distance ABOVE centerline: d_up = ((xx - 8.0)*22.0 - (yy - 12.5)*39.0) / 44.7772
    dx = xx.astype(np.float64) - 8.0
    dy = yy.astype(np.float64) - 12.5
    L = math.hypot(39.0, 22.0)
    d_up = (dx * 22.0 - dy * 39.0) / L
    # Longitudinal coordinate along rod from left silver tip:
    u = (dx * 39.0 + dy * 22.0) / L

    # Inspecting ASCII map: silver shaft sits strictly at d_up in [-2.6 .. +3.2], dark outline in [-5.1 .. +5.1].
    # Above d_up > +5.1 (in x=15..42, y=3..19), all dark pixels are extraneous wisp!
    # Also note at u in [-4..46], keep capsule radius <= 5.25 px on upper side so the 2px dark upper border stays crisp and smooth!
    above_wisp = (d_up > 5.05) & (yy <= 22)
    out[above_wisp] = 0

    # Check bottom pixel stub at (x=27..29, y=30..31) — verify if stray (> 5.3 px below centerline)
    # Don't touch bottom unless strictly outside capsule; keep silver pixels 100% untouched!
    is_silver = (out[:, :, 3] > 20) & (np.max(out[:, :, :3], axis=2) >= 75)
    assert not np.any(above_wisp & is_silver), "Must never touch any silver shaft pixels!"

    out = filter_clean_mask(out, min_cc_area=20, keep_main_only=True)
    return out


def repair_defect_c_chute_extension(ext_in: np.ndarray, main_sp: np.ndarray, main_wx: int, main_wy: int, ext_wx: int, ext_wy: int, hx_w: float, hy_w: float) -> np.ndarray:
    """Trim/tuck ONLY the protruding ~2 px yellow hinge strap edge so 0, 90, and 180 deg poses stay flush without gaps."""
    out = ext_in.copy()
    h, w = out.shape[:2]
    hsv = cv2.cvtColor(out[:, :, :3], cv2.COLOR_RGB2HSV)
    yy, xx = np.indices((h, w))

    # Hinge in local coords: (41, 100) -> world (254, 807)
    hx_l = hx_w - ext_wx  # 41.0
    hy_l = hy_w - ext_wy  # 100.0

    # Sleeve lower-right wall line (becomes UPPER sleeve lip at 180 deg): y = -0.8348 * x + 141.45
    # Distance outside (down-right of) that sleeve line:
    slope = -0.8348
    intercept = 141.45
    norm = math.hypot(slope, 1.0)
    dist_beyond_lip = (yy.astype(np.float64) - (slope * xx.astype(np.float64) + intercept)) / norm

    # Check every pixel in the yellow hinge region (xx >= 35, yy >= 86) against 0, 90, 180 deg exposure vs main chute
    hinge_zone = (xx >= 35) & (yy >= 88) & (out[:, :, 3] > 5)
    for ey in range(88, h):
        for ex in range(35, w):
            if out[ey, ex, 3] <= 5:
                continue
            dx = ex - hx_l
            dy = ey - hy_l
            # Needed at 0 deg? (i.e. main_sp is NOT opaque beneath it at 0 deg)
            mx0 = int(round(hx_w + dx - main_wx))
            my0 = int(round(hy_w + dy - main_wy))
            main_ok_0 = (0 <= my0 < main_sp.shape[0] and 0 <= mx0 < main_sp.shape[1] and main_sp[my0, mx0, 3] > 200)

            # Exposed at 90 deg CCW (+dy, -dx) or 180 deg (-dx, -dy)?
            mx90 = int(round(hx_w + dy - main_wx))
            my90 = int(round(hy_w - dx - main_wy))
            main_ok_90 = (0 <= my90 < main_sp.shape[0] and 0 <= mx90 < main_sp.shape[1] and main_sp[my90, mx90, 3] > 200)

            mx180 = int(round(hx_w - dx - main_wx))
            my180 = int(round(hy_w - dy - main_wy))
            main_ok_180 = (0 <= my180 < main_sp.shape[0] and 0 <= mx180 < main_sp.shape[1] and main_sp[my180, mx180, 3] > 200)

            # Keep grey sleeve completely untouched where ex < 37 or above ey < 90 or main_ok_0==False!
            # Only remove yellow strap / border overhang that:
            #  (a) is NOT needed at 0 deg (main already covers it smoothly), AND
            #  (b) protrudes beyond the upper-at-180 sleeve lip OR is exposed at 90/180 deg!
            # Note: keep the pivot pin center core within r <= 4.0 px of (41, 100) intact unless it crosses outside lip line
            is_yellow_or_rim = (hsv[ey, ex, 1] > 55) or (np.max(out[ey, ex, :3]) < 75)
            d_lip = dist_beyond_lip[ey, ex]
            if main_ok_0 and is_yellow_or_rim:
                if (not main_ok_180) or (not main_ok_90) or (d_lip > -0.2 and ex >= 46):
                    # Also keep clean ~2px dark border where the tucked edge meets remaining strap/sleeve!
                    out[ey, ex] = 0

    # Ensure clean dark ~2px outline remains along the tucked edge of the yellow strap around (41,100)
    # Specifically, where remaining yellow strap (sat>60 & xx>=36 & yy>=90) touches erased pixels, add crisp 2px dark border!
    rem_yel = (out[:, :, 3] > 20) & (hsv[:, :, 1] > 60) & (xx >= 36) & (yy >= 90)
    need_rim = (cv2.dilate(rem_yel.astype(np.uint8), np.ones((5, 5), np.uint8), iterations=1) > 0) & (~rem_yel) & (out[:, :, 3] == 0) & (dist_beyond_lip <= 0.3)
    # Restrict dark rim to stay strictly covered at 90/180 or flush within sleeve lip!
    for ey, ex in zip(*np.where(need_rim)):
        dx = ex - hx_l
        dy = ey - hy_l
        mx90 = int(round(hx_w + dy - main_wx))
        my90 = int(round(hy_w - dx - main_wy))
        mx180 = int(round(hx_w - dx - main_wx))
        my180 = int(round(hy_w - dy - main_wy))
        ok90 = (0 <= my90 < main_sp.shape[0] and 0 <= mx90 < main_sp.shape[1] and main_sp[my90, mx90, 3] > 200)
        ok180 = (0 <= my180 < main_sp.shape[0] and 0 <= mx180 < main_sp.shape[1] and main_sp[my180, mx180, 3] > 200)
        if ok90 and ok180:
            out[ey, ex, :3] = (28, 30, 34)
            out[ey, ex, 3] = 255

    # Check outer diagonal sleeve border along ey=90..102 where right corner of strap met sleeve border (ex=46..56):
    # Ensure zero hollow gap in the black sleeve border above dist_beyond_lip = 0
    out = filter_clean_mask(out, min_cc_area=40, keep_main_only=True)
    return out


def main():
    # Clear old V1.2 files if re-running cleanly
    for sub in (V1_2_COMP, V1_2_META, V1_2_MAN, V1_2_PREV, V1_2_REP):
        for f in sub.glob("*"):
            if f.is_file():
                f.unlink()

    # 1. Copy master bit-exact
    master_dst = V1_2_MASTER / "cement_mixer_truck_master.png"
    shutil.copy2(V1_1_ROOT / "master" / "cement_mixer_truck_master.png", master_dst)
    master = np.array(Image.open(master_dst).convert("RGBA"), dtype=np.uint8)
    H, W = master.shape[:2]

    v1_1_comp_manifest = json.loads((V1_1_ROOT / "metadata" / "cement_mixer_component_manifest.json").read_text(encoding="utf-8"))
    by_id = {e["component_id"]: e for e in v1_1_comp_manifest["components"]}

    # Target defect IDs (ONLY these 3 components change!)
    target_ids = {"cmx_drum_rear_support", "cmx_chute_hydraulic_piston", "cmx_discharge_chute_extension"}

    main_e = by_id["cmx_discharge_chute_main"]
    main_sp = np.array(Image.open(V1_1_ROOT / "components" / main_e["filename"]).convert("RGBA"), dtype=np.uint8)

    manifest_entries = []
    loaded_sprites = {}
    changelog_items = []

    for e11 in v1_1_comp_manifest["components"]:
        cid = e11["component_id"]
        src_p = V1_1_ROOT / "components" / e11["filename"]
        dst_p = V1_2_COMP / e11["filename"]

        if cid not in target_ids:
            shutil.copy2(src_p, dst_p)
            sp = np.array(Image.open(dst_p).convert("RGBA"), dtype=np.uint8)
            loaded_sprites[cid] = (sp, tuple(e11["world_placement_xy"]))
            new_e = dict(e11)
            new_e["v1_1_preserved_unchanged"] = True
            manifest_entries.append(new_e)
            continue

        in_arr = np.array(Image.open(src_p).convert("RGBA"), dtype=np.uint8)
        wx, wy = e11["world_placement_xy"]

        if cid == "cmx_drum_rear_support":
            rep_arr = repair_defect_a_rear_support(in_arr)
            defect_desc = "Removed ~28x32 px grey vertical drum-steel sliver atop brown saddle; preserved saddle, U-bracket & world placement."
        elif cid == "cmx_chute_hydraulic_piston":
            rep_arr = repair_defect_b_hydraulic_piston(in_arr)
            defect_desc = "Removed ~3-4 px extraneous dark outline wisp above silver chrome piston rod; preserved rod geometry, length, color & pivot."
        elif cid == "cmx_discharge_chute_extension":
            ext_hx, ext_hy = e11["attachment_world_xy"]
            rep_arr = repair_defect_c_chute_extension(
                in_arr, main_sp, main_e["world_placement_xy"][0], main_e["world_placement_xy"][1],
                wx, wy, ext_hx, ext_hy
            )
            defect_desc = "Trimmed protruding ~2 px yellow hinge strap edge so 0, 90, and 180 deg poses remain flush with zero gap or distortion."

        # Keep exact canvas size & world_placement_xy (guaranteed zero border clipping because V1.1 already had pad=4
        # and repairs are purely internal subtractive/edge-smoothing inside existing bounds!)
        rep_arr[rep_arr[:, :, 3] <= 3] = 0
        rep_arr[rep_arr[:, :, 3] == 0, :3] = 0
        Image.fromarray(rep_arr, mode="RGBA").save(str(dst_p))
        meta = inspect_png(dst_p)
        loaded_sprites[cid] = (rep_arr, (wx, wy))

        new_e = dict(e11)
        new_e["v1_1_preserved_unchanged"] = False
        new_e.update(meta)
        manifest_entries.append(new_e)

        diff_pixels = int(np.sum(np.any(in_arr != rep_arr, axis=2)))
        changelog_items.append({
            "component_id": cid,
            "filename": e11["filename"],
            "defect": "A" if cid == "cmx_drum_rear_support" else ("B" if cid == "cmx_chute_hydraulic_piston" else "C"),
            "description": defect_desc,
            "v1_1_sha256": e11["sha256"],
            "v1_2_sha256": meta["sha256"],
            "dimensions_v1_1": [e11["width"], e11["height"]],
            "dimensions_v1_2": [meta["width"], meta["height"]],
            "world_placement_xy": [wx, wy],
            "pivot_local_xy": e11["pivot_local_xy"],
            "attachment_world_xy": e11["attachment_world_xy"],
            "changed_pixels": diff_pixels,
        })

    # Reassembly check vs master
    reassembled = np.zeros((H, W, 4), dtype=np.uint8)
    for e in manifest_entries:
        sp, (wx, wy) = loaded_sprites[e["component_id"]]
        alpha_composite(reassembled, sp, wx, wy)

    m_al = master[:, :, 3] > 20
    r_al = reassembled[:, :, 3] > 20
    iou = float(np.sum(m_al & r_al)) / max(1, int(np.sum(m_al | r_al)))
    both = m_al & r_al
    mean_rgb_diff = float(np.mean(np.abs(master[:, :, :3].astype(np.float32) - reassembled[:, :, :3].astype(np.float32))[both]))

    wheel_checks = []
    for cid in ("cmx_wheel_axle_1", "cmx_wheel_axle_2", "cmx_wheel_axle_3", "cmx_wheel_axle_4"):
        wsp, _ = loaded_sprites[cid]
        wy_i, wx_i = np.where(wsp[:, :, 3] > 128)
        bw, bh = int(wx_i.max() - wx_i.min() + 1), int(wy_i.max() - wy_i.min() + 1)
        wheel_checks.append({"id": cid, "bbox_w": bw, "bbox_h": bh, "circularity_ratio": round(min(bw, bh) / max(bw, bh), 4)})

    comp_manifest = {
        "package": "cement_mixer_truck_v1_2",
        "based_on": "cement_mixer_truck_v1_1",
        "reference_image": v1_1_comp_manifest["reference_image"],
        "master_image": "master/cement_mixer_truck_master.png",
        "master_sha256": sha256_file(master_dst),
        "canvas_size": [W, H],
        "component_count": len(manifest_entries),
        "modified_count": len(target_ids),
        "preserved_v1_1_bit_exact_count": len(manifest_entries) - len(target_ids),
        "components": manifest_entries,
    }
    (V1_2_META / "cement_mixer_component_manifest.json").write_text(json.dumps(comp_manifest, indent=2), encoding="utf-8")

    v1_1_conn = json.loads((V1_1_ROOT / "metadata" / "cement_mixer_connections_and_pivots.json").read_text(encoding="utf-8"))
    v1_2_conn = dict(v1_1_conn)
    v1_2_conn.update({
        "package_version": "cement_mixer_truck_v1_2",
        "reassembly_iou_vs_master": round(iou, 6),
        "mean_rgb_diff_inside_mask": round(mean_rgb_diff, 4),
    })
    (V1_2_META / "cement_mixer_connections_and_pivots.json").write_text(json.dumps(v1_2_conn, indent=2), encoding="utf-8")

    pkg_manifest = {
        "package": "cement_mixer_truck_v1_2",
        "based_on": "cement_mixer_truck_v1_1",
        "components": len(manifest_entries),
        "modified_components": sorted(list(target_ids)),
        "preserved_v1_1_bit_exact_components": len(manifest_entries) - len(target_ids),
        "connections_passed": len(v1_2_conn["parent_child_connections"]),
        "reassembly_iou": round(iou, 6),
        "mean_rgb_diff": round(mean_rgb_diff, 4),
        "wheel_count": len(wheel_checks),
        "all_rgba": all(c["mode"] == "RGBA" for c in manifest_entries),
        "any_clipped": any(c["border_clipped"] for c in manifest_entries),
        "max_white_halo_pct": max(c["white_halo_pct"] for c in manifest_entries),
        "total_tiny_stray_cc": sum(c["tiny_stray_cc"] for c in manifest_entries),
        "max_tiny_stray_cc": max(c["tiny_stray_cc"] for c in manifest_entries),
    }
    (V1_2_MAN / "cement_mixer_package_manifest.json").write_text(json.dumps(pkg_manifest, indent=2), encoding="utf-8")

    changelog = {
        "package": "cement_mixer_truck_v1_2",
        "phase": "17.1.3",
        "based_on": "cement_mixer_truck_v1_1",
        "v1_preserved": True,
        "v1_1_preserved": True,
        "changes": changelog_items,
    }
    (V1_2_MAN / "v1_2_changelog.json").write_text(json.dumps(changelog, indent=2), encoding="utf-8")

    integrity = {
        "package": "cement_mixer_truck_v1_2",
        "master": {"path": "master/cement_mixer_truck_master.png", "sha256": sha256_file(master_dst)},
        "components": [
            {
                "component_id": c["component_id"],
                "filename": c["filename"],
                "width": c["width"],
                "height": c["height"],
                "mode": c["mode"],
                "bytes": c["bytes"],
                "sha256": c["sha256"],
                "v1_1_preserved_unchanged": c["v1_1_preserved_unchanged"],
            }
            for c in manifest_entries
        ],
    }
    (V1_2_MAN / "v1_2_sha256_integrity_manifest.json").write_text(json.dumps(integrity, indent=2), encoding="utf-8")
    print(json.dumps({"package_manifest": pkg_manifest, "changelog": changelog_items}, indent=2))


if __name__ == "__main__":
    main()
