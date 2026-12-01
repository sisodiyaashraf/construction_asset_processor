import sys
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0, ".")
from core.database import db
from core.watermark_engine import load_sparkle_template, compute_masked_ncc_map

tpl = load_sparkle_template()  # 108x108
h_t, w_t = tpl.shape
star_core = tpl > 0.55
star_full = tpl > 0.25
yy, xx = np.mgrid[0:h_t, 0:w_t]
notches = (~star_full) & (tpl < 0.05) & (np.abs(xx - 54) < 42) & (np.abs(yy - 54) < 42)


def evaluate_patch_gates(patch_bgr: np.ndarray, corner_name: str):
    """Return (passed_gates, score, diag_dict)."""
    gray = cv2.cvtColor(patch_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    ph, pw = gray.shape
    sc = cv2.resize(star_core.astype(np.uint8), (pw, ph), interpolation=cv2.INTER_NEAREST).astype(bool)
    nc = cv2.resize(notches.astype(np.uint8), (pw, ph), interpolation=cv2.INTER_NEAREST).astype(bool)
    sf = cv2.resize(star_full.astype(np.uint8), (pw, ph), interpolation=cv2.INTER_NEAREST).astype(bool)

    # 1. Structure inside template footprint: std + Sobel gradient magnitude
    patch_std = float(np.std(gray))
    foot_std = float(np.std(gray[sf])) if np.any(sf) else patch_std
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad = np.hypot(gx, gy)
    edge_energy = float(np.mean(grad[sf])) if np.any(sf) else 0.0

    # Flat white / flat gray rejection
    if patch_std < 4.0 or edge_energy < 4.0:
        return False, 0.0, {"reason": "flat_corner", "std": patch_std, "edge": edge_energy}

    # 2. Contrast & Neutral Brightness signature:
    # Star center is strictly brighter than surrounding concave notches, not thick black ink
    core_vals = gray[sc]
    notch_vals = gray[nc]
    dL_all = float(np.mean(core_vals) - np.mean(notch_vals))
    nw_c = core_vals < 248.0
    nw_n = notch_vals < 248.0
    dL_nw = float(np.mean(core_vals[nw_c]) - np.mean(notch_vals[nw_n])) if (np.any(nw_c) and np.any(nw_n)) else dL_all
    dark_core = float(np.mean(core_vals < 65.0))
    nw_core_frac = float(np.mean(nw_c))

    # Color saturation inside core
    b, g, r = patch_bgr[:, :, 0][sc].astype(np.float32), patch_bgr[:, :, 1][sc].astype(np.float32), patch_bgr[:, :, 2][sc].astype(np.float32)
    chroma = float(np.mean(np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)))

    # Standard unmasked NCC vs White-clip-aware masked NCC
    tpl_r = cv2.resize(tpl, (pw, ph), interpolation=cv2.INTER_AREA)
    u_ncc = float(cv2.matchTemplate(gray, tpl_r, cv2.TM_CCOEFF_NORMED)[0, 0])
    m_ncc = float(compute_masked_ncc_map(gray, tpl_r)[0, 0])

    # Contrast signature: positive dL (+8 overall or nonwhite +20 with nonwhite core >= 0.20),
    # no heavy black cartoon ink in star core (dark_core <= 0.12), not pure saturated solid paint without highlight
    if dL_all < 6.0 and dL_nw < 25.0:
        return False, 0.0, {"reason": "no_positive_contrast", "dL_all": dL_all, "dL_nw": dL_nw}
    if dark_core > 0.12:
        return False, 0.0, {"reason": "dark_ink_object", "dark_core": dark_core}
    if u_ncc < 0.05:
        return False, 0.0, {"reason": "negative_unmasked_ncc", "u_ncc": u_ncc}
    if chroma > 65.0 and u_ncc < 0.25:
        return False, 0.0, {"reason": "chromatic_object", "chroma": chroma, "u_ncc": u_ncc}

    # For TL/TR/BL corners: require full unmasked NCC (white-clipped curve matching only allowed in BR, OR require >= 40% nonwhite & 4-quadrant support)
    if corner_name != "Bottom-Right":
        # Check full unmasked correlation (prevent random tire/car curves overlapping white corner edges from faking stars)
        if u_ncc < 0.50:
            return False, u_ncc, {"reason": "non_br_requires_full_star", "u_ncc": u_ncc, "m_ncc": m_ncc}
        score = u_ncc
    else:
        # In BR: reject pure tiny object slivers (<20% nonwhite core AND low unmasked NCC)
        if nw_core_frac < 0.20 and u_ncc < 0.30:
            return False, u_ncc, {"reason": "tiny_nonwhite_sliver", "nw_core": nw_core_frac, "u_ncc": u_ncc}
        score = m_ncc

    return True, round(score, 4), {
        "u_ncc": round(u_ncc, 4),
        "m_ncc": round(m_ncc, 4),
        "std": round(patch_std, 2),
        "edge": round(edge_energy, 2),
        "dL_all": round(dL_all, 1),
        "dL_nw": round(dL_nw, 1),
        "dark_core": round(dark_core, 3),
        "chroma": round(chroma, 1),
    }


