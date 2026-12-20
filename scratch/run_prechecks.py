"""
Pre-Eval Pre-checks (Task 1 & 2) + SHA-256 Refusal Verification on Frozen pre-eval-v9.
Reads DB and split raw cutouts read-only; writes only to scratch/precheck_out and reports/validation/.
Never modifies core/, ui/, scripts/, data/, or originals.
"""
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import core.transparency_engine as te_mod
import core.processors.splitter_processor as sp_mod
from core.processors.edge_cleanup_processor import EdgeCleanupProcessor
from core.transparency_engine import TransparencyEngine, analyze_border_consistency


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def run_pre_speed_fullres_grabcut(input_path: Path, out_path: Path) -> bool:
    """Exact pre-Pass-15 TransparencyEngine.remove_background_local_cv (full-resolution GrabCut, optimize=True-equivalent pixels)."""
    img_bgr = cv2.imread(str(input_path))
    if img_bgr is None:
        return False
    orig_h, orig_w = img_bgr.shape[:2]
    border_std, mean_bg_bgr = analyze_border_consistency(img_bgr)
    cv2.setRNGSeed(42)
    mask = np.zeros((orig_h, orig_w), np.uint8)
    margin_x = max(4, int(orig_w * 0.02))
    margin_y = max(4, int(orig_h * 0.02))
    rect = (margin_x, margin_y, orig_w - 2 * margin_x, orig_h - 2 * margin_y)
    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    cv2.grabCut(img_bgr, mask, rect, bgd_model, fgd_model, 2, cv2.GC_INIT_WITH_RECT)

    diff_from_bg = np.linalg.norm(img_bgr.astype(np.float32) - mean_bg_bgr, axis=2)
    bg_threshold = max(20.0, border_std * 1.8)
    definite_bg = diff_from_bg < bg_threshold
    fg_mask = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    fg_mask[definite_bg] = 0
    fg_mask = cv2.GaussianBlur(fg_mask, (5, 5), 0)
    alpha_channel = np.clip(fg_mask, 0, 255).astype(np.uint8)
    img_rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    rgba = np.dstack([img_rgb, alpha_channel])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba).save(out_path, format="PNG", compress_level=1)
    return True


def compute_halo_and_sharpness(bgra: np.ndarray) -> Tuple[float, float]:
    """Exact splitter_processor.py halo_score and alpha_edge_sharpness."""
    a = bgra[:, :, 3]
    bgr = bgra[:, :, :3]
    fg_m = a > 10
    a_grad = cv2.Sobel(a.astype(np.float32), cv2.CV_32F, 1, 1, ksize=3)
    ez = (a > 5) & (a < 250)
    es_raw = float(np.mean(np.abs(a_grad[ez]))) if np.any(ez) else float(np.std(a_grad[fg_m])) if np.any(fg_m) else 30.0
    sharp = min(100.0, max(40.0, es_raw * 0.8 + 50.0))

    halo = 15.0
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    in_rim = fg_m & ~cv2.erode(fg_m.astype(np.uint8), k3).astype(bool)
    out_rim = cv2.dilate(fg_m.astype(np.uint8), k3).astype(bool) & ~fg_m
    if np.any(in_rim) and np.any(out_rim):
        halo_dist = float(np.linalg.norm(np.mean(bgr[in_rim], axis=0) - np.mean(bgr[out_rim], axis=0)))
        halo = max(0.0, min(100.0, halo_dist * 0.5))
    return round(sharp, 2), round(halo, 2)


