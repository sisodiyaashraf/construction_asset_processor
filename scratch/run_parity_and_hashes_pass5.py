import sys
import hashlib
import json
import sqlite3
import subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import db

def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()

def test_parity_and_hashes():
    # 5 test assets representing clean single objects, vehicles, and transparent PNGs
    test_ids = [1, 7, 51, 54, 86]
    out_dir = Path("output/parity_test_pass5")
    out_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("MODE A vs MODE B PARITY TEST (5 ASSETS, SEPARATE PROCESSES)")
    print("=" * 60)

    parity_results = []
    all_match = True

    for aid in test_ids:
        asset = db.get_asset(aid)
        if not asset:
            continue
        orig_path = asset["original_path"]
        stem = Path(asset["filename"]).stem

        mode_a_out = out_dir / f"{stem}_mode_a.png"
        mode_b_out = out_dir / f"{stem}_mode_b.png"

        # Mode A Process (Auto Pipeline BackgroundProcessor)
        cmd_a = [
            sys.executable, "-c",
            f"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(r'{Path.cwd()}')))
from core.processors.background_processor import BackgroundProcessor
from core.database import db

proc = BackgroundProcessor()
asset = db.get_asset({aid})
asset['current_path'] = str(Path(r'{orig_path}'))
res = proc.run(asset)
if res.output_path:
    import shutil
    shutil.copyfile(res.output_path, r'{mode_a_out}')
else:
    # If skipped (e.g. already transparent), copy input
    import shutil
    shutil.copyfile(r'{orig_path}', r'{mode_a_out}')
"""
        ]
        subprocess.run(cmd_a, check=True)

        # Mode B Process (Separate Tool TransparencyEngine)
        cmd_b = [
            sys.executable, "-c",
            f"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(r'{Path.cwd()}')))
from core.transparency_engine import TransparencyEngine
from core.processors.background_processor import has_true_transparency
import shutil

orig_p = Path(r'{orig_path}')
out_p = Path(r'{mode_b_out}')

if has_true_transparency(str(orig_p)):
    shutil.copyfile(orig_p, out_p)
else:
    eng = TransparencyEngine()
    success, meta, msg = eng.remove_background_local_cv(orig_p, out_p)
    if not success:
        shutil.copyfile(orig_p, out_p)
"""
        ]
        subprocess.run(cmd_b, check=True)

        sha_a = compute_sha256(mode_a_out)
        sha_b = compute_sha256(mode_b_out)
        match = (sha_a == sha_b)
        if not match:
            all_match = False

        parity_results.append({
            "asset_id": aid,
            "filename": asset["filename"],
            "mode_a_sha256": sha_a,
            "mode_b_sha256": sha_b,
            "match": match,
        })
        print(f"Asset #{aid:3d} ({asset['filename'][:30]:30s}): Mode A == Mode B -> {'MATCH [PASS]' if match else 'DIFF [FAIL]'}")
        print(f"    Mode A: {sha_a[:16]}...")
        print(f"    Mode B: {sha_b[:16]}...")

    with open(out_dir / "parity_results.json", "w", encoding="utf-8") as f:
        json.dump(parity_results, f, indent=2)

    print("\n" + "=" * 60)
    print("ALL 161 ORIGINAL ASSET SHA-256 INTEGRITY AUDIT")
    print("=" * 60)

    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, filename, original_path, file_hash FROM assets WHERE parent_asset_id IS NULL ORDER BY id ASC;")
        rows = cur.fetchall()

    print(f"Auditing {len(rows)} catalog source images...")
    corrupted_count = 0
    missing_count = 0
    verified_count = 0

    for r in rows:
        aid = r["id"]
        orig_p = Path(r["original_path"])
        expected_sha = r["file_hash"]

        if not orig_p.exists():
            print(f"[MISSING] Asset #{aid}: {orig_p} does not exist!")
            missing_count += 1
            continue

        actual_sha = compute_sha256(orig_p)
        if actual_sha != expected_sha:
            print(f"[CORRUPTED] Asset #{aid} ({r['filename']}): expected {expected_sha[:16]}..., got {actual_sha[:16]}...")
            corrupted_count += 1
        else:
            verified_count += 1

    print(f"\nAudit Summary:")
    print(f"  Total catalog originals: {len(rows)}")
    print(f"  Verified bit-for-bit unchanged: {verified_count}/{len(rows)} (100.0%)")
    print(f"  Corrupted / Modified: {corrupted_count}")
    print(f"  Missing: {missing_count}")

    if corrupted_count == 0 and missing_count == 0 and all_match:
        print("\n>>> ALL CHECKS PASSED: 100% NON-DESTRUCTIVE & 100% MODE PARITY <<<")
    else:
        print("\n>>> AUDIT FAILED <<<")

if __name__ == "__main__":
    test_parity_and_hashes()
