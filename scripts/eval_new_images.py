"""
Frozen-Pipeline Evaluation Harness for New Images (Pass 11).

Usage:
  1) Run evaluation on a folder of unseen images (uses temp SQLite catalog + temp output folder):
     .venv312\\Scripts\\python.exe scripts/eval_new_images.py <input_dir> [--output-dir <out_dir>]

  2) Print per-detector precision/recall, verdict confusion matrix, and review rate after human labeling:
     .venv312\\Scripts\\python.exe scripts/eval_new_images.py <input_dir> --output-dir <out_dir> --report-metrics

Rules enforced:
- Computes SHA-256 for every image in <input_dir> and REFUSES to run if ANY hash already exists in data/assets.db.
- Never modifies data/assets.db, original images, or frozen thresholds.
"""

import argparse
import csv
import hashlib
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def collect_images(input_dir: Path) -> List[Path]:
    files = [p for p in sorted(input_dir.rglob("*")) if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    return files


def check_catalog_duplicates(image_paths: List[Path], main_db_path: Path) -> List[Dict[str, str]]:
    """Refuse to run if ANY image SHA-256 already exists in the main catalog DB."""
    import sqlite3

    if not main_db_path.exists():
        return []
    conn = sqlite3.connect(str(main_db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, filename, file_hash FROM assets WHERE parent_asset_id IS NULL AND file_hash IS NOT NULL"
        ).fetchall()
        hash_map = {str(r["file_hash"]).lower(): (int(r["id"]), r["filename"]) for r in rows}
    finally:
        conn.close()

    conflicts = []
    for p in image_paths:
        sha = compute_sha256(p).lower()
        if sha in hash_map:
            cid, cfn = hash_map[sha]
            conflicts.append({
                "input_file": str(p),
                "sha256": sha,
                "existing_asset_id": cid,
                "existing_filename": cfn,
            })
    return conflicts


def build_contact_sheet(results: List[Dict[str, Any]], out_path: Path) -> None:
    """Render visual contact sheet with thumbnail, filename, verdict, confidence, and flags."""
    if not results:
        return
    cols = 4
    tw, th = 320, 220
    rows_cnt = (len(results) + cols - 1) // cols
    canvas = np.full((rows_cnt * th, cols * tw, 3), 24, dtype=np.uint8)

    verdict_colors = {
        "GAME_READY": (80, 210, 100),
        "SPLIT_COMPLETE": (220, 180, 60),
        "NEEDS_REVIEW": (0, 180, 255),
        "NEEDS_REGENERATE": (60, 70, 240),
        "DUPLICATE_REVIEW": (220, 100, 220),
        "REJECTED": (40, 40, 220),
    }

    for idx, rec in enumerate(results):
        r = idx // cols
        c = idx % cols
        x0, y0 = c * tw, r * th
        img_p = rec.get("current_path") or rec.get("original_path")
        thumb = np.full((145, tw - 16, 3), 42, dtype=np.uint8)
        if img_p and Path(img_p).exists():
            im = cv2.imread(str(img_p), cv2.IMREAD_UNCHANGED)
            if im is not None:
                if len(im.shape) == 3 and im.shape[2] == 4:
                    alpha = im[:, :, 3:4].astype(np.float32) / 255.0
                    bg = np.full_like(im[:, :, :3], 240, dtype=np.float32)
                    im = np.clip(im[:, :, :3].astype(np.float32) * alpha + bg * (1.0 - alpha), 0, 255).astype(np.uint8)
                elif len(im.shape) == 2:
                    im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
                ih, iw = im.shape[:2]
                sc = min((tw - 16) / max(1, iw), 145 / max(1, ih))
                rw, rh = max(1, int(iw * sc)), max(1, int(ih * sc))
                rs = cv2.resize(im, (rw, rh))
                dx = ((tw - 16) - rw) // 2
                dy = (145 - rh) // 2
                thumb[dy : dy + rh, dx : dx + rw] = rs
        canvas[y0 + 8 : y0 + 153, x0 + 8 : x0 + tw - 8] = thumb

        ver = rec.get("verdict", "UNKNOWN")
        vcol = verdict_colors.get(ver, (220, 220, 220))
        cv2.putText(canvas, f"#{rec['asset_id']} {ver} ({rec.get('confidence', 0):.1f}%)", (x0 + 10, y0 + 174), cv2.FONT_HERSHEY_SIMPLEX, 0.46, vcol, 1)
        fn_short = str(rec.get("filename", ""))[:36]
        cv2.putText(canvas, fn_short, (x0 + 10, y0 + 194), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (210, 210, 210), 1)
        flags_txt = ",".join(rec.get("active_risk_flags", []))[:38] or "clean"
        cv2.putText(canvas, flags_txt, (x0 + 10, y0 + 211), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (150, 160, 175), 1)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), canvas)


