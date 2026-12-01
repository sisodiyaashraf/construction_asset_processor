import sys, os, cv2, numpy as np
from pathlib import Path
sys.path.insert(0, os.path.abspath("."))
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine

def main():
    with db.get_connection() as conn:
        cur = conn.cursor()
        for aid in [3, 7, 10, 29, 31, 52, 53, 55, 65, 124, 159]:
            cur.execute("SELECT id, filename, original_path, current_path, width, height, color_mode, has_transparency, main_category, composition_type FROM assets WHERE id=?", (aid,))
            r = dict(cur.fetchone())
            img = cv2.imread(r["original_path"], cv2.IMREAD_UNCHANGED)
            ch = img.shape[2] if len(img.shape) == 3 else 1
            alpha_min = int(img[:,:,3].min()) if ch == 4 else -1
            print(f"ID {aid:3d} | {r['filename']:50s} | shape={img.shape} | alpha_min={alpha_min} | DB cat={r['main_category']} | comp={r['composition_type']}")

    # Inspect 52 and 53 boxes using CollectionSplitterEngine vs SplitterProcessor
    eng = CollectionSplitterEngine()
    out_dir = Path("reports/validation/splitter_52_53_debug")
    out_dir.mkdir(parents=True, exist_ok=True)
    for aid in [52, 53]:
        a = db.get_asset(aid)
        comp, regions, expl, method = eng.analyze_composition(a["original_path"])
        print(f"\nSplitter analyze_composition for #{aid}: comp={comp}, raw_regions={len(regions)}, method={method}")
        img = cv2.imread(a["original_path"])
        vis = img.copy()
        for idx, reg in enumerate(regions, 1):
            x, y, w, h = reg["x"], reg["y"], reg["width"], reg["height"]
            cv2.rectangle(vis, (x, y), (x+w, y+h), (0, 0, 255), 3)
            cv2.putText(vis, str(idx), (x+5, y+30), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 0, 0), 2)
            print(f"  Region #{idx:2d}: ({x}, {y}, {w}x{h}) sol={reg.get('solidity')} fill={reg.get('fill_ratio')}")
        cv2.imwrite(str(out_dir / f"asset_{aid}_raw_boxes_{len(regions)}.png"), vis)

if __name__ == "__main__":
    main()
