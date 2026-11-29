import sys, os
sys.path.insert(0, os.path.abspath("."))
from PIL import Image
from core.database import db

for aid in [65, 54, 53]:
    a = db.get_asset(aid)
    im = Image.open(a['original_path'])
    print(f"Asset {aid} ({a['filename']}):")
    print(f"  Category: {a.get('main_category')}, Comp: {a.get('composition_type')}, Format: {im.size}, Mode: {im.mode}")
