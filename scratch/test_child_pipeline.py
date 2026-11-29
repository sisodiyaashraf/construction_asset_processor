import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine
from core.processors.background_processor import BackgroundProcessor
from core.processors.edge_cleanup_processor import EdgeCleanupProcessor
from core.processors.validation_processor import ValidationProcessor
from core.processors.renaming_processor import RenamingProcessor

bg_proc = BackgroundProcessor()
edge_proc = EdgeCleanupProcessor()
val_proc = ValidationProcessor()
rename_proc = RenamingProcessor()
engine = CollectionSplitterEngine()

row = db.get_asset(55)
path = row.get("current_path") or row.get("original_path")
comp_type, candidates, explanation, method = engine.analyze_composition(row)

img_pil = Image.open(path)
out_dir = Path("output/test_split_child")
out_dir.mkdir(parents=True, exist_ok=True)

cand = candidates[2] # A valid candidate
cx, cy, cw, ch = cand["x"], cand["y"], cand["width"], cand["height"]
comp_img = engine.extract_region(img_pil, cx, cy, cw, ch, padding=10)
raw_cutout = out_dir / "test_cutout_01.png"
comp_img.save(raw_cutout)

child_dict = {
    "id": 9999,
    "filename": raw_cutout.name,
    "current_path": str(raw_cutout),
    "original_path": str(raw_cutout),
    "collection": "extracted_cutouts",
    "main_category": "tool",
    "width": cw,
    "height": ch,
}

print(f"Testing child cutout: {raw_cutout.name}, size=({cw}, {ch})")
# 1. Background removal
bg_applies = bg_proc.applies_to(child_dict)
print(f"Background applies_to: {bg_applies}")
bg_res = bg_proc.run(child_dict)
print(f"Background run: success={bg_res.success}, out={bg_res.output_path}, what={bg_res.what_changed}")
if bg_res.output_path:
    child_dict["current_path"] = str(bg_res.output_path)

# 2. Edge cleanup
edge_res = edge_proc.run(child_dict)
print(f"Edge cleanup run: success={edge_res.success}, out={edge_res.output_path}, what={edge_res.what_changed}")
if edge_res.output_path:
    child_dict["current_path"] = str(edge_res.output_path)

# 3. Validation
val_res = val_proc.run(child_dict)
print(f"Validation run: verdict={val_res.recommended_verdict}, conf={val_res.confidence}, what={val_res.what_changed}")

# 4. Renaming
rename_res = rename_proc.run(child_dict)
print(f"Renaming run: verdict={rename_res.recommended_verdict}, out={rename_res.output_path}, what={rename_res.what_changed}")
