import sys, os
sys.path.insert(0, os.path.abspath("."))
from pathlib import Path
from core.database import db

a51 = db.get_asset(51)
print("Asset 51 row in DB:")
for k, v in a51.items():
    if k in ("id", "filename", "original_path", "current_path", "processed_path"):
        print(f"  {k}: {v}")

p = Path(a51['current_path'])
print(f"Current path exists? {p.exists()}")
