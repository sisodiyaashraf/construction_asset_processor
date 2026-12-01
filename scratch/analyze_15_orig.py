import sys, os
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from scratch.analyze_classification_3_54_159 import analyze_features

ids = [1, 2, 3, 7, 10, 26, 27, 29, 51, 52, 53, 54, 55, 65, 159]
for aid in ids:
    a = db.get_asset(aid)
    f = analyze_features(a["original_path"])
    q_u = f["min_q_edge"] / max(1e-5, f["max_q_edge"])
    print(f"ID {aid:3d} | aspect={f['aspect']:4.2f} | b_mean={f['border_mean']:5.1f} | b_std={f['border_std']:4.1f} | q_unif={q_u:4.2f} | comps={f['sig_components_count']:2d} | {a['filename']}")
