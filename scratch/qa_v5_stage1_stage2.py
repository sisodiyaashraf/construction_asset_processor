import hashlib
import json
import math
from pathlib import Path
from typing import Dict, List

import cv2
import numpy as np
from PIL import Image

V5_ROOT = Path(r"C:\Users\sk\Desktop\construction_asset_processor\output\prepared_sprites\mobile_crane_v5")
COMP_DIR = V5_ROOT / "components"
META_DIR = V5_ROOT / "metadata"
QA_TMP = Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\v5_qa")
QA_TMP.mkdir(parents=True, exist_ok=True)


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def checker_bg(w: int, h: int, cell: int = 12) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    c = ((xx // cell) + (yy // cell)) % 2 == 0
    bg = np.empty((h, w, 3), dtype=np.uint8)
    bg[c] = (46, 50, 58)
    bg[~c] = (34, 37, 44)
    return bg


def fit_checker(rgba: np.ndarray) -> np.ndarray:
    h, w = rgba.shape[:2]
    bg = checker_bg(w, h).astype(np.float32)
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg = rgba[:, :, :3].astype(np.float32)
    return np.clip(a * fg + (1.0 - a) * bg, 0, 255).astype(np.uint8)


def inspect_file(p: Path) -> Dict:
    with Image.open(p) as im:
        orig_mode = im.mode
        w, h = im.size
        rgba = np.array(im.convert("RGBA"), dtype=np.uint8)
    al = rgba[:, :, 3]
    rgb = rgba[:, :, :3]
    fg = al > 15
    er = cv2.erode(fg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    eb = fg & (~er)
    we = eb & (rgb[:, :, 0] >= 242) & (rgb[:, :, 1] >= 242) & (rgb[:, :, 2] >= 242)

    n_cc, lbl, st, _ = cv2.connectedComponentsWithStats((al > 15).astype(np.uint8), connectivity=8)
    cc_areas = sorted([int(st[i, cv2.CC_STAT_AREA]) for i in range(1, n_cc)], reverse=True)

    # Check if top/bottom/left/right border pixels contain foreground
    border_clipped = bool(np.any(al[0, :] > 20) or np.any(al[-1, :] > 20) or np.any(al[:, 0] > 20) or np.any(al[:, -1] > 20))

    # Check residual background white/near-white opaque pixels near outer boundary
    return {
        "filename": p.name,
        "exists": True,
        "mode": orig_mode,
        "width": w,
        "height": h,
        "bytes": p.stat().st_size,
        "sha256": sha256_file(p),
        "alpha_0_pct": round(100.0 * float(np.mean(al == 0)), 2),
        "alpha_255_pct": round(100.0 * float(np.mean(al == 255)), 2),
        "border_clipped": border_clipped,
        "white_halo_pct": round(100.0 * float(we.sum()) / max(1, int(eb.sum())), 2),
        "cc_count": len(cc_areas),
        "cc_top5_areas": cc_areas[:5],
    }


def make_inspect_sheet(title: str, files: List[Path], records: Dict[str, Dict], out_path: Path, cols: int = 3, tile_w: int = 520, tile_h: int = 340) -> None:
    rows = int(math.ceil(len(files) / cols))
    pad = 18
    W = cols * (tile_w + pad) + pad
    H = 66 + rows * (tile_h + 52 + pad) + pad
    sheet = np.full((H, W, 3), (18, 20, 26), dtype=np.uint8)
    cv2.putText(sheet, title, (18, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.78, (240, 245, 252), 2, cv2.LINE_AA)
    for idx, p in enumerate(files):
        r, c = divmod(idx, cols)
        x0 = pad + c * (tile_w + pad)
        y0 = 66 + r * (tile_h + 52 + pad)
        rgba = np.array(Image.open(p).convert("RGBA"), dtype=np.uint8)
        sh, sw = rgba.shape[:2]
        sc = min((tile_w - 16) / max(1, sw), (tile_h - 16) / max(1, sh))
        nw, nh = max(1, int(round(sw * sc))), max(1, int(round(sh * sc)))
        resized = np.array(Image.fromarray(rgba, mode="RGBA").resize((nw, nh), Image.Resampling.LANCZOS))
        tile = checker_bg(tile_w, tile_h)
        ox = (tile_w - nw) // 2
        oy = (tile_h - nh) // 2
        fg_rgb = fit_checker(resized)
        # Composite onto tile checkerboard smoothly using resized alpha
        a = resized[:, :, 3:4].astype(np.float32) / 255.0
        sub_bg = tile[oy : oy + nh, ox : ox + nw].astype(np.float32)
        comp = np.clip(a * resized[:, :, :3].astype(np.float32) + (1.0 - a) * sub_bg, 0, 255).astype(np.uint8)
        tile[oy : oy + nh, ox : ox + nw] = cv2.cvtColor(comp, cv2.COLOR_RGB2BGR)
        cv2.rectangle(tile, (ox, oy), (ox + nw - 1, oy + nh - 1), (85, 130, 185), 1)
        sheet[y0 : y0 + tile_h, x0 : x0 + tile_w] = tile
        rec = records[p.name]
        l1 = f"{p.name} ({sw}x{sh}, {rec['mode']})"
        l2 = f"a0={rec['alpha_0_pct']}% a255={rec['alpha_255_pct']}% cc={rec['cc_count']} halo={rec['white_halo_pct']}% sha={rec['sha256'][:10]}"
        cv2.putText(sheet, l1, (x0 + 2, y0 + tile_h + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (190, 225, 255), 1, cv2.LINE_AA)
        cv2.putText(sheet, l2, (x0 + 2, y0 + tile_h + 40), cv2.FONT_HERSHEY_SIMPLEX, 0.41, (160, 180, 195), 1, cv2.LINE_AA)
    cv2.imwrite(str(out_path), sheet)


def main() -> None:
    files = sorted(COMP_DIR.glob("*.png"))
    recs = [inspect_file(p) for p in files]
    rec_map = {r["filename"]: r for r in recs}

    # Find any exact duplicate hashes
    by_hash: Dict[str, List[str]] = {}
    for r in recs:
        by_hash.setdefault(r["sha256"], []).append(r["filename"])
    dups = {h: names for h, names in by_hash.items() if len(names) > 1}

    inv = {
        "component_count": len(recs),
        "duplicate_sha256_groups": dups,
        "records": recs,
    }
    (QA_TMP / "stage1_inventory.json").write_text(json.dumps(inv, indent=2), encoding="utf-8")

    # Group inspection sheets for thorough human/visual audit
    g_carrier = [p for p in files if p.name.startswith("v5_wheel_") or p.name.startswith("v5_carrier_") or p.name == "v5_driver_cabin.png"]
    g_upper = [p for p in files if p.name in ("v5_slewing_platform.png", "v5_rotating_superstructure.png", "v5_upper_operator_cabin.png", "v5_counterweight.png", "v5_counterweight_tray.png", "v5_winch_platform.png", "v5_superstructure_handrail.png")]
    g_boom_hyd = [p for p in files if p.name.startswith("v5_boom_") or p.name.startswith("v5_luffing_") or p.name.startswith("v5_hydraulic_")]
    g_winch_outr = [p for p in files if p.name in ("v5_winch_drum.png", "v5_cable_attachment.png", "v5_hook_block.png", "v5_lifting_hook.png") or p.name.startswith("v5_outrigger_")]

    make_inspect_sheet("STAGE 2 AUDIT: CARRIER, CABIN & 5 WHEELS (Checkerboard RGBA Inspection)", g_carrier, rec_map, QA_TMP / "inspect_group_1_carrier.png", cols=4)
    make_inspect_sheet("STAGE 2 AUDIT: UPPER STRUCTURE & OPERATOR CABIN", g_upper, rec_map, QA_TMP / "inspect_group_2_upper.png", cols=3)
    make_inspect_sheet("STAGE 2 AUDIT: BOOM SECTIONS, HEAD, PULLEYS & HYDRAULICS", g_boom_hyd, rec_map, QA_TMP / "inspect_group_3_boom_hyd.png", cols=3)
    make_inspect_sheet("STAGE 2 AUDIT: WINCH, HOOK & OUTRIGGERS", g_winch_outr, rec_map, QA_TMP / "inspect_group_4_winch_outr.png", cols=4)

    print(f"VERIFIED_COUNT={len(recs)}")
    print(f"DUPLICATE_SHA256={dups}")
    for r in recs:
        if r["cc_count"] > 1 or r["border_clipped"] or r["white_halo_pct"] > 0 or r["mode"] != "RGBA":
            print(f"  NOTE: {r['filename']} cc={r['cc_count']} top5={r['cc_top5_areas']} clip={r['border_clipped']} halo={r['white_halo_pct']} mode={r['mode']}")


if __name__ == "__main__":
    main()
