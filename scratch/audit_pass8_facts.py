import os
import sys
import json
import hashlib
from pathlib import Path

sys.path.insert(0, os.path.abspath("."))
from core.database import db

def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while c := f.read(65536):
            h.update(c)
    return h.hexdigest()

def main():
    ids = [3, 7, 10, 29, 52, 53, 55, 65, 159]
    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute(f"""
            SELECT id, filename, original_path, current_path, file_size, file_hash,
                   main_category, composition_type, model_name, model_version,
                   suggested_filename, filter_verdict, pipeline_last_step
            FROM assets
            WHERE id IN ({','.join(map(str, ids))})
            ORDER BY id ASC
        """)
        rows = [dict(r) for r in cur.fetchall()]

        print("=== 1a. DB vs DISK FACT RECONCILIATION ===")
        for r in rows:
            p = Path(r["original_path"])
            parent_dir = p.parent
            disk_files = os.listdir(parent_dir) if parent_dir.exists() else []
            disk_match = p.name if p.name in disk_files else "MISSING_ON_DISK"
            actual_size = p.stat().st_size if p.exists() else -1
            actual_sha = sha256(p) if p.exists() else "MISSING"
            print(f"\nID {r['id']}:")
            print(f"  DB filename        : {r['filename']}")
            print(f"  Disk os.listdir    : {disk_match}")
            print(f"  DB file_size       : {r['file_size']} | Disk size: {actual_size}")
            print(f"  DB SHA-256         : {r['file_hash']}")
            print(f"  Disk SHA-256       : {actual_sha}")
            print(f"  original_path      : {r['original_path']}")
            print(f"  suggested_filename : {r['suggested_filename']}")

        print("\n=== CHECK ALL FILENAMES MATCHING yellow_ OR _09 OR 7oyv1t ===")
        cur.execute("""
            SELECT id, filename, original_path
            FROM assets
            WHERE parent_asset_id IS NULL
              AND (filename LIKE '%yellow%' OR filename LIKE '%_09%' OR filename LIKE '%7oyv1t%' OR id IN (8,9,10,11,51,52,53,54))
            ORDER BY id ASC
        """)
        for row in cur.fetchall():
            print(f"  ID {row['id']:3d}: {row['filename']} -> {row['original_path']}")

        print("\n=== 1b. CLASSIFICATION NOW FOR #3, #65, #29, #159 ===")
        for cid in [3, 65, 29, 159]:
            cur.execute("SELECT id, filename, main_category, composition_type, model_name, model_version, confidence_score, ai_explanation FROM assets WHERE id = ?", (cid,))
            ar = dict(cur.fetchone())
            cur.execute("SELECT step_results_json FROM pipeline_checkpoints WHERE asset_id = ?", (cid,))
            cp = cur.fetchone()
            cls_res = {}
            if cp and cp["step_results_json"]:
                sr = json.loads(cp["step_results_json"])
                cls_res = sr.get("classification", {})
            print(f"\nAsset #{cid} ({ar['filename']}):")
            print(f"  DB main_category / comp : {ar['main_category']} / {ar['composition_type']}")
            print(f"  DB model_name / version : {ar['model_name']} / {ar['model_version']}")
            print(f"  Checkpoint class step   : {cls_res}")

        print("\n=== 4. GROUND TRUTH SCHEMA & COUNTS ===")
        cur.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='ground_truth'")
        schema = cur.fetchone()
        print("Schema:", schema["sql"] if schema else "MISSING")
        cur.execute("SELECT count(*) as total FROM ground_truth")
        print("Total rows:", cur.fetchone()["total"])
        cur.execute("SELECT user_label, count(*) as cnt FROM ground_truth GROUP BY user_label")
        print("By user_label:", [dict(x) for x in cur.fetchall()])
        cur.execute("SELECT source, count(*) as cnt FROM ground_truth GROUP BY source")
        print("By source:", [dict(x) for x in cur.fetchall()])

if __name__ == "__main__":
    main()
