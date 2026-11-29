import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.collection_splitter_engine import CollectionSplitterEngine
from core.database import db

engine = CollectionSplitterEngine()
for aid in [3, 7]:
    a = db.get_asset(aid)
    comp_type, cands, det = engine.analyze_image_file(a['original_path'])
    fn = a['filename']
    print(f"Asset {aid} ({fn}):")
    print(f"  comp_type: {comp_type}")
    print(f"  candidates: {len(cands)}")
    print(f"  details: {det[:80]}")
