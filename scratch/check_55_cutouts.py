import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.processors.splitter_processor import SplitterProcessor

a55 = db.get_asset(55)
sp = SplitterProcessor()
res = sp.run(a55)
cands = res.metadata.get("child_assets", [])
print(f"Asset 55 cutouts: {len(cands)}")
for c in cands:
    print(f"  #{c['index']}: ({c['width']}x{c['height']}) -> {c['final_path']}")
