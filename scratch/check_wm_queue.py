import sqlite3
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
for r in conn.execute("SELECT asset_id, crop_path, box_x, box_y, box_w, box_h, notes FROM ground_truth WHERE source='sparkle_sweep_unverified' LIMIT 5").fetchall():
    print(r)
all_ids = [r[0] for r in conn.execute("SELECT asset_id FROM ground_truth WHERE source='sparkle_sweep_unverified'").fetchall()]
print("Current count:", len(all_ids), "unique assets:", len(set(all_ids)))
