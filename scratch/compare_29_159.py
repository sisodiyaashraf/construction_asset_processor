import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from scratch.analyze_classification_3_54_159 import analyze_features

for aid in (29, 159):
    asset = db.get_asset(aid)
    print("=" * 60)
    print(f"ASSET {aid}: {asset['filename']}")
    feats = analyze_features(asset['original_path'])
    for k, v in feats.items():
        print(f"  {k}: {v}")
