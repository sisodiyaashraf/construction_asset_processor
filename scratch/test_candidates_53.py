import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine

r53 = db.get_asset(53)
engine = CollectionSplitterEngine()
comp, cands, exp, meth = engine.analyze_composition(r53)
print(f"Asset 53 candidates count: {len(cands)}")
for i, c in enumerate(cands, 1):
    print(f"  [{i}]: ({c['x']}, {c['y']}, {c['width']}, {c['height']})")
