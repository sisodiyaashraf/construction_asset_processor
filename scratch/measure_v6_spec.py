import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

REF_NEW = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane\full crane new.png")
OUT_DIR = Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\v6_study")


def fit_circle_kasa(pts: np.ndarray):
    x, y = pts[:, 0], pts[:, 1]
    A = np.column_stack([2 * x, 2 * y, np.ones(len(x))])
    b = x * x + y * y
    c, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = c[0], c[1]
    r = float(np.sqrt(max(0.0, c[2] + cx * cx + cy * cy)))
    return float(cx), float(cy), r


def main():
    rgb = np.array(Image.open(REF_NEW).convert("RGB"), dtype=np.uint8)
    H, W = rgb.shape[:2]
    bg_ref = np.array([19.5, 22.0, 27.0], dtype=np.float32)
    dist_bg = np.linalg.norm(rgb.astype(np.float32) - bg_ref, axis=2)

    # Background flood-fill from image borders inside valid studio region (y in 56..1510, excluding bottom-right sparkle only when checking silhouette)
    seed_bg = (dist_bg < 10.5).astype(np.uint8)
    # Remove top/bot text strips by clearing rows 0..55 and 1510..H as pure background
    seed_bg[:56, :] = 1
    seed_bg[1510:, :] = 1
    # Exclude sparkle box [2380..2530, 1375..1505] from being kept as foreground: force bg inside sparkle
    seed_bg[1375:1505, 2380:2530] = 1

    n, lbl, _, _ = cv2.connectedComponentsWithStats(seed_bg, connectivity=4)
    # Main exterior studio background label sampled cleanly in upper-left empty studio corner (100, 200)
    ext_lbl = int(lbl[200, 100])
    ext_bg = lbl == ext_lbl
    # Also mark the 7 verified exterior studio cutouts (trapped strictly between hoist wires / boom / cab / step)
    for px, py in [(950, 750), (760, 640), (1460, 430), (2370, 500), (2168, 1334), (2080, 250), (1925, 300), (2242, 207)]:
        l_id = int(lbl[py, px])
        if l_id != 0 and l_id != ext_lbl:
            ext_bg |= (lbl == l_id)

    # Check enclosed internal bg islands inside convex crane hull (e.g. between hoist ropes, ladder rungs, cab steps)
    enclosed_candidates = []
    for i in range(1, n):
        if i == ext_lbl:
            continue
        ys, xs = np.where(lbl == i)
        if len(xs) >= 120:
            enclosed_candidates.append({"label": int(i), "bbox": [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1], "area": int(len(xs)), "mean_rgb": rgb[ys, xs].mean(axis=0).round(1).tolist()})
    enclosed_candidates.sort(key=lambda d: -d["area"])
    print("ENCLOSED_DARK_ISLANDS:", json.dumps(enclosed_candidates[:15], indent=2))

    # Measure 5 wheels accurately from lower arc of ~ext_bg in y=1325..1438
    fg_approx = ~ext_bg
    fg_approx[:56, :] = False
    fg_approx[1510:, :] = False
    fg_approx[1375:1505, 2380:2530] = False
    # Inspect bottom touching blobs in y=1415..1440
    foot = fg_approx[1415:1442, :].astype(np.uint8)
    _, _, wst, _ = cv2.connectedComponentsWithStats(foot)
    wheel_x_ranges = []
    for i in range(1, len(wst)):
        x, y, w, h, area = [int(v) for v in wst[i]]
        if area > 100 and 50 <= w <= 220:
            wheel_x_ranges.append((x, x + w))
    wheel_x_ranges.sort()
    wheels = []
    for idx, (x0, x1) in enumerate(wheel_x_ranges, 1):
        cx_est = 0.5 * (x0 + x1)
        xl, xr = int(cx_est - 135), int(cx_est + 135)
        pts = []
        for yy in range(1320, 1432):
            row = fg_approx[yy, xl:xr]
            xs_r = np.where(row)[0]
            if len(xs_r) > 60:
                pts.append([xl + xs_r[0], yy])
                pts.append([xl + xs_r[-1], yy])
        cx, cy, r = fit_circle_kasa(np.array(pts, dtype=np.float64))
        low_y = np.where(fg_approx[1405:1448, int(cx) - 20 : int(cx) + 20])[0]
        y_bot = int(1405 + low_y.max()) + 1 if len(low_y) else None
        wheels.append({"axle": idx, "cx": round(cx, 2), "cy": round(cy, 2), "radius": round(r, 2), "diameter": round(2 * r, 2), "y_bot": y_bot})

    # Measure rear pulley circle center in [325..445, 715..835] using grey outer rim circle / HoughCircles
    rp_sub = cv2.cvtColor(rgb[710:840, 320:450], cv2.COLOR_RGB2GRAY)
    circles_rp = cv2.HoughCircles(rp_sub, cv2.HOUGH_GRADIENT, dp=1.0, minDist=50, param1=100, param2=25, minRadius=45, maxRadius=65)
    rp_circle = circles_rp[0][0].tolist() if circles_rp is not None else None
    if rp_circle:
        rp_circle = [round(320 + rp_circle[0], 1), round(710 + rp_circle[1], 1), round(rp_circle[2], 1)]

    # Measure boom angle on orange boom chord between x=750 and x=1900
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    orange = (hsv[:, :, 0] >= 10) & (hsv[:, :, 0] <= 26) & (hsv[:, :, 1] > 100) & fg_approx
    bt = []
    for xx in range(760, 1900, 10):
        ys_c = np.where(orange[200:750, xx])[0]
        if len(ys_c) > 20:
            bt.append([xx, 200 + int(ys_c.min())])
    bt_arr = np.array(bt, dtype=np.float64)
    m1, b1 = np.polyfit(bt_arr[:, 0], bt_arr[:, 1], 1)
    inliers = bt_arr[np.abs(bt_arr[:, 1] - (m1 * bt_arr[:, 0] + b1)) < 4.0]
    m2, _ = np.polyfit(inliers[:, 0], inliers[:, 1], 1)

    spec = {
        "ref_size": [W, H],
        "wheels": wheels,
        "axle_spacings_px": [round(wheels[i + 1]["cx"] - wheels[i]["cx"], 2) for i in range(len(wheels) - 1)],
        "rear_pulley_hough_xyr": rp_circle,
        "boom_top_angle_ccw_deg": round(float(-np.degrees(np.arctan(m2))), 4),
    }
    (OUT_DIR / "v6_ref_measurements.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    print("V6_SPEC:", json.dumps(spec, indent=2))


if __name__ == "__main__":
    main()