def draw_checker_bg(rgb: np.ndarray, alpha_u8: np.ndarray, tile: int = 8) -> np.ndarray:
    h, w = alpha_u8.shape[:2]
    yy, xx = np.indices((h, w))
    cb = (((yy // tile) + (xx // tile)) % 2) == 0
    bg = np.where(cb[:, :, None], 225, 195).astype(np.float32)
    a = alpha_u8[:, :, None].astype(np.float32) / 255.0
    comp = rgb.astype(np.float32) * a + bg * (1.0 - a)
    return np.clip(comp, 0, 255).astype(np.uint8)


def run_precheck_1() -> Dict[str, Any]:
    print("=" * 72)
    print("PRE-CHECK 1: SPEED-CHANGE REGRESSION (20 CHILDREN FROM 5 SPLIT SHEETS)")
    print("=" * 72)
    r15 = json.loads((PROJECT_ROOT / "reports" / "validation" / "pass15_results_15.json").read_text(encoding="utf-8"))
    by_id = {int(r["asset_id"]): r for r in r15}

    target_sheets = [2, 7, 26, 52, 65]
    selected: List[Tuple[int, Dict[str, Any]]] = []
    for pid in target_sheets:
        children = by_id[pid]["step_results"]["splitter"]["metadata"]["child_assets"]
        non_w = [c for c in children if not c.get("is_white_bg", True)]
        white_b = [c for c in children if c.get("is_white_bg", True)]
        picks: List[Dict[str, Any]] = []
        if non_w:
            picks.extend(non_w[:2])
        rem = 4 - len(picks)
        # spread evenly across white_b
        if rem > 0 and white_b:
            idxs = np.linspace(0, len(white_b) - 1, min(rem, len(white_b)), dtype=int)
            for ix in idxs:
                if white_b[int(ix)] not in picks:
                    picks.append(white_b[int(ix)])
            for c in white_b:
                if len(picks) >= 4:
                    break
                if c not in picks:
                    picks.append(c)
        for c in picks[:4]:
            selected.append((pid, c))

    work_dir = PROJECT_ROOT / "scratch" / "precheck_out" / "pc1"
    work_dir.mkdir(parents=True, exist_ok=True)
    # Redirect OUTPUT_DIR temporarily in-process for EdgeCleanup & Splitter fast_bg helpers
    import core.processors.base as proc_base
    import core.processors.edge_cleanup_processor as edge_mod
    import core.processors.background_processor as bg_mod
    orig_out_dirs = {}
    for mod in (sp_mod, edge_mod, bg_mod, proc_base):
        if hasattr(mod, "OUTPUT_DIR"):
            orig_out_dirs[mod] = getattr(mod, "OUTPUT_DIR")
            setattr(mod, "OUTPUT_DIR", work_dir)

    te = TransparencyEngine()
    edge_proc = EdgeCleanupProcessor()
    rows = []

    try:
        for pid, c in selected:
            raw_p = Path(c["raw_cutout_path"])
            cidx = int(c["index"])
            is_white = bool(c.get("is_white_bg", True))
            tag = f"p{pid}_i{cidx:02d}"

            # 1) Pre-speed full-resolution GrabCut
            t0 = time.perf_counter()
            pre_bg_p = work_dir / f"{tag}_pre_bg.png"
            run_pre_speed_fullres_grabcut(raw_p, pre_bg_p)
            t_pre = time.perf_counter() - t0

            # 2) Current v9 path (fast white flood fill OR 512px proxy GrabCut)
            t0 = time.perf_counter()
            cur_bg_p = work_dir / f"{tag}_cur_bg.png"
            method_cur = "512px_proxy_grabcut"
            if is_white:
                fb = sp_mod._fast_remove_white_cutout_bg(raw_p, f"{tag}_cur_raw.png")
                if fb is not None and fb.is_file():
                    shutil.copyfile(fb, cur_bg_p)
                    method_cur = "fast_white_floodfill"
                else:
                    te.remove_background_local_cv(raw_p, cur_bg_p)
            else:
                te.remove_background_local_cv(raw_p, cur_bg_p)
            t_cur = time.perf_counter() - t0

            pre_im = cv2.imread(str(pre_bg_p), cv2.IMREAD_UNCHANGED)
            cur_im = cv2.imread(str(cur_bg_p), cv2.IMREAD_UNCHANGED)
            a_pre = pre_im[:, :, 3]
            a_cur = cur_im[:, :, 3]

            m_pre = a_pre > 10
            m_cur = a_cur > 10
            inter = int(np.count_nonzero(m_pre & m_cur))
            union = int(np.count_nonzero(m_pre | m_cur))
            iou = round(inter / float(max(1, union)), 4)

            # Alpha-edge difference: mean absolute diff on union boundary rim (dilate-erode of both masks)
            k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
            edge_pre = cv2.dilate(m_pre.astype(np.uint8), k5) ^ cv2.erode(m_pre.astype(np.uint8), k5)
            edge_cur = cv2.dilate(m_cur.astype(np.uint8), k5) ^ cv2.erode(m_cur.astype(np.uint8), k5)
            edge_zone = (edge_pre > 0) | (edge_cur > 0)
            alpha_edge_diff = round(
                float(np.mean(np.abs(a_pre.astype(np.float32) - a_cur.astype(np.float32))[edge_zone]))
                if np.any(edge_zone)
                else 0.0,
                2,
            )
            alpha_all_mae = round(float(np.mean(np.abs(a_pre.astype(np.float32) - a_cur.astype(np.float32)))), 2)

            # Final EdgeCleanup outputs for halo & sharpness comparison
            ep_pre = edge_proc.run({"filename": f"{tag}_pre.png", "current_path": str(pre_bg_p)})
            ep_cur = edge_proc.run({"filename": f"{tag}_cur.png", "current_path": str(cur_bg_p)})
            fin_pre_p = Path(ep_pre.output_path) if ep_pre.output_path else pre_bg_p
            fin_cur_p = Path(ep_cur.output_path) if ep_cur.output_path else cur_bg_p
            fin_pre_im = cv2.imread(str(fin_pre_p), cv2.IMREAD_UNCHANGED)
            fin_cur_im = cv2.imread(str(fin_cur_p), cv2.IMREAD_UNCHANGED)

            sharp_pre, halo_pre = compute_halo_and_sharpness(pre_im)
            sharp_cur, halo_cur = compute_halo_and_sharpness(cur_im)
            _, halo_fin_pre = compute_halo_and_sharpness(fin_pre_im)
            _, halo_fin_cur = compute_halo_and_sharpness(fin_cur_im)

            rec = {
                "parent_id": pid,
                "child_index": cidx,
                "size": f"{raw_p.name} ({pre_im.shape[1]}x{pre_im.shape[0]})",
                "w": int(pre_im.shape[1]),
                "h": int(pre_im.shape[0]),
                "is_white_bg": is_white,
                "current_method": method_cur,
                "mask_iou": iou,
                "alpha_edge_diff": alpha_edge_diff,
                "alpha_all_mae": alpha_all_mae,
                "halo_pre_bg": halo_pre,
                "halo_cur_bg": halo_cur,
                "halo_pre_final": halo_fin_pre,
                "halo_cur_final": halo_fin_cur,
                "sharp_pre_bg": sharp_pre,
                "sharp_cur_bg": sharp_cur,
                "t_pre_sec": round(t_pre, 3),
                "t_cur_sec": round(t_cur, 3),
                "pre_bg_path": str(pre_bg_p),
                "cur_bg_path": str(cur_bg_p),
            }
            rows.append(rec)
            print(
                f"P#{pid:2d} i#{cidx:02d} [{pre_im.shape[1]:4d}x{pre_im.shape[0]:4d}] "
                f"method={method_cur:20s} IoU={iou:.4f} edge_dA={alpha_edge_diff:5.1f} "
                f"halo={halo_pre:4.1f}->{halo_cur:4.1f} (fin {halo_fin_pre:4.1f}->{halo_fin_cur:4.1f}) "
                f"t={t_pre:.3f}s->{t_cur:.3f}s"
            )
    finally:
        for mod, od in orig_out_dirs.items():
            setattr(mod, "OUTPUT_DIR", od)

    # Sort worst 5 by lowest IoU (tie-break highest alpha_edge_diff)
    worst5 = sorted(rows, key=lambda r: (r["mask_iou"], -r["alpha_edge_diff"]))[:5]
    sheet_p = PROJECT_ROOT / "reports" / "validation" / "precheck1_worst5_6x.png"
    build_worst5_6x_sheet(worst5, sheet_p)
    print(f"\nWorst 5 (lowest IoU) 6x contact sheet saved: {sheet_p}")
    for r in worst5:
        print(f"  WORST: P#{r['parent_id']} item#{r['child_index']:02d} IoU={r['mask_iou']} edge_dA={r['alpha_edge_diff']} halo={r['halo_pre_bg']}->{r['halo_cur_bg']}")
    return {"children": rows, "worst5": worst5, "worst5_sheet": str(sheet_p)}


def build_worst5_6x_sheet(worst5: List[Dict[str, Any]], out_path: Path) -> None:
    """For each of the 5 worst children, find the peak alpha-diff location and render a 6x zoomed comparison."""
    cell_w, cell_h = 330, 290
    pad_top = 46
    rows_imgs = []
    for r in worst5:
        pre_im = cv2.imread(r["pre_bg_path"], cv2.IMREAD_UNCHANGED)
        cur_im = cv2.imread(r["cur_bg_path"], cv2.IMREAD_UNCHANGED)
        h, w = pre_im.shape[:2]
        adiff = np.abs(pre_im[:, :, 3].astype(np.float32) - cur_im[:, :, 3].astype(np.float32))
        # Blur diff slightly to locate most concentrated divergence patch
        blurred = cv2.GaussianBlur(adiff, (15, 15), 0)
        _, _, _, max_loc = cv2.minMaxLoc(blurred)
        cx, cy = max_loc
        # 50x42 source window -> 6x zoom = 300x252 (fit inside cell)
        half_w, half_h = 25, 21
        x1 = max(0, min(w - 2 * half_w, cx - half_w))
        y1 = max(0, min(h - 2 * half_h, cy - half_h))
        x2 = min(w, x1 + 2 * half_w)
        y2 = min(h, y1 + 2 * half_h)

        pre_patch = pre_im[y1:y2, x1:x2]
        cur_patch = cur_im[y1:y2, x1:x2]
        pre_vis = draw_checker_bg(pre_patch[:, :, :3], pre_patch[:, :, 3])
        cur_vis = draw_checker_bg(cur_patch[:, :, :3], cur_patch[:, :, 3])

        # Diff mask overlay: green = pre only (cur erased more), magenta = cur only (pre erased more)
        mp = pre_patch[:, :, 3] > 10
        mc = cur_patch[:, :, 3] > 10
        diff_vis = np.full_like(pre_vis, 32)
        diff_vis[mp & mc] = (180, 180, 180)
        diff_vis[mp & ~mc] = (40, 220, 60)   # Green: kept in full-res, removed in cur
        diff_vis[~mp & mc] = (220, 40, 220)  # Magenta: kept in cur, removed in full-res

        panels = []
        titles = [
            f"P#{r['parent_id']} i#{r['child_index']:02d} PRE (Full-Res GC)",
            f"CUR ({'FastFlood' if r['current_method']=='fast_white_floodfill' else '512px GC'}) IoU={r['mask_iou']:.3f}",
            f"Diff (G=pre-only M=cur-only) dA={r['alpha_edge_diff']:.1f}",
        ]
        for idx_p, (pv, ttl) in enumerate(zip((pre_vis, cur_vis, diff_vis), titles)):
            tile = np.full((cell_h, cell_w, 3), 24, dtype=np.uint8)
            zoomed = cv2.resize(pv, (0, 0), fx=6.0, fy=6.0, interpolation=cv2.INTER_NEAREST)
            zh, zw = zoomed.shape[:2]
            if zw > cell_w - 20 or zh > cell_h - pad_top - 10:
                sc = min((cell_w - 20) / float(zw), (cell_h - pad_top - 10) / float(zh))
                zoomed = cv2.resize(zoomed, (max(1, int(zw * sc)), max(1, int(zh * sc))), interpolation=cv2.INTER_NEAREST)
                zh, zw = zoomed.shape[:2]
            ox = (cell_w - zw) // 2
            oy = pad_top + (cell_h - pad_top - zh) // 2
            tile[oy : oy + zh, ox : ox + zw] = zoomed
            cv2.putText(tile, ttl, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (235, 235, 235), 1)
            cv2.putText(tile, f"patch=({x1},{y1}) halo {r['halo_pre_bg']}->{r['halo_cur_bg']}", (8, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (165, 180, 200), 1)
            panels.append(tile)
        rows_imgs.append(np.hstack(panels))

    canvas = np.vstack(rows_imgs)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), canvas)


def run_precheck_2() -> List[Dict[str, Any]]:
    print("\n" + "=" * 72)
    print("PRE-CHECK 2: MODE A vs MODE B PARITY (5 ASSETS x 2 RUNS EACH IN SEPARATE PROCESSES)")
    print("=" * 72)
    test_ids = [1, 7, 51, 54, 86]
    out_dir = PROJECT_ROOT / "scratch" / "precheck_out" / "pc2"
    out_dir.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(PROJECT_ROOT / "data" / "assets.db"))
    conn.row_factory = sqlite3.Row
    assets = {int(r["id"]): dict(r) for r in conn.execute("SELECT * FROM assets WHERE id IN (1,7,51,54,86)").fetchall()}
    conn.close()

    py_exe = sys.executable
    results = []
    for aid in test_ids:
        a = assets[aid]
        orig_p = a["original_path"]
        hashes_a = []
        hashes_b = []

        for run_idx in (1, 2):
            out_a = out_dir / f"id_{aid}_modeA_r{run_idx}.png"
            out_a_dir = out_dir / f"tmp_a_{aid}_{run_idx}"
            out_a_dir.mkdir(parents=True, exist_ok=True)
            code_a = f"""
import sys, shutil, sqlite3
from pathlib import Path
sys.path.insert(0, r'{PROJECT_ROOT}')
import app.config as app_cfg
import core.processors.base as proc_base
import core.processors.background_processor as bg_mod
app_cfg.OUTPUT_DIR = Path(r'{out_a_dir}')
proc_base.OUTPUT_DIR = Path(r'{out_a_dir}')
bg_mod.OUTPUT_DIR = Path(r'{out_a_dir}')
conn = sqlite3.connect(r'{PROJECT_ROOT / "data" / "assets.db"}')
conn.row_factory = sqlite3.Row
asset = dict(conn.execute('SELECT * FROM assets WHERE id = {aid}').fetchone())
conn.close()
asset['current_path'] = asset['original_path']
res = bg_mod.BackgroundProcessor().run(asset)
if res.output_path and Path(res.output_path).is_file():
    shutil.copyfile(res.output_path, r'{out_a}')
else:
    shutil.copyfile(asset['original_path'], r'{out_a}')
"""
            subprocess.run([py_exe, "-c", code_a], check=True)
            hashes_a.append(sha256_file(out_a))

            out_b = out_dir / f"id_{aid}_modeB_r{run_idx}.png"
            code_b = f"""
import sys, shutil, cv2
from pathlib import Path
sys.path.insert(0, r'{PROJECT_ROOT}')
from core.transparency_engine import TransparencyEngine, detect_checkerboard_background
from core.processors.background_processor import has_true_transparency
orig_p = Path(r'{orig_p}')
out_p = Path(r'{out_b}')
if has_true_transparency(str(orig_p)):
    shutil.copyfile(orig_p, out_p)
else:
    eng = TransparencyEngine()
    cv_img = cv2.imread(str(orig_p), cv2.IMREAD_COLOR)
    is_cb, _, _ = detect_checkerboard_background(cv_img) if cv_img is not None else (False, [], [])
    if is_cb:
        ok, _, _ = eng.remove_checkerboard_background(orig_p, out_p)
    else:
        ok, _, _ = eng.remove_background_local_cv(orig_p, out_p)
    if not ok:
        shutil.copyfile(orig_p, out_p)
"""
            subprocess.run([py_exe, "-c", code_b], check=True)
            hashes_b.append(sha256_file(out_b))

        row = {
            "asset_id": aid,
            "filename": a["filename"],
            "mode_a_run1": hashes_a[0],
            "mode_a_run2": hashes_a[1],
            "mode_b_run1": hashes_b[0],
            "mode_b_run2": hashes_b[1],
            "a_deterministic": hashes_a[0] == hashes_a[1],
            "b_deterministic": hashes_b[0] == hashes_b[1],
            "mode_a_eq_mode_b": hashes_a[0] == hashes_b[0] and len({hashes_a[0], hashes_a[1], hashes_b[0], hashes_b[1]}) == 1,
        }
        results.append(row)
        print(
            f"Asset #{aid:2d} ({a['filename'][:34]:34s}): "
            f"A==B={row['mode_a_eq_mode_b']} (A_det={row['a_deterministic']}, B_det={row['b_deterministic']})\n"
            f"   A1={hashes_a[0]}\n"
            f"   A2={hashes_a[1]}\n"
            f"   B1={hashes_b[0]}\n"
            f"   B2={hashes_b[1]}"
        )
    return results


def run_refusal_check() -> Dict[str, Any]:
    print("\n" + "=" * 72)
    print("PRE-CHECK 3: scripts/eval_new_images.py SHA-256 CATALOG REFUSAL TEST")
    print("=" * 72)
    ref_dir = PROJECT_ROOT / "scratch" / "eval_refusal_test"
    if ref_dir.exists():
        shutil.rmtree(ref_dir)
    ref_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(PROJECT_ROOT / "data" / "assets.db"))
    rows = conn.execute("SELECT id, filename, original_path FROM assets WHERE id IN (1, 2) ORDER BY id").fetchall()
    conn.close()
    for _, fn, op in rows:
        shutil.copy2(op, ref_dir / fn)

    proc = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "scripts" / "eval_new_images.py"), str(ref_dir)],
        capture_output=True,
        text=True,
    )
    print(f"Exit code: {proc.returncode}")
    if proc.stdout:
        print("STDOUT:\n" + proc.stdout.strip())
    if proc.stderr:
        print("STDERR:\n" + proc.stderr.strip())
    return {"exit_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


def verify_161_originals() -> Dict[str, Any]:
    print("\n" + "=" * 72)
    print("161/161 ORIGINALS SHA-256 INTEGRITY CHECK")
    print("=" * 72)
    conn = sqlite3.connect(str(PROJECT_ROOT / "data" / "assets.db"))
    rows = conn.execute("SELECT id, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()
    conn.close()
    bad = []
    for aid, op, fhash in rows:
        p = Path(op)
        if not p.is_file() or sha256_file(p).lower() != str(fhash).lower():
            bad.append(aid)
    ok_cnt = len(rows) - len(bad)
    print(f"Verified: {ok_cnt}/{len(rows)} OK | bad={bad}")
    return {"verified": ok_cnt, "total": len(rows), "bad": bad}


def main():
    pc1 = run_precheck_1()
    pc2 = run_precheck_2()
    ref = run_refusal_check()
    sha_chk = verify_161_originals()

    summary = {
        "precheck1_children": pc1["children"],
        "precheck1_worst5_sheet": pc1["worst5_sheet"],
        "precheck2_parity": pc2,
        "refusal_check": ref,
        "sha256_integrity": sha_chk,
    }
    out_json = PROJECT_ROOT / "reports" / "validation" / "precheck_eval_v9_results.json"
    out_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nSaved full JSON report -> {out_json}")


if __name__ == "__main__":
    main()
