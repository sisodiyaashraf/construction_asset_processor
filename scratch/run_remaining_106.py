"""
Process the remaining 106 un-processed catalog parent assets through the current pipeline
so all ready cutouts, scenes, sprite sheets, and split objects are generated and available
for download / direct transfer in the Export tab.
"""
import hashlib
import json
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.pipeline_engine import PipelineEngine, PipelineProfile
from core.processors.export_processor import query_game_ready_assets


def verify_161_sha256(db_path: Path):
    c = sqlite3.connect(str(db_path))
    rows = c.execute(
        "SELECT id, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL ORDER BY id"
    ).fetchall()
    c.close()
    bad = []
    for aid, op, fh in rows:
        p = Path(op)
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest().lower() != str(fh).lower():
            bad.append(aid)
    return len(rows) - len(bad), len(rows), bad


def main():
    db_path = ROOT / "data" / "assets.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    pending_rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT * FROM assets
            WHERE parent_asset_id IS NULL
              AND COALESCE(filter_verdict, '') NOT IN ('GAME_READY', 'SPLIT_COMPLETE', 'NEEDS_REVIEW', 'DUPLICATE_REVIEW')
            ORDER BY id ASC
            """
        ).fetchall()
    ]
    conn.close()

    print(f"Found {len(pending_rows)} un-processed parent assets to generate.", flush=True)
    pe = PipelineEngine(PipelineProfile.get_preset("Balanced"))
    results = []
    t_start = time.perf_counter()

    for idx, asset in enumerate(pending_rows, start=1):
        aid = int(asset["id"])
        t0 = time.perf_counter()
        res = pe.run_asset(dict(asset), force=True)
        dt = round(time.perf_counter() - t0, 2)

        c = sqlite3.connect(str(db_path))
        c.row_factory = sqlite3.Row
        ch_rows = c.execute(
            "SELECT filter_verdict, pipeline_status FROM assets WHERE parent_asset_id = ?",
            (aid,),
        ).fetchall()
        c.close()
        ch_counts = dict(Counter((r["filter_verdict"] or r["pipeline_status"] or "UNKNOWN") for r in ch_rows))
        res["children_counts"] = ch_counts
        results.append(res)

        elapsed_min = round((time.perf_counter() - t_start) / 60.0, 1)
        print(
            f"[{idx:3d}/{len(pending_rows)}] #{aid:3d} {asset['filename'][:42]:42s} -> "
            f"{res['verdict']:16s} conf={res['confidence']:5.1f} ch={ch_counts} ({dt:.1f}s | {elapsed_min:.1f}m elapsed)",
            flush=True,
        )

    total_sec = round(time.perf_counter() - t_start, 2)
    out_json = ROOT / "reports" / "validation" / "remaining_106_results.json"
    out_json.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")

    # Summary across full 161 catalog
    c = sqlite3.connect(str(db_path))
    p_verdicts = dict(
        Counter(
            r[0] or "(none)"
            for r in c.execute("SELECT filter_verdict FROM assets WHERE parent_asset_id IS NULL").fetchall()
        )
    )
    c.close()

    a_clean, counts_clean = query_game_ready_assets("clean_only")
    a_adv, counts_adv = query_game_ready_assets("clean_and_advisory")
    ok_cnt, tot_cnt, bad_ids = verify_161_sha256(db_path)

    print("\n" + "=" * 72, flush=True)
    print(f"DONE: processed {len(results)} assets in {total_sec:.1f}s ({total_sec/60.0:.2f} min)", flush=True)
    print(f"Full 161 parent verdicts: {p_verdicts}", flush=True)
    print(f"Export Clean Only total: {len(a_clean)} | breakdown={counts_clean}", flush=True)
    print(f"Export Clean+Advisory total: {len(a_adv)} | breakdown={counts_adv}", flush=True)
    print(f"161 Originals SHA-256 Integrity: {ok_cnt}/{tot_cnt} OK | bad={bad_ids}", flush=True)


if __name__ == "__main__":
    main()
