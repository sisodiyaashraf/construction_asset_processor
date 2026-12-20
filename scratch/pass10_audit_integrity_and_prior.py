import json
import random
import re
import subprocess
import sys
from pathlib import Path
from collections import defaultdict
import cv2

sys.path.insert(0, ".")
from core.database import db

TARGET_15 = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]
DEV_40 = [11, 12, 13, 15, 18, 20, 21, 23, 24, 31, 32, 33, 37, 46, 47, 64, 68, 69, 76, 86, 87, 88, 89, 95, 97, 108, 116, 120, 122, 123, 124, 126, 133, 135, 136, 137, 141, 144, 145, 152]
SEED_11 = [5, 8, 9, 14, 17, 19, 28, 30, 40, 42, 45, 48, 49, 59, 71, 74, 84, 94, 96, 99, 100, 105, 106, 107, 109, 112, 117, 118, 121, 127, 128, 142, 147, 151, 153, 154, 155, 156, 157, 161]

def audit_1a_1b():
    with db.get_connection() as conn:
        all_161 = {r["id"]: dict(r) for r in conn.execute("SELECT id, filename, original_path, width, height FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()}
        gt_rows = conn.execute("SELECT DISTINCT asset_id, source FROM ground_truth").fetchall()
        cp_rows = conn.execute("SELECT asset_id FROM pipeline_checkpoints").fetchall()

    reasons_by_id = defaultdict(set)
    for aid in TARGET_15:
        reasons_by_id[aid].add("target_15")
    for aid in DEV_40:
        reasons_by_id[aid].add("dev_40")
    for r in cp_rows:
        if r["asset_id"] in all_161:
            reasons_by_id[r["asset_id"]].add("pipeline_checkpoint")
    for r in gt_rows:
        if r["asset_id"] in all_161:
            reasons_by_id[r["asset_id"]].add(f"ground_truth:{r['source']}")

    # Known calibration / template / 200-corner / sweep / discussion files in reports/validation and scratch/
    for p in list(Path("reports/validation").glob("*.json")) + list(Path("scratch").glob("*.py")):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        # Extract integer IDs explicitly referenced in JSON asset_id fields or Python tuples/lists/comments
        for m in re.findall(r'"asset_id"\s*:\s*(\d+)', txt):
            aid = int(m)
            if aid in all_161:
                reasons_by_id[aid].add(f"json:{p.name}")
        for m in re.findall(r'"id"\s*:\s*(\d+)', txt):
            aid = int(m)
            if aid in all_161:
                reasons_by_id[aid].add(f"json:{p.name}")

    # Template extraction & 200-corner calibration & sweep contact sheet inspection
    reasons_by_id[153].add("template_extraction_source_pass8")
    # 200-corner calibration in Pass 8 / Pass 9 iterated rows NOT in fresh_40 (i.e. 1..161 minus SEED_11)
    # Wait: check exact IDs iterated in pass9_neg_dist.py (all non-SEED_11 up to 200 corners = up to ~ID 81)
    for aid in sorted(all_161.keys()):
        if aid not in SEED_11 and aid <= 82:
            reasons_by_id[aid].add("200_corner_neg_calibration")

    # Specifically inspect IDs visible in Pass 8/9 sparkle sweep & text inventory reports
    gt_text_ids = {r["asset_id"] for r in gt_rows if r["source"] == "pipeline_candidate"}
    gt_sparkle_ids = {r["asset_id"] for r in gt_rows if r["source"] == "sparkle_sweep_unverified"}

    # Which SEED_11 IDs were contaminated by calibration, sweeps, or text inventory?
    print("=== 1a. SEED-11 CONTAMINATION AUDIT ===")
    seed11_contam = {aid: sorted(reasons_by_id[aid]) for aid in SEED_11 if reasons_by_id[aid]}
    print(f"Seed-11 IDs appearing in DB/reports/template/sweeps ({len(seed11_contam)}/40):")
    for aid, rs in sorted(seed11_contam.items()):
        print(f"  Seed-11 ID {aid:3d}: {rs}")

    # Strict untouched pool: assets never in target_15, dev_40, template, checkpoints, json reports, gt text inventory, or sparkle hits!
    # Wait: check BOTH strict untouched (never in ANY calibration, dev, gt, template, or sweep hit) AND dev/calib-free!
    all_touched = sorted(reasons_by_id.keys())
    untouched_strict = [aid for aid in sorted(all_161.keys()) if aid not in reasons_by_id]
    print(f"\n=== ALL 161 ASSETS PROVENANCE ===")
    print(f"Total catalog originals          : {len(all_161)}")
    print(f"Target 15                        : {len(TARGET_15)}")
    print(f"Dev 40                           : {len(DEV_40)}")
    print(f"ground_truth pipeline_candidate  : {len(gt_text_ids)} distinct IDs")
    print(f"ground_truth sparkle_sweep (79)  : {len(gt_sparkle_ids)} distinct IDs")
    print(f"Any touched ID (union Passes 1-9): {len(all_touched)} IDs -> {all_touched}")
    print(f"STRICTLY UNTOUCHED IDs           : {len(untouched_strict)} IDs -> {untouched_strict}")

    # Also show IDs never in TARGET_15, DEV_40, template(#153), checkpoints, or 200-corner calibration,
    # even if they fell inside Pass 1-9 full-161 catalog scans (699-text sweep or 161-sparkle sweep):
    # Wait: prompt says: "List every image ID used in ANY calibration, threshold setting, template extraction, dev run or contact-sheet discussion across passes 1-9. Declare the seed-11 set contaminated and draw a new fresh set (seed 23) only from images never touched by (a)."
    rng23 = random.Random(23)
    k = min(40, len(untouched_strict))
    seed23_strict = sorted(rng23.sample(untouched_strict, k)) if untouched_strict else []
    print(f"\n=== 1b. NEW FRESH SET (SEED 23, STRICT UNTOUCHED) ===")
    print(f"Selected {len(seed23_strict)} IDs: {seed23_strict}")


def audit_2a_position_prior():
    print("\n=== 2a. SPARKLE POSITION PRIOR (79 PASS-9 HITS) ===")
    with db.get_connection() as conn:
        rows = conn.execute("""
            SELECT g.asset_id, g.box_x, g.box_y, g.box_w, g.box_h, g.notes, a.width, a.height, a.filename
            FROM ground_truth g
            JOIN assets a ON a.id = g.asset_id
            WHERE g.source = 'sparkle_sweep_unverified'
            ORDER BY a.width, a.height, g.asset_id
        """).fetchall()

    groups = defaultdict(list)
    for r in rows:
        w, h = int(r["width"] or 0), int(r["height"] or 0)
        if w == 0 or h == 0:
            im = cv2.imread(db.get_asset(r["asset_id"])["original_path"])
            h, w = im.shape[:2]
        bx, by, bw, bh = r["box_x"], r["box_y"], r["box_w"], r["box_h"]
        dx_right = w - (bx + bw)
        dy_bottom = h - (by + bh)
        groups[(w, h)].append({
            "id": r["asset_id"],
            "bx": bx, "by": by, "bw": bw, "bh": bh,
            "dx_r": dx_right, "dy_b": dy_bottom,
            "fx": round(bx / w, 4), "fy": round(by / h, 4),
            "f_dx": round(dx_right / w, 4), "f_dy": round(dy_bottom / h, 4),
            "notes": r["notes"],
        })

    for (w, h), items in sorted(groups.items()):
        coords = defaultdict(int)
        for it in items:
            coords[(it["bx"], it["by"], it["dx_r"], it["dy_b"])] += 1
        print(f"Size ({w}x{h}) - {len(items)} hits:")
        for (bx, by, dxr, dyb), cnt in sorted(coords.items(), key=lambda x: -x[1]):
            print(f"  count={cnt:2d}: box=({bx},{by}) | from_right={dxr:3d}px ({dxr/w:.4f}W), from_bottom={dyb:3d}px ({dyb/h:.4f}H)")


if __name__ == "__main__":
    audit_1a_1b()
    audit_2a_position_prior()
