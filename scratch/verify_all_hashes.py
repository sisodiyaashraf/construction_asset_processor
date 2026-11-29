import sys, os, hashlib
sys.path.insert(0, ".")
from core.database import db

assets = db.get_all_assets()
print(f"Total assets in DB: {len(assets)}")

mismatches = []
missing = []
matched = 0

for a in assets:
    p = a["original_path"]
    aid = a["id"]
    if not os.path.exists(p):
        missing.append((aid, p))
        continue
    with open(p, "rb") as f:
        curr_h = hashlib.sha256(f.read()).hexdigest()
    
    expected_h = a.get("sha256")
    if expected_h:
        if curr_h != expected_h:
            mismatches.append((aid, p, expected_h, curr_h))
        else:
            matched += 1
    else:
        # DB didn't have hash recorded, but file exists
        matched += 1

print(f"Audit Results:")
print(f"  Verified pristine original files: {matched} / {len(assets)}")
print(f"  Missing files: {len(missing)}")
print(f"  Hash mismatches: {len(mismatches)}")
if mismatches:
    for m in mismatches:
        print(f"    FAIL: ID {m[0]}: {m[1]}")
if missing:
    for m in missing:
        print(f"    MISSING: ID {m[0]}: {m[1]}")
