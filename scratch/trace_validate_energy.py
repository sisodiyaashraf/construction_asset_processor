import sys, os
sys.path.insert(0, os.path.abspath("."))
import hashlib, json, cv2, numpy as np
from pathlib import Path
from core.database import db

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()

for aid in (51, 55):
    print("=" * 70)
    print(f"TRACING ASSET {aid}")
    cp = db.get_pipeline_checkpoint(aid)
    step_results = cp.get("step_results", {})
    
    # What was current_path right before validate?
    # Step order: dedupe, classification, text_cleanup, watermark_cleanup, splitter, background_removal, edge_cleanup, validate, renaming
    # Let's see what output_path each step had:
    for s in ["text_cleanup", "watermark_cleanup", "background_removal", "edge_cleanup"]:
        if s in step_results:
            print(f"  Step {s:20}: output_path = {step_results[s].get('output_path')}")
            
    # In validate:
    # file_path = Path(asset.get("processed_path") or asset.get("current_path") or asset.get("original_path") or "")
    # before_path = asset.get("pipeline_before_path") or asset.get("original_path")
    # What was working_asset["current_path"] when validate ran?
    # It was step_results["edge_cleanup"]["output_path"], or if background_removal ran, background_removal!
    
    bg_out = step_results.get("background_removal", {}).get("output_path")
    edge_out = step_results.get("edge_cleanup", {}).get("output_path")
    print(f"bg_out: {bg_out}")
    print(f"edge_out: {edge_out}")
    
    # What was original_path?
    asset = db.get_asset(aid)
    orig_path = asset['original_path']
    print(f"orig_path: {orig_path}")
    print(f"orig_path hash: {sha256(orig_path)}")
    
    # Now let's see what file was read as file_path in validate:
    # If edge_out is None or edge_cleanup did not change current_path, what was current_path?
    # Wait! In step_results['edge_cleanup']:
    print(f"edge_cleanup result: {step_results.get('edge_cleanup')}")
    
    # Now let's calculate the energy on original vs background_removal vs edge_cleanup vs inpaint_path!
    if aid == 51:
        wm_out = step_results.get("watermark_cleanup", {}).get("output_path")
        print(f"wm_out: {wm_out}")
        print(f"wm_out hash: {sha256(wm_out)}")
        
        c = step_results["watermark_cleanup"]["metadata"]["candidates"][0]
        bx, by, bw, bh = c['x'], c['y'], c['width'], c['height']
        print(f"Box: {bx}, {by}, {bw}, {bh}")
        
        # Read orig:
        im_orig = cv2.imread(orig_path)
        roi_orig = im_orig[by:by+bh, bx:bx+bw]
        gray_orig = cv2.cvtColor(roi_orig, cv2.COLOR_BGR2GRAY)
        e_orig = float(np.mean(np.abs(cv2.Sobel(gray_orig, cv2.CV_32F, 1, 0, ksize=3))))
        print(f"Energy on ORIGINAL in candidate box: {e_orig:.4f}")
        
        # Read wm_out:
        im_wm = cv2.imread(wm_out)
        roi_wm = im_wm[by:by+bh, bx:bx+bw]
        gray_wm = cv2.cvtColor(roi_wm, cv2.COLOR_BGR2GRAY)
        e_wm = float(np.mean(np.abs(cv2.Sobel(gray_wm, cv2.CV_32F, 1, 0, ksize=3))))
        print(f"Energy on WM_CLEANED in candidate box: {e_wm:.4f}")
        
        # Read edge_cleanup or bg_out:
        if edge_out and Path(edge_out).exists():
            im_edge = cv2.imread(edge_out)
            print(f"im_edge shape: {im_edge.shape}")
            roi_edge = im_edge[by:by+bh, bx:bx+bw]
            gray_edge = cv2.cvtColor(roi_edge[:, :, :3], cv2.COLOR_BGR2GRAY)
            e_edge = float(np.mean(np.abs(cv2.Sobel(gray_edge, cv2.CV_32F, 1, 0, ksize=3))))
            print(f"Energy on EDGE_CLEANUP in candidate box: {e_edge:.4f}")
            
    elif aid == 55:
        text_out = step_results.get("text_cleanup", {}).get("output_path")
        print(f"text_out: {text_out}")
        print(f"text_out hash: {sha256(text_out)}")
        
        r = step_results["text_cleanup"]["metadata"]["regions"][0]
        bx, by, bw, bh = r['box_x'], r['box_y'], r['box_w'], r['box_h']
        print(f"Box: {bx}, {by}, {bw}, {bh}")
        
        im_orig = cv2.imread(orig_path)
        roi_orig = im_orig[by:by+bh, bx:bx+bw]
        gray_orig = cv2.cvtColor(roi_orig, cv2.COLOR_BGR2GRAY)
        e_orig = float(np.mean(np.abs(cv2.Sobel(gray_orig, cv2.CV_32F, 1, 0, ksize=3))))
        print(f"Energy on ORIGINAL in candidate box: {e_orig:.4f}")
        
        im_text = cv2.imread(text_out)
        roi_text = im_text[by:by+bh, bx:bx+bw]
        gray_text = cv2.cvtColor(roi_text, cv2.COLOR_BGR2GRAY)
        e_text = float(np.mean(np.abs(cv2.Sobel(gray_text, cv2.CV_32F, 1, 0, ksize=3))))
        print(f"Energy on TEXT_CLEANED in candidate box: {e_text:.4f}")
        
        if edge_out and Path(edge_out).exists():
            im_edge = cv2.imread(edge_out)
            print(f"im_edge shape: {im_edge.shape}")
            roi_edge = im_edge[by:by+bh, bx:bx+bw]
            gray_edge = cv2.cvtColor(roi_edge[:, :, :3], cv2.COLOR_BGR2GRAY)
            e_edge = float(np.mean(np.abs(cv2.Sobel(gray_edge, cv2.CV_32F, 1, 0, ksize=3))))
            print(f"Energy on EDGE_CLEANUP in candidate box: {e_edge:.4f}")
