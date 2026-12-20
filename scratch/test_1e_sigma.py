import json, sqlite3, sys
from pathlib import Path
import cv2, numpy as np
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.watermark_engine import WatermarkDetectionEngine, ALPHA_SAFE_LIMIT

eng = WatermarkDetectionEngine()
tpl = eng._sparkle_tpl
alpha_orig = eng._sparkle_alpha.astype(np.float32)
th0, tw0 = tpl.shape
conn = sqlite3.connect(str(ROOT / "data" / "assets.db"))
conn.row_factory = sqlite3.Row
rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM assets WHERE id <= 161 AND parent_asset_id IS NULL").fetchall()}
conn.close()

def rev_ncc_fit(img_bgr, bx, by, bw, bh, force_k=None):
    ih, iw = img_bgr.shape[:2]
    x1, y1 = max(0, bx), max(0, by)
    x2, y2 = min(iw, bx + bw), min(ih, by + bh)
    pw, ph = x2 - x1, y2 - y1
    pad = 4
    ex1, ey1 = max(0, x1 - pad), max(0, y1 - pad)
    ex2, ey2 = min(iw, x2 + pad), min(ih, y2 + pad)
    eg = cv2.cvtColor(img_bgr[ey1:ey2, ex1:ex2], cv2.COLOR_BGR2GRAY).astype(np.float32)
    tpl_r = cv2.resize(tpl, (pw, ph), interpolation=cv2.INTER_AREA).astype(np.float32)
    best_dx, best_dy, best_u = 0, 0, -2.0
    if force_k is None:
        for dy in range(-3, 4):
            for dx in range(-3, 4):
                sx, sy = (x1 - ex1) + dx, (y1 - ey1) + dy
                if sx < 0 or sy < 0 or sx + pw > eg.shape[1] or sy + ph > eg.shape[0]:
                    continue
                u = float(cv2.matchTemplate(eg[sy:sy+ph, sx:sx+pw], tpl_r, cv2.TM_CCOEFF_NORMED)[0, 0])
                if u > best_u:
                    best_u, best_dx, best_dy = u, dx, dy
    ax1, ay1 = max(0, x1 + best_dx), max(0, y1 + best_dy)
    ax2, ay2 = min(iw, ax1 + pw), min(ih, ay1 + ph)
    aw, ah = ax2 - ax1, ay2 - ay1
    aroi = img_bgr[ay1:ay2, ax1:ax2].astype(np.float32)
    t_r = cv2.resize(tpl, (pw, ph), interpolation=cv2.INTER_AREA)[:ah, :aw]

    def eval_k_sigma(k_val, a_r):
        a_eff = np.clip(a_r * k_val, 0.0, ALPHA_SAFE_LIMIT)[..., None]
        rec = (aroi - 255.0 * a_eff) / np.maximum(1.0 - a_eff, 1e-3)
        rec_u8 = aroi.copy()
        star_m = a_r > 0.025
        rec_u8[star_m] = np.clip(rec[star_m], 0.0, 255.0)
        cg = cv2.cvtColor(np.clip(rec_u8, 0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
        inv_u = float(cv2.matchTemplate(cg, -t_r, cv2.TM_CCOEFF_NORMED)[0, 0])
        return inv_u, np.clip(rec_u8, 0, 255).astype(np.uint8)

    best = None
    for sigma in (0.0, 1.0) if force_k is None else (0.0,):
        a_base = alpha_orig if sigma == 0.0 else cv2.GaussianBlur(alpha_orig, (5, 5), sigma)
        a_r = cv2.resize(a_base, (pw, ph), interpolation=cv2.INTER_AREA)[:ah, :aw]
        if force_k is not None:
            iu, out_patch = eval_k_sigma(force_k, a_r)
            best = (iu, force_k, sigma, out_patch, ax1, ay1, aw, ah)
        else:
            # Coarse + bisection search over k in [0.10, 1.35] minimizing |inv_u| (so correlation goes to 0)
            ks = np.linspace(0.10, 1.35, 11)
            cands = []
            for kv in ks:
                iu, _ = eval_k_sigma(float(kv), a_r)
                cands.append((abs(iu), iu, float(kv)))
            cands.sort()
            k_best = cands[0][2]
            lo_k, hi_k = max(0.08, k_best - 0.12), min(1.35, k_best + 0.12)
            for kv in np.linspace(lo_k, hi_k, 7):
                iu, out_patch = eval_k_sigma(float(kv), a_r)
                if best is None or abs(iu) < abs(best[0]):
                    best = (iu, float(kv), sigma, out_patch, ax1, ay1, aw, ah)
    return best

alpha_blur = cv2.GaussianBlur(alpha_orig, (5, 5), 1.2)
alpha_norm = np.clip(alpha_blur / float(np.max(alpha_blur)), 0.0, 1.0)
CLEAN10_SMOOTH = [(120, 0), (133, -1), (32, 1), (136, 1), (137, 0), (135, -1), (126, 1), (122, 0), (116, 0), (31, 0)]
print("=== 1(E) WITH K-BISECTION MIN |INV_U| ===")
for op in [0.10, 0.20, 0.30, 0.40]:
    det, rem, mis, ius = 0, 0, 0, []
    for i, (aid, fl) in enumerate(CLEAN10_SMOOTH):
        base = cv2.flip(cv2.imread(rows[aid]["original_path"]), fl)
        h, w = base.shape[:2]
        scale = 0.85 if (i % 2 == 0) else 1.15
        dx = 1 if (i % 3 == 0) else (-2 if i % 3 == 1 else 2)
        dy = -1 if (i % 2 == 0) else 2
        cx, cy = w - 166 + dx, h - 166 + dy
        a = np.clip(alpha_norm * op * scale, 0.0, 0.95)[..., None]
        roi = base[cy:cy+th0, cx:cx+tw0].astype(np.float32)
        base[cy:cy+th0, cx:cx+tw0] = np.clip(roi * (1.0 - a) + 255.0 * a, 0, 255).astype(np.uint8)
        hits, _ = eng.detect_gemini_sparkles(base)
        br = [x for x in hits if x["corner"] == "Bottom-Right"]
        if not br:
            mis += 1
        else:
            det += 1
            h0 = max(br, key=lambda x: x["ncc_score"])
            bx, by, bw, bh = int(h0["x"]), int(h0["y"]), int(h0["width"]), int(h0["height"])
            iu, k, sig, _, _, _, _, _ = rev_ncc_fit(base, bx, by, bw, bh)
            ius.append(iu)
            if abs(iu) <= 0.35:
                rem += 1
    print(f"  opacity={int(op*100):2d}%: det={det}/10 rem={rem}/10 mis={mis}/10 inv_u=[{min(ius):+.4f}..{max(ius):+.4f}]")

print("\n=== 20 CLEAN CORNERS WITH K-BISECTION (ADAPTIVE) VS K=1.0 ===")
CLEAN20 = [(aid, "Bottom-Right") for aid in [1, 10, 11, 13, 15, 24, 46, 55, 88, 89, 95, 97, 108, 123, 124, 145]] + [(32, "Bottom-Left"), (120, "Top-Right"), (133, "Top-Left"), (136, "Bottom-Left")]
for aid, cname in CLEAN20:
    im = cv2.imread(rows[aid]["original_path"])
    h, w = im.shape[:2]
    mx, my = 166 - tw0, 166 - th0
    bx, by = (w-166, h-166) if cname=="Bottom-Right" else ((mx, h-166) if cname=="Bottom-Left" else ((w-166, my) if cname=="Top-Right" else (mx, my)))
    iu_a, k_a, _, patch_a, ax1, ay1, aw, ah = rev_ncc_fit(im, bx, by, tw0, th0)
    diff_a = np.abs(patch_a.astype(np.float32) - im[ay1:ay1+ah, ax1:ax1+aw].astype(np.float32))
    print(f"  Clean #{aid:3d} {cname:12s}: k={k_a:.2f} max={diff_a.max():5.1f} mean={diff_a.mean():5.2f} inv_u={iu_a:+.4f}")