def enqueue_all_candidates(db_inst, results: List[Dict[str, Any]]) -> int:
    """Load every sparkle, text_inpaint, scene_text, and edge_review candidate into temp ground_truth queue."""
    count = 0
    for rec in results:
        aid = int(rec["asset_id"])
        sr = rec.get("step_results", {})

        wm = sr.get("watermark_cleanup", {})
        wm_m = wm.get("metadata", {})
        for idx, c in enumerate(wm_m.get("candidates", []), start=1):
            cpath = ""
            if idx - 1 < len(wm_m.get("crops", [])):
                cpath = wm_m["crops"][idx - 1]
            db_inst.record_candidate_review(
                asset_id=aid,
                candidate_type=c.get("candidate_type", "Gemini Sparkle Mark"),
                crop_path=cpath,
                user_label="pending",
                box=(int(c.get("x", 0)), int(c.get("y", 0)), int(c.get("width", 0)), int(c.get("height", 0))),
                notes=f"ncc={c.get('ncc_score', 0):.4f}|method={c.get('removal_method', '')}",
                labeled_by="system",
                source="eval_new_images",
            )
            count += 1

        tc = sr.get("text_cleanup", {})
        tc_m = tc.get("metadata", {})
        stem = Path(rec["filename"]).stem
        if tc.get("output_path"):
            for idx, reg in enumerate(tc_m.get("regions", []), start=1):
                cpath = str(Path("reports") / "validation" / f"{stem}_text_region_{idx}.png")
                db_inst.record_candidate_review(
                    asset_id=aid,
                    candidate_type="text_inpaint_review",
                    crop_path=cpath,
                    user_label="pending",
                    box=(int(reg.get("box_x", 0)), int(reg.get("box_y", 0)), int(reg.get("box_w", 0)), int(reg.get("box_h", 0))),
                    notes=f"ocr={reg.get('raw_ocr_text', '')}",
                    labeled_by="system",
                    source="eval_new_images",
                )
                count += 1
        elif tc_m.get("is_protected") and tc_m.get("crops"):
            for cpath in tc_m["crops"]:
                db_inst.record_candidate_review(
                    asset_id=aid,
                    candidate_type="scene_text_review",
                    crop_path=str(cpath),
                    user_label="pending",
                    notes="scene_text_flag",
                    labeled_by="system",
                    source="eval_new_images",
                )
                count += 1
        elif tc_m.get("active_risk_flag") == "text_machine_edge_overlap":
            for cpath in tc_m.get("crops", []):
                db_inst.record_candidate_review(
                    asset_id=aid,
                    candidate_type="text_edge_review",
                    crop_path=str(cpath),
                    user_label="pending",
                    notes="edge_overlap",
                    labeled_by="system",
                    source="eval_new_images",
                )
                count += 1
    return count


