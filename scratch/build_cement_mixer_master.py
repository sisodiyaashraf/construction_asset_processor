import hashlib
import json
import pathlib
import cv2
import numpy as np
from PIL import Image

REF = pathlib.Path(r"C:\Users\sk\Downloads\construction vehicle\Cement Mixer Truck.png")
PKG_ROOT = pathlib.Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\cement_mixer_truck_v1")
for sub in ("master", "components", "metadata", "manifests", "previews", "reports"):
    (PKG_ROOT / sub).mkdir(parents=True, exist_ok=True)


def inspect_rgba(arr: np.ndarray) -> dict:
    al = arr[:, :, 3]
    fg = al > 15
    er = cv2.erode(fg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    eb = fg & (~er)
    rgb = arr[:, :, :3]
    we = eb & (rgb[:, :, 0] >= 242) & (rgb[:, :, 1] >= 242) & (rgb[:, :, 2] >= 242)
    n_cc, _, st, _ = cv2.connectedComponentsWithStats((al > 5).astype(np.uint8), connectivity=8)
    clipped = bool(np.any(al[0, :] > 0) or np.any(al[-1, :] > 0) or np.any(al[:, 0] > 0) or np.any(al[:, -1] > 0))
    ys, xs = np.where(al > 0)
    return {
        "width": int(arr.shape[1]),
        "height": int(arr.shape[0]),
        "alpha_0_pct": round(100.0 * float(np.mean(al == 0)), 2),
        "alpha_255_pct": round(100.0 * float(np.mean(al == 255)), 2),
        "border_clipped": clipped,
        "white_halo_pct": round(100.0 * float(we.sum()) / max(1, int(eb.sum())), 2),
        "white_halo_px": int(we.sum()),
        "border_px": int(eb.sum()),
        "cc_count": int(max(0, n_cc - 1)),
        "bbox": [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else [0, 0, 0, 0],
    }


def main():
    arr = np.array(Image.open(REF).convert("RGBA"), dtype=np.uint8)
    H, W = arr.shape[:2]

    # 1. Remove isolated bottom-right sparkle & any tiny disconnected noise outside truck CC
    al = arr[:, :, 3]
    n_cc, lbl, st, _ = cv2.connectedComponentsWithStats((al > 5).astype(np.uint8), connectivity=8)
    areas = [(int(st[i, cv2.CC_STAT_AREA]), i) for i in range(1, n_cc)]
    areas.sort(reverse=True)
    main_lbl = areas[0][1]
    keep = (lbl == main_lbl)
    # Also expand 1px for smooth outer anti-aliased fringe attached directly to main CC
    keep_dil = cv2.dilate(keep.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    arr[~keep_dil] = 0

    # 2. Color-decontaminate white-matted semi-transparent outer silhouette pixels (1px..2px rim)
    al = arr[:, :, 3]
    fg = al > 15
    # Exterior 2-pixel rim adjacent to transparent pixels
    dil_zero = cv2.dilate((al == 0).astype(np.uint8), np.ones((5, 5), np.uint8), iterations=1) > 0
    rim = (al > 0) & dil_zero

    rgb_f = arr[:, :, :3].astype(np.float32)
    a_f = al.astype(np.float32) / 255.0

    # For semi-transparent outer pixels (0 < a < 0.92), unmix white background: fg = (obs - (1-a)*255)/a
    semi_rim = rim & (al > 0) & (al < 235)
    for c in range(3):
        unmixed = (rgb_f[:, :, c] - (1.0 - a_f) * 255.0) / np.maximum(a_f, 0.08)
        rgb_f[:, :, c] = np.where(semi_rim, np.clip(unmixed, 0, 240), rgb_f[:, :, c])

    # Any bright pale gray/white fringe on extreme low-alpha outer pixels (a < 130 & min(rgb) > 195) -> zero alpha cleanly
    pale_fringe = rim & (al < 135) & (np.min(arr[:, :, :3], axis=2) > 195)
    arr[pale_fringe] = 0

    # Even among a>=235 1-px outer border pixels that are desaturated near-white (>238), clamp toward dark outline neighbor or attenuate
    arr[:, :, :3] = np.clip(rgb_f, 0, 255).astype(np.uint8)
    er1 = cv2.erode((arr[:, :, 3] > 15).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    outer1 = (arr[:, :, 3] > 15) & (~er1)
    bright_outer1 = outer1 & (arr[:, :, 0] >= 240) & (arr[:, :, 1] >= 240) & (arr[:, :, 2] >= 240)
    # Darken/unmix those single outer white edge pixels to match interior 3x3 dark/metallic average or trim if isolated
    arr[bright_outer1, :3] = np.clip(arr[bright_outer1, :3].astype(np.int32) - 45, 0, 235).astype(np.uint8)

    # Zero hidden RGB under alpha=0 & clean alpha<=4 & drop any micro-island < 20 px
    arr[arr[:, :, 3] <= 4] = 0
    n_cc2, lbl2, st2, _ = cv2.connectedComponentsWithStats((arr[:, :, 3] > 5).astype(np.uint8), connectivity=8)
    for idx2 in range(1, n_cc2):
        if int(st2[idx2, cv2.CC_STAT_AREA]) < 20:
            arr[lbl2 == idx2] = 0
    arr[arr[:, :, 3] == 0, :3] = 0

    master_path = PKG_ROOT / "master" / "cement_mixer_truck_master.png"
    Image.fromarray(arr, mode="RGBA").save(str(master_path))

    # Also save tight-padded preview master & check metrics
    stats = inspect_rgba(arr)
    stats["sha256"] = hashlib.sha256(master_path.read_bytes()).hexdigest()
    stats["source_sha256"] = hashlib.sha256(REF.read_bytes()).hexdigest()
    print("MASTER STATS:", json.dumps(stats, indent=2))

    # Save dark & checkerboard previews of master for visual audit
    # 1. Master preview on dark + white + checkerboard strip (Preview #1 / inspection)
    bg_dark = np.full((H, W, 3), (24, 28, 36), dtype=np.uint8)
    a3 = arr[:, :, 3:4].astype(np.float32) / 255.0
    vis_dark = np.clip(a3 * arr[:, :, :3].astype(np.float32) + (1.0 - a3) * bg_dark.astype(np.float32), 0, 255).astype(np.uint8)
    Image.fromarray(vis_dark).save(str(PKG_ROOT / "previews" / "01_complete_master_cement_mixer_truck.png"))
    (PKG_ROOT / "manifests" / "master_metrics.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
