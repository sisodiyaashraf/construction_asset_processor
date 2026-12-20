"""Explore background-invariant 4-point symmetry + star-vs-notch metrics on #96 vs faint TPs & all 161 hits."""
import json
import sqlite3
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.watermark_engine import WatermarkDetectionEngine

eng = WatermarkDetectionEngine()
tpl = eng._sparkle_tpl
th0, tw0 = tpl.shape

diag = json.loads((ROOT / "reports/validation/pass15_audits/diag_pass15.json").read_text(encoding="utf-8"))
hits161 = diag["all_161_hits"]

conn = sqlite3.connect(str(ROOT / "data/assets.db"))
conn.row_factory = sqlite3.Row
parents = {int(r["id"]): dict(r) for r in conn.execute("SELECT id, original_path FROM assets WHERE id<=161 AND parent_asset_id IS NULL").fetchall()}
conn.close()


def star_structure_metrics(patch_bgr: np.ndarray):
    g = cv2.cvtColor(patch_bgr[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32) if len(patch_bgr.shape) >= 3 else patch_bgr.astype(np.float32)
    ph, pw = g.shape
    t_r = cv2.resize(tpl, (pw, ph), interpolation=cv2.INTER_AREA).astype(np.float32)
    yy, xx = np.mgrid[0:ph, 0:pw]
    cy, cx = (ph - 1) / 2.0, (pw - 1) / 2.0
    dx = (xx - cx) / max(1.0, pw * 0.5)
    dy = (yy - cy) / max(1.0, ph * 0.5)
    rr = np.hypot(dx, dy)
    theta = np.arctan2(dy, dx)

    # Local notch reference (the 4 diagonal concave bays around the star, r in [0.22, 0.72], away from axes)
    on_axis = (np.abs(dx) < 0.16) | (np.abs(dy) < 0.16)
    notch_mask = (~on_axis) & (t_r < 0.08) & (rr >= 0.20) & (rr <= 0.78)
    star_core = t_r > 0.50

    # Background-subtracted signal using local per-quadrant diagonal notch baseline OR high-pass residual
    # High-pass removes top-bottom ground/sky step edges (e.g. #3)!
    bg_smooth = cv2.GaussianBlur(g, (0, 0), sigmaX=max(5.0, pw * 0.14))
    hp = g - bg_smooth

    dL_all = float(np.mean(g[star_core]) - np.mean(g[notch_mask])) if np.any(notch_mask) and np.any(star_core) else 0.0
    hp_star_notch = float(np.mean(hp[star_core]) - np.mean(hp[notch_mask])) if np.any(notch_mask) and np.any(star_core) else 0.0

    # 4-point rotational symmetry on high-pass (local-background-invariant) inside star annulus
    ann = (rr >= 0.08) & (rr <= 0.88)
    h0 = hp - float(np.mean(hp[ann]))
    n0 = float(np.linalg.norm(h0[ann])) + 1e-6
    h90 = cv2.rotate(hp, cv2.ROTATE_90_CLOCKWISE)
    h90 = h90 - float(np.mean(h90[ann]))
    h180 = cv2.rotate(hp, cv2.ROTATE_180)
    h180 = h180 - float(np.mean(h180[ann]))
    hp_c90 = float(np.sum(h0[ann] * h90[ann]) / (n0 * (float(np.linalg.norm(h90[ann])) + 1e-6)))
    hp_c180 = float(np.sum(h0[ann] * h180[ann]) / (n0 * (float(np.linalg.norm(h180[ann])) + 1e-6)))

    # Radial-band 4-arm ray excess over adjacent diagonal notches (independent per cardinal direction N, S, E, W!)
    # Each arm: within |perp| < 0.12 and ray dist in [0.16, 0.78] minus adjacent diagonal notch average
    arms = {
        "N": (np.abs(dx) < 0.12) & (dy <= -0.15) & (dy >= -0.78),
        "S": (np.abs(dx) < 0.12) & (dy >= 0.15) & (dy <= 0.78),
        "W": (np.abs(dy) < 0.12) & (dx <= -0.15) & (dx >= -0.78),
        "E": (np.abs(dy) < 0.12) & (dx >= 0.15) & (dx <= 0.78),
    }
    diag_val = float(np.mean(hp[notch_mask])) if np.any(notch_mask) else 0.0
    arm_diffs = [float(np.mean(hp[m]) - diag_val) for m in arms.values()]
    pos_arms = sum(1 for v in arm_diffs if v > 1.5)
    min_arm_diff = min(arm_diffs)

    # cos(4*theta) 4-fold Fourier harmonic alignment in annulus [0.15, 0.85]
    # True 4-point astroid aligned with X/Y axes has positive projection onto cos(4*theta)!
    f_ann = (rr >= 0.15) & (rr <= 0.85)
    hf = hp[f_ann] - float(np.mean(hp[f_ann]))
    basis4 = np.cos(4.0 * theta[f_ann])
    basis4_s = np.sin(4.0 * theta[f_ann])
    cos4_corr = float(np.sum(hf * basis4) / (np.linalg.norm(hf) * np.linalg.norm(basis4) + 1e-6))
    # 4-fold purity vs asymmetric m=1..3 harmonics
    b1 = np.cos(theta[f_ann]) + 1j * np.sin(theta[f_ann])
    b2 = np.cos(2 * theta[f_ann]) + 1j * np.sin(2 * theta[f_ann])
    b3 = np.cos(3 * theta[f_ann]) + 1j * np.sin(3 * theta[f_ann])
    c4_pwr = max(0.0, float(np.sum(hf * basis4))) ** 2
    asym_pwr = float(abs(np.sum(hf * b1)) ** 2 + abs(np.sum(hf * b2)) ** 2 + abs(np.sum(hf * b3)) ** 2)
    sym4_frac = c4_pwr / max(1e-6, c4_pwr + asym_pwr)

    return {
        "dL_all": round(dL_all, 1),
        "hp_sn": round(hp_star_notch, 2),
        "hp_c90": round(hp_c90, 3),
        "hp_c180": round(hp_c180, 3),
        "cos4": round(cos4_corr, 3),
        "sym4_frac": round(sym4_frac, 3),
        "pos_arms": pos_arms,
        "min_arm": round(min_arm_diff, 2),
    }

print("=== ALL HITS < 0.40 + #12 (sorted by score) ===")
for r in sorted(hits161, key=lambda x: x["score"]):
    if r["score"] < 0.41 or r["aid"] in (3, 12, 37, 54, 96, 141):
        img = cv2.imread(parents[r["aid"]]["original_path"])
        bx, by, bw, bh = r["bbox"]
        m = star_structure_metrics(img[by:by+bh, bx:bx+bw])
        print(f"  #{r['aid']:3d} ({'DEV' if r['in_dev'] else 'NON'}) sc={r['score']:.4f} rt={r['route']:18s} | {m}")

print("\n=== ALL HITS IN 161 SUMMARY BY cos4 / hp_c90 / hp_sn ===")
bad_sym = []
for r in sorted(hits161, key=lambda x: x["score"]):
    img = cv2.imread(parents[r["aid"]]["original_path"])
    bx, by, bw, bh = r["bbox"]
    m = star_structure_metrics(img[by:by+bh, bx:bx+bw])
    if r["score"] < 0.35 or m["cos4"] < 0.25 or m["hp_c90"] < 0.15:
        bad_sym.append((r["aid"], r["in_dev"], r["score"], r["route"], m))
for row in bad_sym:
    print(" ", row)
