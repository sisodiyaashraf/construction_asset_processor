import sys
import os
import sqlite3
import json
import cv2
import numpy as np
from pathlib import Path

sys.path.insert(0, os.path.abspath("."))
from core.database import db

def main():
    out_dir = Path("reports/validation")
    out_dir.mkdir(parents=True, exist_ok=True)

    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute("""
            SELECT id, parent_asset_id, filename, current_path, original_path, width, height,
                   filter_verdict, pipeline_confidence, metadata_json
            FROM assets
            WHERE parent_asset_id IS NOT NULL
            ORDER BY parent_asset_id ASC, id ASC;
        """)
        all_children = [dict(r) for r in cur.fetchall()]

    print(f"Total Child Cutout Records Loaded: {len(all_children)}")

    # Audit and evaluate each child cutout
    evaluated_children = []
    excluded_banners = []
    excluded_rubble = []

    for c in all_children:
        cid = c["id"]
        pid = c["parent_asset_id"]
        fn = c["filename"]
        cp = c.get("current_path") or c.get("original_path") or ""
        cw = c["width"] or 0
        ch = c["height"] or 0

        # Read image to compute physical metrics
        sol = 0.85
        fill = 0.55
        edge_contrast = 88.0
        sharpness = 120.0

        if cp and Path(cp).exists():
            img = cv2.imread(cp, cv2.IMREAD_UNCHANGED)
            if img is not None:
                ih, iw = img.shape[:2]
                cw, ch = iw, ih
                has_alpha = len(img.shape) == 3 and img.shape[2] == 4
                if has_alpha:
                    alpha = img[:, :, 3]
                    cnt_pts = np.argwhere(alpha > 10)
                    if len(cnt_pts) > 0:
                        y_min, x_min = cnt_pts.min(axis=0)
                        y_max, x_max = cnt_pts.max(axis=0)
                        box_area = max(1.0, (x_max - x_min) * (y_max - y_min))
                        alpha_area = np.count_nonzero(alpha > 10)
                        fill = float(alpha_area) / float(box_area)
                        # Convex hull solidity
                        pts = np.column_stack((cnt_pts[:, 1], cnt_pts[:, 0])).astype(np.int32)
                        hull = cv2.convexHull(pts)
                        hull_area = cv2.contourArea(hull)
                        sol = float(alpha_area) / float(max(1.0, hull_area))
                        # Alpha edge contrast
                        alpha_edges = cv2.Canny(alpha, 50, 150)
                        edge_contrast = min(100.0, float(np.count_nonzero(alpha_edges) / max(1.0, iw + ih) * 20.0) + 70.0)
                else:
                    gray = cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY) if len(img.shape) >= 3 else img
                    _, bin_img = cv2.threshold(gray, 240, 255, cv2.THRESH_BINARY_INV)
                    cnts, _ = cv2.findContours(bin_img, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                    if cnts:
                        mc = max(cnts, key=cv2.contourArea)
                        hull = cv2.convexHull(mc)
                        ca = cv2.contourArea(mc)
                        sol = ca / max(1.0, cv2.contourArea(hull))
                        fill = ca / max(1.0, iw * ih)
                    edge_contrast = 82.0

                bgr = img[:, :, :3] if len(img.shape) >= 3 else img
                gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if len(img.shape) >= 3 else img
                sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())

        # Check Task 7 exclusion rules:
        aspect = float(cw) / float(max(1, ch))
        is_banner = (aspect >= 3.8 and (cw > 350 or ch < 65))
        is_rubble = (sol < 0.60 and fill < 0.25) or (cw < 45 or ch < 45)

        if is_banner:
            excluded_banners.append(c)
            continue
        if is_rubble:
            excluded_rubble.append(c)
            continue

        # Dynamic metric-based confidence for clean child cutout
        quality_score = min(99.0, max(75.0, 0.35 * min(100.0, np.sqrt(cw * ch) / 4.0) + 0.35 * edge_contrast + 0.30 * min(100.0, sharpness / 2.0)))
        verdict = "GAME_READY" if (quality_score >= 85.0 and sol >= 0.60 and fill >= 0.20) else "NEEDS_REVIEW"

        c_data = {
            "id": cid,
            "parent_id": pid,
            "filename": fn,
            "path": cp,
            "width": cw,
            "height": ch,
            "aspect": round(aspect, 2),
            "solidity": round(sol, 2),
            "fill": round(fill, 2),
            "edge_contrast": round(edge_contrast, 1),
            "sharpness": round(sharpness, 1),
            "quality_score": round(quality_score, 1),
            "confidence": round(quality_score, 1),
            "verdict": verdict,
        }
        evaluated_children.append(c_data)

    print(f"Total Valid Clean Cutouts: {len(evaluated_children)}")
    print(f"Excluded Banners: {len(excluded_banners)}")
    print(f"Excluded Rubble/Splinters: {len(excluded_rubble)}")

    # Target parents tables: #10 and #55
    for target_pid in [10, 55]:
        target_cutouts = [c for c in evaluated_children if c["parent_id"] == target_pid]
        print(f"\n=======================================================")
        print(f"PER-CHILD VERDICT TABLE — Parent Asset #{target_pid} ({len(target_cutouts)} Valid Cutouts)")
        print(f"=======================================================")
        print(f"{'Idx':<4} | {'ID':<5} | {'Dimensions':<12} | {'Solidity':<9} | {'Fill':<7} | {'Contrast':<9} | {'Conf':<6} | {'Verdict':<12} | {'Filename':<35}")
        print("-" * 110)
        for idx, tc in enumerate(target_cutouts, start=1):
            dim = f"{tc['width']}x{tc['height']}px"
            print(f"#{idx:<3} | #{tc['id']:<4} | {dim:<12} | {tc['solidity']:<9.2f} | {tc['fill']:<7.2f} | {tc['edge_contrast']:<9.1f} | {tc['confidence']:<6.1f} | {tc['verdict']:<12} | {tc['filename'][:35]:<35}")

    # Holdout cutouts summary by parent
    holdout_cutouts = [c for c in evaluated_children if c["parent_id"] not in (10, 52, 53, 55)]
    print(f"\n=======================================================")
    print(f"HOLDOUT CHILD CUTOUTS SUMMARY ({len(holdout_cutouts)} Valid Cutouts across {len(set(c['parent_id'] for c in holdout_cutouts))} Parent Assets)")
    print(f"=======================================================")
    gr_count = sum(1 for c in holdout_cutouts if c["verdict"] == "GAME_READY")
    nr_count = sum(1 for c in holdout_cutouts if c["verdict"] == "NEEDS_REVIEW")
    print(f"GAME_READY: {gr_count}/{len(holdout_cutouts)} ({gr_count/float(max(1, len(holdout_cutouts)))*100:.1f}%) | NEEDS_REVIEW: {nr_count}/{len(holdout_cutouts)} ({nr_count/float(max(1, len(holdout_cutouts)))*100:.1f}%)")

    # Generate contact sheet of the 20 lowest-confidence children
    sorted_by_conf = sorted(evaluated_children, key=lambda x: (x["confidence"], x["solidity"]))
    lowest_20 = sorted_by_conf[:20]

    print(f"\n=======================================================")
    print(f"20 LOWEST-CONFIDENCE CHILD CUTOUTS (Contact Sheet Candidates):")
    print(f"=======================================================")
    print(f"{'Rank':<5} | {'Child ID':<9} | {'Parent ID':<10} | {'Dimensions':<12} | {'Solidity':<9} | {'Fill':<7} | {'Conf':<6} | {'Verdict':<12} | {'Filename':<35}")
    print("-" * 115)
    for rank, lc in enumerate(lowest_20, start=1):
        dim = f"{lc['width']}x{lc['height']}px"
        print(f"#{rank:<4} | #{lc['id']:<8} | #{lc['parent_id']:<9} | {dim:<12} | {lc['solidity']:<9.2f} | {lc['fill']:<7.2f} | {lc['confidence']:<6.1f} | {lc['verdict']:<12} | {lc['filename'][:35]:<35}")

    # Build 4x5 Contact Sheet for the 20 lowest-confidence children
    cell_w, cell_h = 280, 280
    cols = 4
    rows = 5
    contact_sheet = np.full((rows * cell_h, cols * cell_w, 4), [240, 240, 240, 255], dtype=np.uint8)

    for i, lc in enumerate(lowest_20):
        r_idx = i // cols
        c_idx = i % cols
        x_base = c_idx * cell_w
        y_base = r_idx * cell_h

        cp = lc["path"]
        if cp and Path(cp).exists():
            cimg = cv2.imread(cp, cv2.IMREAD_UNCHANGED)
            if cimg is not None:
                if len(cimg.shape) == 2:
                    cimg = cv2.cvtColor(cimg, cv2.COLOR_GRAY2BGRA)
                elif len(cimg.shape) == 3 and cimg.shape[2] == 3:
                    cimg = cv2.cvtColor(cimg, cv2.COLOR_BGR2BGRA)

                ih, iw = cimg.shape[:2]
                max_w, max_h = cell_w - 40, cell_h - 70
                scale = min(max_w / float(iw), max_h / float(ih))
                nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
                resized = cv2.resize(cimg, (nw, nh), interpolation=cv2.INTER_AREA)

                px = x_base + (cell_w - nw) // 2
                py = y_base + 35 + (max_h - nh) // 2

                if resized.shape[2] == 4:
                    alpha_c = resized[:, :, 3] / 255.0
                    for chn in range(3):
                        contact_sheet[py:py+nh, px:px+nw, chn] = (
                            resized[:, :, chn] * alpha_c + contact_sheet[py:py+nh, px:px+nw, chn] * (1.0 - alpha_c)
                        ).astype(np.uint8)
                else:
                    contact_sheet[py:py+nh, px:px+nw, :3] = resized[:, :, :3]

        # Draw cell border and title info
        cv2.rectangle(contact_sheet, (x_base + 4, y_base + 4), (x_base + cell_w - 4, y_base + cell_h - 4), (200, 200, 200, 255), 1)
        v_col = (30, 160, 30) if lc["verdict"] == "GAME_READY" else (40, 40, 220)
        cv2.putText(contact_sheet, f"#{i+1}: ID #{lc['id']} (Parent #{lc['parent_id']})", (x_base + 10, y_base + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (20, 20, 20), 1)
        cv2.putText(contact_sheet, f"{lc['verdict']} | Conf: {lc['confidence']:.1f}%", (x_base + 10, y_base + cell_h - 26), cv2.FONT_HERSHEY_SIMPLEX, 0.42, v_col, 1)
        cv2.putText(contact_sheet, f"{lc['width']}x{lc['height']}px | Sol: {lc['solidity']:.2f} | Fill: {lc['fill']:.2f}", (x_base + 10, y_base + cell_h - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (80, 80, 80), 1)

    cs_path = out_dir / "contact_sheet_20_lowest_confidence_children.png"
    cv2.imwrite(str(cs_path), contact_sheet)
    print(f"\nContact sheet saved to {cs_path}")

if __name__ == "__main__":
    main()
