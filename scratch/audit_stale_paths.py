import sys, os
sys.path.insert(0, ".")
from core.database import db

with db.get_connection() as conn:
    c = conn.cursor()
    c.execute("""
        SELECT id, filename, original_path, current_path, processed_path
        FROM assets
        WHERE parent_asset_id IS NULL
    """)
    rows = c.fetchall()

print(f"Total root catalog assets: {len(rows)}")

inconsistencies = []

for r in rows:
    aid, fname, orig, curr, proc = r
    
    orig_exists = os.path.exists(orig) if orig else False
    curr_exists = os.path.exists(curr) if curr else False
    proc_exists = os.path.exists(proc) if proc else False
    
    issues = []
    if not orig_exists:
        issues.append(f"original_path missing on disk: {orig}")
    if curr and not curr_exists:
        issues.append(f"current_path missing on disk: {curr}")
    if proc and not proc_exists:
        issues.append(f"processed_path missing on disk: {proc}")
        
    # Check if current_path diverges from original_path or processed_path
    if curr and orig and curr != orig:
        issues.append(f"current_path != original_path ('{os.path.basename(curr)}' vs '{os.path.basename(orig)}')")
    if proc and orig and proc != orig:
        issues.append(f"processed_path exists ('{os.path.basename(proc)}')")
        
    if issues:
        inconsistencies.append((aid, fname, orig, curr, proc, issues))

print(f"Inconsistent / Diverged Rows: {len(inconsistencies)} / {len(rows)}")
for aid, fname, orig, curr, proc, issues in inconsistencies:
    print(f"\nAsset #{aid:3d} ({fname}):")
    for iss in issues:
        print(f"  - {iss}")
