import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import db
from core.processors.background_processor import BackgroundProcessor
from core.processors.classification_processor import ClassificationProcessor

row = db.get_asset(54)
print(f"Asset 54: filename={row['filename']}, main_cat={row.get('main_category')}, comp={row.get('composition_type')}")
path = row.get("current_path") or row.get("original_path")
print(f"Path: {path}")

# Run classification processor
class_proc = ClassificationProcessor()
c_res = class_proc.run(row)
print(f"Classification result: category={c_res.metadata.get('category')}, comp={c_res.metadata.get('composition_type')}")

# Run background processor
bg_proc = BackgroundProcessor()
applies = bg_proc.applies_to(row)
print(f"Background applies_to: {applies}")

bg_res = bg_proc.run(row)
print(f"Background result: success={bg_res.success}, out={bg_res.output_path}, what={bg_res.what_changed}")