def scan_best_candidate_in_roi(img_bgr: np.ndarray, x1: int, y1: int, x2: int, y2: int, corner_name: str):
    gray = cv2.cvtColor(img_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    roi = gray[y1:y2, x1:x2]
    if roi.shape[0] < 108 or roi.shape[1] < 108:
        return False, 0.0, (x1, y1, 0, 0), {"reason": "too_small"}
    if corner_name != "Bottom-Right":
        nmap = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
    else:
        nmap = compute_masked_ncc_map(roi, tpl)
    _, mv, _, ml = cv2.minMaxLoc(nmap)
    gx, gy = x1 + int(ml[0]), y1 + int(ml[1])
    patch = img_bgr[gy : gy + 108, gx : gx + 108]
    ok, sc, diag = evaluate_patch_gates(patch, corner_name)
    return ok, sc, (gx, gy, 108, 108), diag


def main():
    with db.get_connection() as conn:
        rows = conn.execute("SELECT id, filename, original_path FROM assets WHERE parent_asset_id IS NULL ORDER BY id").fetchall()

    # Fresh 40 IDs (DO NOT tune on them - strictly exclude them from 200-random-corner calibration too!)
    FRESH_40 = {5, 8, 9, 14, 17, 19, 28, 30, 40, 42, 45, 48, 49, 59, 71, 74, 84, 94, 96, 99, 100, 105, 106, 107, 109, 112, 117, 118, 121, 127, 128, 142, 147, 151, 153, 154, 155, 156, 157, 161}

    # 1) 200+ random non-BR corners across DEV + TARGET (non-Fresh40) assets -> negative distribution
    neg_all = []
    neg_structured = []
    flat_rejected = 0
    roi_size = 220
    for r in rows:
        if r["id"] in FRESH_40:
            continue
        img = cv2.imread(r["original_path"], cv2.IMREAD_COLOR)
        if img is None:
            continue
        ih, iw = img.shape[:2]
        for cname, x1, y1, x2, y2 in [
            ("Bottom-Left", 0, max(0, ih - roi_size), min(iw, roi_size), ih),
            ("Top-Right", max(0, iw - roi_size), 0, iw, min(ih, roi_size)),
            ("Top-Left", 0, 0, min(iw, roi_size), min(ih, roi_size)),
        ]:
            ok, sc, box, diag = scan_best_candidate_in_roi(img, x1, y1, x2, y2, cname)
            neg_all.append(sc if ok else 0.0)
            if ok:
                neg_structured.append((r["id"], cname, sc, diag))
            elif diag.get("reason") == "flat_corner":
                flat_rejected += 1
            if len(neg_all) >= 200:
                break
        if len(neg_all) >= 200:
            break

    # Also test structured BR hits on DEV + TARGET (non-Fresh40) to find threshold gap cleanly
    dev_br_scores = []
    for r in rows:
        if r["id"] in FRESH_40:
            continue
        img = cv2.imread(r["original_path"], cv2.IMREAD_COLOR)
        if img is None:
            continue
        ih, iw = img.shape[:2]
        ok, sc, box, diag = scan_best_candidate_in_roi(img, max(0, iw - roi_size), max(0, ih - roi_size), iw, ih, "Bottom-Right")
        if ok and sc >= 0.45:
            dev_br_scores.append((r["id"], sc, diag))

    neg_arr = np.array(neg_all, dtype=np.float32)
    str_arr = np.array([x[2] for x in neg_structured], dtype=np.float32) if neg_structured else np.array([0.0])
    print("=== 200 RANDOM NON-BR CORNERS (EXCLUDING FRESH 40) ===")
    print(f"Total evaluated={len(neg_arr)} | flat_rejected={flat_rejected} | structured_passing_gates={len(neg_structured)}")
    print(f"All-200 score dist      : min={neg_arr.min():.4f}, median={np.median(neg_arr):.4f}, P95={np.percentile(neg_arr,95):.4f}, P99={np.percentile(neg_arr,99):.4f}, max={neg_arr.max():.4f}")
    if len(neg_structured):
        print(f"Structured-neg dist     : min={str_arr.min():.4f}, median={np.median(str_arr):.4f}, P95={np.percentile(str_arr,95):.4f}, max={str_arr.max():.4f}")
        print("Top 5 structured negatives:", sorted(neg_structured, key=lambda x: x[2], reverse=True)[:5])

    print(f"\nDev/Target BR candidates >= 0.45 passing new structure+contrast gates ({len(dev_br_scores)}):")
    for aid, sc, diag in sorted(dev_br_scores, key=lambda x: x[1], reverse=True):
        print(f"  ID {aid:3d}: score={sc:.4f} uNCC={diag['u_ncc']:.3f} mNCC={diag['m_ncc']:.3f} std={diag['std']:.1f} edge={diag['edge']:.1f} dL={diag['dL_all']:+.1f} dL_nw={diag['dL_nw']:+.1f}")

    # Test candidate sweep count across all 161 originals at threshold = 0.58 (or check max neg)
    thresh = 0.58
    sweep_hits = []
    for r in rows:
        img = cv2.imread(r["original_path"], cv2.IMREAD_COLOR)
        if img is None:
            continue
        ih, iw = img.shape[:2]
        for cname, x1, y1, x2, y2 in [
            ("Bottom-Right", max(0, iw - roi_size), max(0, ih - roi_size), iw, ih),
            ("Bottom-Left", 0, max(0, ih - roi_size), min(iw, roi_size), ih),
            ("Top-Right", max(0, iw - roi_size), 0, iw, min(ih, roi_size)),
            ("Top-Left", 0, 0, min(iw, roi_size), min(ih, roi_size)),
        ]:
            ok, sc, box, diag = scan_best_candidate_in_roi(img, x1, y1, x2, y2, cname)
            if ok and sc >= thresh:
                sweep_hits.append((r["id"], cname, sc, box))
    print(f"\n161 Sweep Hits at threshold={thresh:.2f}: {len(sweep_hits)} (was 92 in Pass 8)")
    non_br = [h for h in sweep_hits if h[1] != "Bottom-Right"]
    print(f"Non-BR hits: {non_br}")


if __name__ == "__main__":
    main()
