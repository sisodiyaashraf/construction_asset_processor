import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.processors.splitter_processor import SplitterProcessor

a55 = db.get_asset(55)
sp = SplitterProcessor()
res = sp.run(a55)
cands = res.metadata.get("child_assets", [])
for c in cands:
    cb = c.get("crop_box") or (c['width'], c['height'])
    print(f"Item #{c['index']}: box={cb}")
