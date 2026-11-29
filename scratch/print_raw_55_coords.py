import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine
import cv2

a55 = db.get_asset(55)
engine = CollectionSplitterEngine()
comp, cands, exp = engine.analyze_image_file(a55['original_path'])
for idx, c in enumerate(cands):
    print(f"Cand {idx}: x={c['x']}, y={c['y']}, w={c['width']}, h={c['height']}")