def compute_eval_metrics(temp_db_path: Path, report_path: Path, labels_csv: Path | None = None) -> Dict[str, Any]:
    """Print per-detector P/R, confusion matrix (verdict vs human label), and review rate."""
    import sqlite3

    if not report_path.exists():
        raise FileNotFoundError(f"Evaluation report not found: {report_path}")
    results = json.loads(report_path.read_text(encoding="utf-8"))
    verdict_by_id = {int(r["asset_id"]): r["verdict"] for r in results}

    review_verdicts = {"NEEDS_REVIEW", "DUPLICATE_REVIEW", "NEEDS_REGENERATE"}
    n_total = len(results)
    n_review = sum(1 for r in results if r["verdict"] in review_verdicts)
    review_rate = round(n_review / max(1, n_total), 4)

    rows = []
    if labels_csv and labels_csv.exists():
        with open(labels_csv, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    elif temp_db_path.exists():
        conn = sqlite3.connect(str(temp_db_path))
        conn.row_factory = sqlite3.Row
        try:
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM ground_truth WHERE labeled_by = 'human' AND user_label NOT IN ('pending', 'unlabeled', 'skip')"
                ).fetchall()
            ]
        finally:
            conn.close()

    if not rows:
        return {
            "total_images": n_total,
            "review_rate": review_rate,
            "human_labels_count": 0,
            "status": "not measured (no human labels yet)",
            "detectors": {},
            "confusion_matrix": {},
        }

    buckets = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    confusion = defaultdict(Counter)
    for r in rows:
        aid = int(r.get("asset_id", 0))
        ctype = str(r.get("candidate_type", "other")).lower()
        lbl = str(r.get("user_label", "")).lower()
        if "sparkle" in ctype or "watermark" in ctype:
            det = "gemini_sparkle"
        elif "scene_text" in ctype:
            det = "scene_text"
        elif "edge" in ctype:
            det = "text_edge_overlap"
        elif "text" in ctype:
            det = "text_inpaint"
        else:
            det = ctype

        if lbl == "real":
            buckets[det]["tp"] += 1
        elif lbl in ("not_real", "rejected"):
            buckets[det]["fp"] += 1
        elif lbl == "flagged_watermark":
            buckets["gemini_sparkle"]["fn"] += 1

        ver = verdict_by_id.get(aid, "UNKNOWN")
        confusion[ver][lbl] += 1

    det_metrics = {}
    for det, c in buckets.items():
        tp, fp, fn = c["tp"], c["fp"], c["fn"]
        prec = round(tp / float(tp + fp), 4) if (tp + fp) > 0 else "not measured"
        rec = round(tp / float(tp + fn), 4) if (tp + fn) > 0 else "not measured"
        det_metrics[det] = {"tp": tp, "fp": fp, "fn": fn, "precision": prec, "recall": rec}

    return {
        "total_images": n_total,
        "review_rate": review_rate,
        "human_labels_count": len(rows),
        "status": "measured",
        "detectors": det_metrics,
        "confusion_matrix": {k: dict(v) for k, v in confusion.items()},
    }


