import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine
import cv2
import numpy as np

engine = CollectionSplitterEngine()

for aid in [52, 53, 55, 10]:
    row = db.get_asset(aid)
    if not row:
        print(f"Asset {aid} NOT FOUND")
        continue
    path = row.get("current_path") or row.get("original_path")
    print(f"\n================ ASSET {aid} ================")
    print(f"Filename: {row.get('filename')}")
    print(f"Path: {path}")
    print(f"DB composition: {row.get('composition_type')}, main_cat: {row.get('main_category')}")
    
    comp_type, candidates, explanation, method = engine.analyze_composition(row)
    print(f"Engine comp_type: {comp_type}")
    print(f"Explanation: {explanation}")
    print(f"Candidate count: {len(candidates)}")
    for i, c in enumerate(candidates):
        print(f"  [{i+1}] bbox: ({c['x']}, {c['y']}, {c['width']}, {c['height']}), area={c['width']*c['height']}, conf={c.get('confidence_score')}")
