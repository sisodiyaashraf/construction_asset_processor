import sys, os
sys.path.insert(0, ".")
from core.database import db
from core.processors.splitter_processor import SplitterProcessor
import cv2
import numpy as np

sp = SplitterProcessor()

for aid in [10, 55]:
    a = db.get_asset(aid)
    print(f"\n=================== ASSET #{aid}: {a['filename']} ===================")
    res = sp.run(a)
    children = res.metadata.get("child_assets", [])
    print(f"Total extracted child cutouts: {len(children)}")
    for c in children:
        idx = c["index"]
        w, h = c["width"], c["height"]
        sol = c["signals"]["solidity"]
        fill = c["signals"]["fill"]
        alpha = c["signals"]["alpha_purity"]
        sharp = c["signals"]["sharpness"]
        conf = c["confidence"]
        v = c["verdict"]
        p = c["final_path"]
        print(f"  Child #{idx:02d}: {w:4d}x{h:4d} | sol={sol:.2f} fill={fill:.2f} alpha={alpha:.2f} sharp={sharp:5.1f} | conf={conf:4.1f}% | verdict={v:12s} | file={os.path.basename(p)}")
