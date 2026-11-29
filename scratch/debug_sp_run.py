import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.processors.splitter_processor import SplitterProcessor

sp = SplitterProcessor()
a10 = db.get_asset(10)
res = sp.run(a10)
print("Asset 10 child assets count:", len(res.metadata.get("child_assets", [])))
for idx, c in enumerate(res.metadata.get("child_assets", []), 1):
    print(f"  #{idx}: box={c.get('crop_box') or (c['width'], c['height'])}")

a55 = db.get_asset(55)
res55 = sp.run(a55)
print("Asset 55 child assets count:", len(res55.metadata.get("child_assets", [])))
for idx, c in enumerate(res55.metadata.get("child_assets", []), 1):
    print(f"  #{idx}: box={c.get('crop_box') or (c['width'], c['height'])}")
