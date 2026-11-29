
import sys
from pathlib import Path
sys.path.insert(0, ".")
import cv2

mode = sys.argv[1]
input_path = Path(sys.argv[2])
output_path = Path(sys.argv[3])

if mode == "mode_a":
    from core.processors.background_processor import BackgroundProcessor
    bp = BackgroundProcessor()
    res = bp.run({"id": 999, "filename": input_path.name, "current_path": str(input_path), "original_path": str(input_path), "main_category": "vehicle"})
    import shutil
    shutil.copy2(res.output_path, output_path)
elif mode == "mode_b":
    from core.transparency_engine import TransparencyEngine
    te = TransparencyEngine()
    cv2.setRNGSeed(42)
    te.remove_background_local_cv(input_path, output_path)