def main():
    parser = argparse.ArgumentParser(description="Frozen-pipeline evaluation harness for unseen Gemini images.")
    parser.add_argument("input_dir", type=Path, help="Folder of new images to evaluate.")
    parser.add_argument("--output-dir", type=Path, default=None, help="Temp output directory (defaults to eval_out_<timestamp> inside input parent).")
    parser.add_argument("--report-metrics", action="store_true", help="Report detector precision/recall and confusion matrix from existing temp eval output.")
    parser.add_argument("--labels-csv", type=Path, default=None, help="Optional CSV of human labels for --report-metrics.")
    args = parser.parse_args()

    input_dir = args.input_dir.resolve()
    if not input_dir.is_dir():
        print(f"ERROR: Input directory does not exist: {input_dir}", file=sys.stderr)
        sys.exit(1)

    out_dir = (args.output_dir or (PROJECT_ROOT / "scratch" / f"eval_run_{input_dir.name}")).resolve()
    temp_db_path = out_dir / "eval_temp_catalog.db"
    report_path = out_dir / "eval_report.json"

    if args.report_metrics:
        summary = compute_eval_metrics(temp_db_path, report_path, args.labels_csv)
        print(json.dumps(summary, indent=2))
        sys.exit(0)

    images = collect_images(input_dir)
    if not images:
        print(f"ERROR: No image files found in {input_dir}", file=sys.stderr)
        sys.exit(1)

    main_db = PROJECT_ROOT / "data" / "assets.db"
    conflicts = check_catalog_duplicates(images, main_db)
    if conflicts:
        print(f"REFUSED: {len(conflicts)} image(s) already exist in catalog {main_db} (by SHA-256):", file=sys.stderr)
        for cf in conflicts:
            print(
                f"  - {cf['input_file']} matches existing asset #{cf['existing_asset_id']} "
                f"({cf['existing_filename']}) sha256={cf['sha256']}",
                file=sys.stderr,
            )
        sys.exit(2)

    out_dir.mkdir(parents=True, exist_ok=True)
    # Isolate ALL DB writes and pipeline outputs into out_dir (main catalog data/assets.db untouched!)
    import app.config as app_cfg
    import core.database as core_db
    import core.processors.base as proc_base
    import core.processors.background_processor as bg_proc
    import core.processors.classification_processor as cls_proc
    import core.processors.dedupe_processor as ded_proc
    import core.processors.edge_cleanup_processor as edge_proc
    import core.processors.export_processor as exp_proc
    import core.processors.renaming_processor as ren_proc
    import core.processors.splitter_processor as split_proc
    import core.processors.text_processor as text_proc
    import core.processors.validation_processor as val_proc
    import core.processors.watermark_processor as wm_proc
    import core.pipeline_engine as pe_mod

    temp_out = out_dir / "output"
    temp_out.mkdir(parents=True, exist_ok=True)
    temp_db = core_db.DatabaseManager(db_path=temp_db_path)

    for mod in (
        app_cfg,
        proc_base,
        bg_proc,
        cls_proc,
        ded_proc,
        edge_proc,
        exp_proc,
        ren_proc,
        split_proc,
        text_proc,
        val_proc,
        wm_proc,
        pe_mod,
    ):
        if hasattr(mod, "OUTPUT_DIR"):
            setattr(mod, "OUTPUT_DIR", temp_out)
        if hasattr(mod, "db"):
            setattr(mod, "db", temp_db)

    core_db.db = temp_db

    # Register images cleanly into temporary catalog
    asset_ids = []
    for p in images:
        im = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
        h, w = (im.shape[:2] if im is not None else (0, 0))
        sha = compute_sha256(p)
        aid, _ = temp_db.upsert_asset({
            "filename": p.name,
            "original_path": str(p),
            "current_path": str(p),
            "width": w,
            "height": h,
            "aspect_ratio": round(w / float(max(1, h)), 3),
            "file_size": p.stat().st_size,
            "file_hash": sha,
            "format": p.suffix.lstrip(".").upper(),
            "status": "pending",
        })
        asset_ids.append(aid)

    profile = pe_mod.PipelineProfile.get_preset("Balanced")
    engine = pe_mod.PipelineEngine(profile=profile)

    results = []
    t0 = time.perf_counter()
    for aid in asset_ids:
        asset = temp_db.get_asset(aid)
        res = engine.run_asset(asset, force=True)
        res["original_path"] = asset["original_path"]
        results.append(res)
    elapsed = round(time.perf_counter() - t0, 2)

    report_path.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    sheet_path = out_dir / "eval_contact_sheet.png"
    build_contact_sheet(results, sheet_path)
    enqueued = enqueue_all_candidates(temp_db, results)

    verdicts = Counter(r["verdict"] for r in results)
    review_cnt = sum(1 for r in results if r["verdict"] in ("NEEDS_REVIEW", "DUPLICATE_REVIEW", "NEEDS_REGENERATE"))
    print(json.dumps({
        "status": "completed",
        "temp_catalog": str(temp_db_path),
        "report_path": str(report_path),
        "contact_sheet": str(sheet_path),
        "total_images": len(results),
        "elapsed_sec": elapsed,
        "verdict_counts": dict(verdicts),
        "review_rate": round(review_cnt / max(1, len(results)), 4),
        "candidates_queued_for_review": enqueued,
    }, indent=2))


if __name__ == "__main__":
    main()
