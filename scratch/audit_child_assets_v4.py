import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db

TARGET_IDS = [52, 53, 55, 10]

for aid in TARGET_IDS:
    asset = db.get_asset(aid)
    with db.get_connection() as conn:
        rows = conn.execute(
            "SELECT id, filename, width, height, filter_verdict, pipeline_confidence, metadata_json "
            "FROM assets WHERE parent_asset_id = ? ORDER BY id ASC",
            (aid,)
        ).fetchall()
    print("=" * 70)
    print(f"PARENT ASSET #{aid}: {asset['filename']} ({len(rows)} child cutouts)")
    print(f"{'Child ID':<9} | {'Child Filename':<40} | {'Dimensions':<12} | {'Verdict':<12} | {'Conf':<6}")
    print("-" * 85)
    for r in rows:
        cid, fn, w, h, verd, conf, meta_raw = r
        dim = f"{w}x{h}"
        print(f"#{cid:<8} | {fn[:40]:<40} | {dim:<12} | {verd or 'GAME_READY':<12} | {(conf or 0.0):4.1f}%")
