import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

REF_PATH = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane\full Mobile Crane for refernce.png")
SRC_DIR = Path(r"C:\Users\sk\Downloads\construction vehicle\new Mobile Crane")
OUT_DIR = Path(r"C:\Users\sk\Desktop\construction_asset_processor\scratch\v5_study")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def main() -> None:
    rgba = np.array(Image.open(REF_PATH).convert("RGBA"), dtype=np.uint8)
    h, w = rgba.shape[:2]
    al = rgba[:, :, 3]
    rgb = rgba[:, :, :3]

    # Connected components of alpha > 10 to detect stray islands / watermarks
    mask = (al > 10).astype(np.uint8)
    n_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    components = []
    for lbl in range(1, n_labels):
        x, y, bw, bh, area = [int(v) for v in stats[lbl]]
        components.append({"label": lbl, "bbox": [x, y, x + bw, y + bh], "w": bw, "h": bh, "area": area})
    components.sort(key=lambda c: -c["area"])

    # Edge halo check on reference image
    fg = al > 15
    eroded = cv2.erode(fg.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
    edge_band = fg & (~eroded)
    white_edge = edge_band & (rgb[:, :, 0] >= 242) & (rgb[:, :, 1] >= 242) & (rgb[:, :, 2] >= 242)

    # Bottom-right corner check (sparkle/watermark check)
    br_max_alpha = int(al[h - 150 :, w - 150 :].max())

    # Find exact 5 circular wheels along bottom of reference (y in [1150, 1450])
    # Dark rubber tyres have low brightness and high opacity near ground
    band = rgba[1140:1455, :, :]
    band_al = band[:, :, 3]
    ys_b, xs_b = np.where(band_al > 200)
    ground_y = int(1140 + ys_b.max()) + 1

    # Detect tyre outer circles using HoughCircles on grayscale cropped wheel band rendered on white bg
    bg_white = np.full((1455 - 1140, w, 3), 255, dtype=np.uint8)
    ba = band_al[:, :, None].astype(np.float32) / 255.0
    comp = (ba * band[:, :, :3] + (1.0 - ba) * bg_white).astype(np.uint8)
    gray = cv2.cvtColor(comp, cv2.COLOR_RGB2GRAY)

    # Use column scan on lower half of tyre (y=1300..1445) where only tyres + 2 thin outrigger feet touch
    wheel_slice = al[1390:1445, :]
    # Outrigger feet stop around x~365 and x~1885; let's inspect connected blobs in y=1405..1445
    foot_band = (al[1415:1446, :] > 128).astype(np.uint8)
    _, _, wstats, wcent = cv2.connectedComponentsWithStats(foot_band)
    bottom_blobs = []
    for i in range(1, len(wstats)):
        bx, by, bbw, bbh, area = [int(v) for v in wstats[i]]
        if area > 40:
            bottom_blobs.append({"x0": bx, "x1": bx + bbw, "w": bbw, "y_max_rel": by + bbh, "area": area})
    bottom_blobs.sort(key=lambda d: d["x0"])

    # Measure vertical extent of each wheel from x-center slices
    wheels = []
    # Fit circles per wheel using edge pixels or horizontal chords around y=1260..1410
    for b in bottom_blobs:
        if 70 <= b["w"] <= 200:  # tyres vs thinner feet
            cx_est = 0.5 * (b["x0"] + b["x1"])
            # Scan y from 1160 to 1450 around cx_est +/- 130 for circular dark tyre
            xL = max(0, int(cx_est) - 135)
            xR = min(w, int(cx_est) + 135)
            # Find leftmost and rightmost dark/foreground pixel around y=1280..1330
            sub = rgba[1175:1450, xL:xR]
            # Wait: wheel top reaches into wheel arch; let's check both outer rim circle and lower tyre arc
            # Fit circle to lower arc points (y in [1310..1446], left & right outer edges of tyre!)
            pts = []
            for yy in range(1310, 1446):
                row_fg = np.where(al[yy, xL:xR] > 180)[0]
                if len(row_fg) >= 10:
                    pts.append((xL + int(row_fg[0]), yy))
                    pts.append((xL + int(row_fg[-1]), yy))
            # Check Hough on sub-crop centered on wheel
            edges = cv2.Canny(gray[1180 - 1140 : 1448 - 1140, xL:xR], 60, 150)
            circles = cv2.HoughCircles(
                gray[1180 - 1140 : 1448 - 1140, xL:xR],
                cv2.HOUGH_GRADIENT,
                dp=1.2,
                minDist=80,
                param1=100,
                param2=28,
                minRadius=95,
                maxRadius=130,
            )
            c_info = None
            if circles is not None:
                best_c = circles[0][0]
                c_info = [round(float(xL + best_c[0]), 2), round(float(1180 + best_c[1]), 2), round(float(best_c[2]), 2)]
            # Also direct bottom point
            y_bot_rows = np.where(al[1380:1455, xL:xR] > 128)[0]
            y_bot = int(1380 + y_bot_rows.max()) + 1 if len(y_bot_rows) else 0
            wheels.append({
                "blob_x": [b["x0"], b["x1"]],
                "hough_cx_cy_r": c_info,
                "tyre_bottom_y": y_bot,
            })

    # Measure key landmark boxes on full reference by scanning sub-windows
    # Save an annotated measurement overlay grid every 100px so we visually read EVERY exact coordinate!
    vis = cv2.cvtColor(
        (al[:, :, None].astype(np.float32) / 255.0 * rgb + (1.0 - al[:, :, None].astype(np.float32) / 255.0) * 245).astype(np.uint8),
        cv2.COLOR_RGB2BGR,
    )
    for gx in range(0, w, 100):
        col = (190, 190, 220) if gx % 500 else (60, 60, 220)
        cv2.line(vis, (gx, 0), (gx, h), col, 1 if gx % 500 else 2)
        if gx % 200 == 0:
            cv2.putText(vis, str(gx), (gx + 4, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 180), 2)
    for gy in range(0, h, 100):
        col = (190, 190, 220) if gy % 500 else (60, 60, 220)
        cv2.line(vis, (0, gy), (w, gy), col, 1 if gy % 500 else 2)
        if gy % 200 == 0:
            cv2.putText(vis, str(gy), (6, gy + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 180), 2)
    for wh in wheels:
        if wh["hough_cx_cy_r"]:
            cx, cy, r = wh["hough_cx_cy_r"]
            cv2.circle(vis, (int(round(cx)), int(round(cy))), int(round(r)), (0, 220, 0), 2)
            cv2.drawMarker(vis, (int(round(cx)), int(round(cy))), (0, 0, 255), cv2.MARKER_CROSS, 24, 2)
    cv2.imwrite(str(OUT_DIR / "ref_measured_grid.png"), vis)

    summary = {
        "ref_size": [w, h],
        "overall_bbox": components[0]["bbox"] if components else None,
        "connected_components_count": len(components),
        "stray_components": [c for c in components[1:] if c["area"] > 0][:15],
        "white_edge_halo_pct": round(100.0 * white_edge.sum() / max(1, edge_band.sum()), 3),
        "br_corner_max_alpha": br_max_alpha,
        "ground_y": ground_y,
        "bottom_blobs": bottom_blobs,
        "wheels_measured": wheels,
    }
    (OUT_DIR / "ref_measurements.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
