import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2
import numpy as np
from core.database import db
from core.collection_splitter_engine import CollectionSplitterEngine
from core.processors.classification_processor import ClassificationProcessor

split_engine = CollectionSplitterEngine()
class_proc = ClassificationProcessor()

trace_ids = [3, 54, 159]

print("=== CLASSIFICATION & COMPOSITION FEATURE TRACE ===")
for aid in trace_ids:
    row = db.get_asset(aid)
    orig_path = row["original_path"]
    filename = row["filename"]
    img = cv2.imread(orig_path)
    h, w = img.shape[:2]
    aspect_ratio = w / float(h)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # 1. Border std
    border_pixels = np.concatenate([
        gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]
    ])
    border_std = float(np.std(border_pixels))
    border_mean = float(np.mean(border_pixels))

    # 2. Edge density per quadrant
    edges = cv2.Canny(gray, 60, 150)
    mid_x, mid_y = w // 2, h // 2
    q1 = float(np.count_nonzero(edges[:mid_y, :mid_x])) / float(mid_x * mid_y)
    q2 = float(np.count_nonzero(edges[:mid_y, mid_x:])) / float(mid_x * mid_y)
    q3 = float(np.count_nonzero(edges[mid_y:, :mid_x]) / float(mid_x * mid_y))
    q4 = float(np.count_nonzero(edges[mid_y:, mid_x:]) / float(mid_x * mid_y))
    min_q = min(q1, q2, q3, q4)
    mean_q = (q1 + q2 + q3 + q4) / 4.0

    # 3. Component count from splitter engine
    comp_type, candidates, explanation, method = split_engine.analyze_composition(orig_path)
    comp_count = len(candidates)

    # 4. Classification processor result
    cls_res = class_proc.run(row)

    print(f"\n--- ASSET #{aid}: {filename} ---")
    print(f"Dimensions: {w}x{h} px | Aspect Ratio: {aspect_ratio:.2f}")
    print(f"Border Std: {border_std:.2f} | Border Mean: {border_mean:.2f}")
    print(f"Quadrant Edge Densities: Q1(TL)={q1:.4f}, Q2(TR)={q2:.4f}, Q3(BL)={q3:.4f}, Q4(BR)={q4:.4f}")
    print(f"Min Quadrant: {min_q:.4f} | Mean Quadrant: {mean_q:.4f}")
    print(f"Splitter Candidates: {comp_count} components")
    print(f"Splitter Decision: '{comp_type}' via method '{method}'")
    print(f"Explanation: {explanation}")
    print(f"Classification Category: '{cls_res.metadata.get('category')}' (conf: {cls_res.confidence})")

    # Trace Rule
    if comp_type == "Background Scene":
        rule = "RULE_SCENE_DETECT: min_q > 0.02 and mean_q > 0.05 and border_std > 22.0 (Full panoramic scene across all 4 quadrants)"
    elif comp_count > 1:
        rule = f"RULE_MULTI_OBJECT: is_multi=True with {comp_count} separated candidate bounding boxes"
    else:
        rule = "RULE_SINGLE_OBJECT: Isolated foreground object with low border variance"
    print(f"Deciding Rule: {rule}")
