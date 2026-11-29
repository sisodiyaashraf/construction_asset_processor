import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.collection_splitter_engine import CollectionSplitterEngine
from core.database import db

engine = CollectionSplitterEngine()

for aid in [52, 53, 55, 10]:
    a = db.get_asset(aid)
    comp_type, cands, det = engine.analyze_image_file(a['original_path'])
    fn = a['filename'][:30]
    print(f"Asset #{aid} ({fn}):")
    print(f"  comp_type: {comp_type}, cands: {len(cands)}")
    for idx, c in enumerate(cands, 1):
        x, y = c.get('x', 0), c.get('y', 0)
        w, h = c.get('width', 0), c.get('height', 0)
        area = c.get('area', w * h)
        print(f"    [{idx:02d}] bbox=({x}, {y}, {w}x{h}) area={area}")
