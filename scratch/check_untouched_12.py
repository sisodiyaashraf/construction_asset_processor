import json
import sys
from pathlib import Path
sys.path.insert(0, ".")
from core.database import db

# Check EVERY remaining ID from 1..161 that wasn't in our earlier pipeline_checkpoints/gt/seed11 list,
# plus check all reports/*.json, reports/validation/*.png filenames, and Pass 8/9 logs.
CANDS = [83, 91, 92, 93, 104, 110, 125, 129, 139, 140, 148, 150]
for aid in CANDS:
    a = db.get_asset(aid)
    stem = Path(a["filename"]).stem
    hits_found = []
    for p in Path("reports").rglob("*"):
        if p.is_file():
            if f"_{aid}." in p.name or f"id{aid}_" in p.name or f"id_{aid}_" in p.name or stem in p.name:
                hits_found.append(str(p))
            elif p.suffix in (".json", ".txt", ".md", ".csv"):
                txt = p.read_text(encoding="utf-8", errors="ignore")
                if stem in txt or f": {aid}," in txt or f"ID {aid:3d}" in txt or f"ID #{aid:3d}" in txt:
                    hits_found.append(f"content:{p.name}")
    print(f"ID {aid:3d} ({a['filename']}): mentions={hits_found}")
