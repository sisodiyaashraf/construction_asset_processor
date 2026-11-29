import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import db

print("--- DB INSPECTION FOR 15 TARGET ASSETS ---")
target_ids = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]
for aid in target_ids:
    r = db.get_asset(aid)
    if r:
        print(f"ID {aid:3d} | file={r['filename'][:30]:<30} | orig={Path(r['original_path']).name} | curr={Path(r.get('current_path') or '').name} | verdict={r.get('filter_verdict')} | conf={r.get('pipeline_confidence')}")
    else:
        print(f"ID {aid:3d} | NOT FOUND")
